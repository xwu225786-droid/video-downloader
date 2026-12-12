"""Unicode Windows Shell shortcuts using IShellLinkW and IPersistFile."""
from __future__ import annotations

import ctypes
from pathlib import Path

from voxpull.infrastructure.windows_directory_picker import GUID, _check

CLSID_SHELL_LINK = GUID.parse("00021401-0000-0000-c000-000000000046")
IID_SHELL_LINK_W = GUID.parse("000214f9-0000-0000-c000-000000000046")
IID_PERSIST_FILE = GUID.parse("0000010b-0000-0000-c000-000000000046")
FOLDER_DESKTOP = GUID.parse("b4bfcc3a-db2c-424c-b029-7fe99a87c641")
DESCRIPTION = "VoxPull desktop launcher"


def _call(pointer, index, types=(), args=(), result_type=ctypes.c_long):
    table = ctypes.cast(pointer, ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p))).contents
    return ctypes.WINFUNCTYPE(result_type, ctypes.c_void_p, *types)(table[index])(pointer, *args)


class ShellLink:
    def __enter__(self):
        self.link, self.persist = ctypes.c_void_p(), ctypes.c_void_p()
        self.initialized = False
        self.ole = ctypes.WinDLL("ole32", use_last_error=True)
        self.ole.CoInitializeEx.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
        self.ole.CoInitializeEx.restype = ctypes.c_long
        self.ole.CoCreateInstance.argtypes = [ctypes.POINTER(GUID), ctypes.c_void_p, ctypes.c_uint32,
                                             ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)]
        self.ole.CoCreateInstance.restype = ctypes.c_long
        self.ole.CoUninitialize.argtypes = []
        self.ole.CoUninitialize.restype = None
        try:
            _check(self.ole.CoInitializeEx(None, 6), "CoInitializeEx")
            self.initialized = True
            _check(self.ole.CoCreateInstance(ctypes.byref(CLSID_SHELL_LINK), None, 1,
                                            ctypes.byref(IID_SHELL_LINK_W), ctypes.byref(self.link)), "Create ShellLinkW")
            _check(_call(self.link, 0, (ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)),
                         (ctypes.byref(IID_PERSIST_FILE), ctypes.byref(self.persist))), "Query IPersistFile")
            return self
        except BaseException:
            self.__exit__(None, None, None)
            raise

    def __exit__(self, *_):
        for pointer in (self.persist, self.link):
            if pointer:
                _call(pointer, 2, result_type=ctypes.c_ulong)
        if self.initialized:
            self.ole.CoUninitialize()
            self.initialized = False

    def load(self, path: Path):
        _check(_call(self.persist, 5, (ctypes.c_wchar_p, ctypes.c_uint32), (str(path), 0)), "Load shortcut")

    def text(self, index: int) -> str:
        buffer = ctypes.create_unicode_buffer(32768)
        _check(_call(self.link, index, (ctypes.c_wchar_p, ctypes.c_int), (buffer, len(buffer))), "Read shortcut field")
        return buffer.value

    def set_text(self, index: int, value: str):
        _check(_call(self.link, index, (ctypes.c_wchar_p,), (value,)), "Set shortcut field")


def desktop_directory() -> Path:
    shell = ctypes.WinDLL("shell32")
    ole = ctypes.WinDLL("ole32")
    shell.SHGetKnownFolderPath.argtypes = [ctypes.POINTER(GUID), ctypes.c_uint32, ctypes.c_void_p,
                                          ctypes.POINTER(ctypes.c_void_p)]
    shell.SHGetKnownFolderPath.restype = ctypes.c_long
    ole.CoTaskMemFree.argtypes = [ctypes.c_void_p]
    ole.CoTaskMemFree.restype = None
    value = ctypes.c_void_p()
    try:
        _check(shell.SHGetKnownFolderPath(ctypes.byref(FOLDER_DESKTOP), 0x4000, None, ctypes.byref(value)),
               "Get desktop directory")
        return Path(ctypes.wstring_at(value))
    finally:
        if value:
            ole.CoTaskMemFree(value)


def create_shortcut(path: Path, target: Path, arguments: str, working: Path, icon: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    with ShellLink() as link:
        if path.exists():
            link.load(path)
            if link.text(6) != DESCRIPTION:
                raise OSError(f"桌面已有其他同名快捷方式，请先更换其名称：{path}")
        link.set_text(20, str(target))
        link.set_text(11, arguments)
        link.set_text(9, str(working))
        link.set_text(7, DESCRIPTION)
        _check(_call(link.link, 17, (ctypes.c_wchar_p, ctypes.c_int), (str(icon), 0)), "Set shortcut icon")
        _check(_call(link.link, 15, (ctypes.c_int,), (7,)), "Set shortcut window style")
        _check(_call(link.persist, 6, (ctypes.c_wchar_p, ctypes.c_int), (str(path), 1)), "Save shortcut")
    return path


def read_shortcut(path: Path) -> dict[str, str]:
    with ShellLink() as link:
        link.load(path)
        target, icon = ctypes.create_unicode_buffer(32768), ctypes.create_unicode_buffer(32768)
        index = ctypes.c_int()
        _check(_call(link.link, 3, (ctypes.c_wchar_p, ctypes.c_int, ctypes.c_void_p, ctypes.c_uint32),
                     (target, len(target), None, 4)), "Get shortcut target")
        _check(_call(link.link, 16, (ctypes.c_wchar_p, ctypes.c_int, ctypes.POINTER(ctypes.c_int)),
                     (icon, len(icon), ctypes.byref(index))), "Get shortcut icon")
        return {"target": target.value, "arguments": link.text(10), "working": link.text(8),
                "icon": icon.value, "description": link.text(6)}
