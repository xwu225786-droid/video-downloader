from __future__ import annotations

import asyncio
import logging
import os
import stat
from pathlib import Path

from fastapi import APIRouter, Request

from voxpull.api.schemas import (StorageLocationRequest, StorageLocationResponse, StoragePickerResponse,
                                 SystemComponent, SystemStatusResponse)
from voxpull.domain.errors import StorageLocationError
from voxpull.domain.models import ComponentStatus
from voxpull.infrastructure.directory_picker import DirectoryPickerError
from voxpull.infrastructure.storage import LocalStorage


logger = logging.getLogger(__name__)
router = APIRouter(prefix="/api", tags=["system"])


def _component(value: ComponentStatus) -> SystemComponent:
    return SystemComponent(ready=value.ready, detail=value.detail)


def _storage_location_response(
    storage: LocalStorage,
    *,
    changed: bool,
) -> StorageLocationResponse:
    return StorageLocationResponse(
        changed=changed,
        media_root_path=str(storage.media_root.resolve()),
        video_storage_path=str(storage.videos_root.resolve()),
        image_storage_path=str(storage.images_root.resolve()),
    )


@router.get("/system", response_model=SystemStatusResponse)
async def system_status(request: Request) -> SystemStatusResponse:
    container = request.app.state.container
    snapshot = await container.system_service.status()
    return SystemStatusResponse(
        ready=snapshot.ready,
        video_storage_path=str(container.storage.videos_root.resolve()),
        image_storage_path=str(container.storage.images_root.resolve()),
        python=_component(snapshot.python),
        playwright=_component(snapshot.playwright),
        chromium=_component(snapshot.chromium),
        cookie=_component(snapshot.cookie),
        yt_dlp=_component(snapshot.yt_dlp),
        ffmpeg=_component(snapshot.ffmpeg),
    )


def _require_idle(container) -> None:
    if container.job_service.has_active_jobs():
        raise StorageLocationError("任务处理期间不能更改保存位置，请等待当前任务完成")


def _validated_storage_path(value: str, storage: LocalStorage) -> Path:
    value = value.strip()
    if not value or "\0" in value:
        raise StorageLocationError("请填写有效的文件夹完整路径")
    path = Path(value).expanduser()
    if not path.is_absolute():
        raise StorageLocationError("请填写软件所在电脑上的绝对路径")
    path = path.resolve()
    # The Docker launcher currently binds only the data directory at the same
    # host/container path. Keep manual input within that boundary, including
    # symlink resolution, even when the optional host companion is offline.
    if os.getenv("VOXPULL_HOST_BRIDGE_DIR"):
        root = storage.location_path.parent.resolve() if storage.location_path else storage.media_root.resolve()
        if not path.is_relative_to(root):
            raise StorageLocationError("该目录未挂载到 Docker，请选择当前数据目录内的文件夹")
    if not stat.S_ISDIR(path.stat().st_mode):
        raise NotADirectoryError(str(path))
    return path


async def _pick_storage_path(container) -> Path | None:
    _require_idle(container)
    try:
        return await container.directory_picker.choose(container.storage.media_root)
    except (DirectoryPickerError, OSError) as exc:
        logger.exception("Storage directory picker failed")
        raise StorageLocationError(
            "无法打开系统文件夹选择窗口，请直接填写路径后保存", detail=str(exc)[:4000],
        ) from exc


@router.get("/storage/location", response_model=StorageLocationResponse)
async def get_storage_location(request: Request) -> StorageLocationResponse:
    return _storage_location_response(request.app.state.container.storage, changed=False)


@router.post("/storage/picker", response_model=StoragePickerResponse)
async def pick_storage_directory(request: Request) -> StoragePickerResponse:
    selected = await _pick_storage_path(request.app.state.container)
    return StoragePickerResponse(path=str(selected) if selected is not None else None)


@router.post("/storage/location", response_model=StorageLocationResponse)
async def change_storage_location(
    request: Request, payload: StorageLocationRequest | None = None,
) -> StorageLocationResponse:
    container = request.app.state.container
    _require_idle(container)
    if payload is None or payload.path is None:
        # Preserve the old no-body API for clients that still save via a picker.
        selected = await _pick_storage_path(container)
        if selected is None:
            return _storage_location_response(container.storage, changed=False)
        value = str(selected)
    else:
        value = payload.path
    # A task may have started while the native picker was open.
    _require_idle(container)
    try:
        selected = await asyncio.to_thread(_validated_storage_path, value, container.storage)
        _require_idle(container)
        container.storage.update_media_root(selected)
    except StorageLocationError:
        raise
    except (FileNotFoundError, NotADirectoryError) as exc:
        logger.exception("Storage directory does not exist or is not a directory")
        raise StorageLocationError("文件夹不存在或不是目录，请检查路径", detail=str(exc)[:4000]) from exc
    except PermissionError as exc:
        logger.exception("Storage directory or location configuration is not writable")
        raise StorageLocationError(
            "无法写入文件夹或保存位置配置，请检查所选目录和软件目录的写入权限", detail=str(exc)[:4000],
        ) from exc
    except (OSError, ValueError, RuntimeError) as exc:
        logger.exception("Saving storage location failed")
        raise StorageLocationError("无法保存位置，请检查路径或查看错误详情", detail=str(exc)[:4000]) from exc
    return _storage_location_response(container.storage, changed=True)
