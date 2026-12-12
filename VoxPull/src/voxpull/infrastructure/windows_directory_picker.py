"""Isolated Windows Shell folder dialog; no PowerShell or extra GUI dependency."""
from __future__ import annotations

import ctypes
import json
import sys
import uuid
from pathlib import Path


class GUID(ctypes.Structure):
    _fields_ = [("data1", ctypes.c_uint32), ("data2", ctypes.c_uint16),
                ("data3", ctypes.c_uint16), ("data4", ctypes.c_ubyte * 8)]

    @classmethod
    def parse(cls, value: str):
        return cls.from_buffer_copy(uuid.UUID(value).bytes_le)


CLSID_FILE_OPEN_DIALOG = GUID.parse("dc1c5a9c-e88a-4dde-a5a1-60f82a20aef7")
IID_FILE_OPEN_DIALOG = GUID.parse("d57c7288-d4ad-4768-be02-9d969532d960")
IID_SHELL_ITEM = GUID.parse("43826d1e-e718-42ee-bc55-a1e261c37bfe")


def _check(result: int, operation: str) -> None:
    if result < 0:
        raise OSError(f"{operation} failed (HRESULT=0x{result & 0xffffffff:08X})")


class FolderDialog:
    def __init__(self, initial: Path):
        self.initial = initial
        self.dialog = ctypes.c_void_p()
        self.initialized = False

    @staticmethod
    def _call(pointer, index, types=(), args=(), result_type=ctypes.c_long):
        table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
        method = ctypes.WINFUNCTYPE(result_type, ctypes.c_void_p, *types)(table[index])
        return method(pointer, *args)

    @classmethod
    def _release(cls, pointer):
        if pointer:
            cls._call(pointer, 2, result_type=ctypes.c_ulong)

    def __enter__(self):
        self.ole = ctypes.WinDLL("ole32", use_last_error=True)
        self.shell = ctypes.WinDLL("shell32", use_last_error=True)
        self.ole.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self.ole.CoInitializeEx.restype = ctypes.c_long
        self.ole.CoCreateInstance.argtypes = [ctypes.POINTER(GUID), ctypes.c_void_p, ctypes.c_uint32,
                                             ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
        self.ole.CoCreateInstance.restype = ctypes.c_long
        self.ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
        self.ole.CoTaskMemFree.restype = None
        self.ole.CoUninitialize.argtypes = []
        self.ole.CoUninitialize.restype = None
        self.shell.SHCreateItemFromParsingName.argtypes = [ctypes.c_wchar_p, ctypes.c_void_p,
                                                          ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
        self.shell.SHCreateItemFromParsingName.restype = ctypes.c_long
        try:
            _check(self.ole.CoInitializeEx(None, 6), "CoInitializeEx")  # STA, disable OLE1 DDE
            self.initialized = True
            _check(self.ole.CoCreateInstance(ctypes.byref(CLSID_FILE_OPEN_DIALOG), None, 1,
                                            ctypes.byref(IID_FILE_OPEN_DIALOG), ctypes.byref(self.dialog)),
                   "CoCreateInstance(FileOpenDialog)")
            options = ctypes.c_uint32()
            _check(self._call(self.dialog, 10, (ctypes.POINTER(ctypes.c_uint32),), (ctypes.byref(options),)),
                   "IFileDialog.GetOptions")
            # PICKFOLDERS | FORCEFILESYSTEM | PATHMUSTEXIST | NOCHANGEDIR | DONTADDTORECENT
            options.value |= 0x20 | 0x40 | 0x800 | 0x8 | 0x02000000
            _check(self._call(self.dialog, 9, (ctypes.c_uint32,), (options.value,)), "IFileDialog.SetOptions")
            _check(self._call(self.dialog, 17, (ctypes.c_wchar_p,), ("选择保存文件的位置",)), "IFileDialog.SetTitle")
            if self.initial.is_dir():
                folder = ctypes.c_void_p()
                try:
                    _check(self.shell.SHCreateItemFromParsingName(str(self.initial), None,
                                                                ctypes.byref(IID_SHELL_ITEM), ctypes.byref(folder)),
                           "SHCreateItemFromParsingName")
                    _check(self._call(self.dialog, 12, (ctypes.c_void_p,), (folder,)), "IFileDialog.SetFolder")
                finally:
                    self._release(folder)
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *_):
        self._release(self.dialog)
        self.dialog = ctypes.c_void_p()
        if self.initialized:
            self.ole.CoUninitialize()
            self.initialized = False

    def choose(self) -> str | None:
        user = ctypes.WinDLL("user32", use_last_error=True)
        user.OpenInputDesktop.argtypes = [ctypes.c_uint32, ctypes.c_int, ctypes.c_uint32]
        user.OpenInputDesktop.restype = ctypes.c_void_p
        user.CloseDesktop.argtypes = [ctypes.c_void_p]
        user.CloseDesktop.restype = ctypes.c_int
        desktop = user.OpenInputDesktop(0, False, 1)
        if not desktop:
            error = ctypes.get_last_error()
            raise OSError(error, "无法访问 Windows 交互桌面，请在页面直接填写路径")
        user.CloseDesktop(desktop)
        result = self._call(self.dialog, 3, (ctypes.c_void_p,), (None,))  # IModalWindow.Show
        if result & 0xffffffff == 0x800704C7:  # HRESULT_FROM_WIN32(ERROR_CANCELLED)
            return None
        _check(result, "IFileDialog.Show")
        item, value = ctypes.c_void_p(), ctypes.c_void_p()
        try:
            _check(self._call(self.dialog, 20, (ctypes.POINTER(ctypes.c_void_p),), (ctypes.byref(item),)),
                   "IFileDialog.GetResult")
            _check(self._call(item, 5, (ctypes.c_uint32, ctypes.POINTER(ctypes.c_void_p)),
                             (0x80058000, ctypes.byref(value))), "IShellItem.GetDisplayName")
            return ctypes.wstring_at(value)
        finally:
            if value:
                self.ole.CoTaskMemFree(value)
            self._release(item)


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")
    try:
        if sys.platform != "win32":
            raise OSError("Windows folder picker requires native Windows")
        check_only = sys.argv[1:] == ["--check"]
        initial = Path.cwd() if check_only else Path(sys.argv[1])
        with FolderDialog(initial) as dialog:
            selected = None if check_only else dialog.choose()
        print(json.dumps({"ok": True, "path": selected}, ensure_ascii=False))
        return 0
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
