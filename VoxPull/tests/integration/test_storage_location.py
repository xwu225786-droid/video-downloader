from unittest.mock import AsyncMock

from httpx import ASGITransport, AsyncClient
import pytest

from voxpull.app import create_app
from voxpull.config import Settings


def settings(tmp_path):
    return Settings(data_dir=tmp_path / 'data', host='127.0.0.1', port=8000, ffmpeg_bin='ffmpeg',
                    max_queue=2, browser_timeout_seconds=1, download_timeout_seconds=1, ffmpeg_timeout_seconds=1)
from voxpull.infrastructure.directory_picker import DirectoryPickerError


def setup_app(tmp_path):
    app = create_app(settings(tmp_path))
    app.state.container.directory_picker.choose = AsyncMock(side_effect=DirectoryPickerError('picker unavailable'))
    return app, AsyncClient(transport=ASGITransport(app=app), base_url='http://test')


async def test_manual_location_saves_without_picker_and_survives_restart(tmp_path):
    app, client = setup_app(tmp_path)
    selected = tmp_path / '中文 O\'Brien 目录'
    selected.mkdir()
    async with client:
        response = await client.post('/api/storage/location', json={'path': str(selected)})
        assert response.status_code == 200, response.text
        assert response.json()['media_root_path'] == str(selected.resolve())
        assert (await client.get('/api/storage/location')).json()['media_root_path'] == str(selected.resolve())
    app.state.container.directory_picker.choose.assert_not_called()
    assert all((selected / name).is_dir() for name in ['videos', 'images', 'work'])
    restarted = create_app(settings(tmp_path))
    assert restarted.state.container.storage.media_root == selected.resolve()


@pytest.mark.parametrize('path', ['', 'relative/path', '\0', 'missing', 'file'])
async def test_bad_manual_location_never_replaces_existing_setting(tmp_path, path):
    app, client = setup_app(tmp_path)
    storage = app.state.container.storage
    original = storage.media_root
    if path == 'missing': path = str(tmp_path / 'missing')
    if path == 'file':
        file = tmp_path / 'file.txt'; file.write_text('not a directory'); path = str(file)
    async with client:
        response = await client.post('/api/storage/location', json={'path': path})
    assert response.status_code == 409
    assert storage.media_root == original
    assert not storage.location_path.exists()
    app.state.container.directory_picker.choose.assert_not_called()


async def test_picker_only_selects_and_cancellation_does_not_write(tmp_path):
    app, client = setup_app(tmp_path)
    selected = tmp_path / 'chosen'; selected.mkdir()
    storage = app.state.container.storage
    original = storage.media_root
    app.state.container.directory_picker.choose = AsyncMock(side_effect=[selected, None])
    async with client:
        assert (await client.post('/api/storage/picker')).json() == {'path': str(selected)}
        assert (await client.post('/api/storage/picker')).json() == {'path': None}
    assert storage.media_root == original and not storage.location_path.exists()


async def test_picker_failure_has_diagnostics_and_manual_save_still_works(tmp_path, caplog):
    app, client = setup_app(tmp_path)
    selected = tmp_path / '手动位置'; selected.mkdir()
    async with client:
        failed = await client.post('/api/storage/picker')
        assert failed.status_code == 409
        assert '选择窗口' in failed.json()['message']
        assert failed.json()['detail'] == 'picker unavailable'
        assert 'picker unavailable' in caplog.text
        assert (await client.post('/api/storage/location', json={'path': str(selected)})).status_code == 200
    app.state.container.directory_picker.choose.assert_awaited_once()


async def test_configuration_write_failure_keeps_previous_path_and_file(tmp_path, monkeypatch):
    app, client = setup_app(tmp_path)
    old, new = tmp_path / 'old', tmp_path / 'new'
    old.mkdir(); new.mkdir()
    async with client:
        assert (await client.post('/api/storage/location', json={'path': str(old)})).status_code == 200
        storage = app.state.container.storage
        saved = storage.location_path.read_bytes()
        def fail(*a): raise PermissionError('config denied')
        monkeypatch.setattr('voxpull.infrastructure.storage._write_media_root', fail)
        response = await client.post('/api/storage/location', json={'path': str(new)})
    assert response.status_code == 409
    assert '配置' in response.json()['message'] and response.json()['detail'] == 'config denied'
    assert storage.media_root == old.resolve() and storage.location_path.read_bytes() == saved


async def test_active_jobs_block_manual_and_picker_and_recheck_after_selection(tmp_path):
    app, client = setup_app(tmp_path)
    chosen = tmp_path / 'chosen'; chosen.mkdir()
    service = app.state.container.job_service
    service.has_active_jobs = lambda: True
    async with client:
        for endpoint, kwargs in [('/api/storage/picker', {}), ('/api/storage/location', {'json': {'path': str(chosen)}})]:
            assert (await client.post(endpoint, **kwargs)).status_code == 409
        app.state.container.directory_picker.choose.assert_not_called()
        service.has_active_jobs = lambda: False
        async def choose(_):
            service.has_active_jobs = lambda: True
            return chosen
        app.state.container.directory_picker.choose = choose
        assert (await client.post('/api/storage/location')).status_code == 409
    assert not app.state.container.storage.location_path.exists()


async def test_docker_manual_path_works_with_offline_bridge_but_cannot_escape_mount(tmp_path, monkeypatch):
    app, client = setup_app(tmp_path)
    storage = app.state.container.storage
    selected = storage.media_root / 'chosen'; selected.mkdir()
    outside = tmp_path / 'outside'; outside.mkdir()
    monkeypatch.setenv('VOXPULL_HOST_BRIDGE_DIR', str(tmp_path / 'offline-bridge'))
    async with client:
        assert (await client.post('/api/storage/location', json={'path': str(selected)})).status_code == 200
        failed = await client.post('/api/storage/location', json={'path': str(outside)})
        assert failed.status_code == 409 and '未挂载' in failed.json()['message']
        if __import__('sys').platform != 'win32':
            (selected / 'escape').symlink_to(outside, target_is_directory=True)
            assert (await client.post('/api/storage/location', json={'path': str(selected / 'escape')})).status_code == 409
    app.state.container.directory_picker.choose.assert_not_called()


async def test_unrelated_provider_details_are_not_exposed(tmp_path):
    from voxpull.domain.errors import CookieMissingError
    app, client = setup_app(tmp_path)
    @app.get('/private-test')
    async def error(): raise CookieMissingError(detail='secret-provider-detail')
    async with client:
        response = await client.get('/private-test')
    assert 'detail' not in response.json() and 'secret-provider-detail' not in response.text
