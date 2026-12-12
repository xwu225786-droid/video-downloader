import asyncio

import pytest
from playwright.async_api import async_playwright, expect
from test_card_actions_ui import static_app  # noqa: F401


@pytest.mark.parametrize('width', [1280, 390])
async def test_storage_editor_survives_picker_failure_and_saves_manually(static_app, width):  # noqa: F811
    saved = {'changed': False, 'media_root_path': 'C:\\素材',
             'video_storage_path': 'C:\\素材\\videos', 'image_storage_path': 'C:\\素材\\images'}
    writes, calls, errors = [], [], []
    picker_mode = 'failed'
    release_picker = asyncio.Event()
    async with async_playwright() as p:
        browser = await p.chromium.launch()
        page = await browser.new_page(viewport={'width': width, 'height': 1000})
        page.set_default_timeout(8000)
        page.on('pageerror', lambda error: errors.append(str(error)))
        async def handle(route):
            nonlocal picker_mode
            path = route.request.url.split('/api/', 1)[1].split('?')[0]
            calls.append(path)
            if path == 'storage/location':
                if route.request.method == 'POST':
                    writes.append(route.request.post_data_json)
                    value = route.request.post_data_json['path']
                    if value == 'C:\\不存在':
                        return await route.fulfill(status=409, json={'message': '文件夹不存在或不是目录，请检查路径', 'detail': 'missing directory'})
                    saved.update(changed=True, media_root_path=value,
                                 video_storage_path=value+'\\videos', image_storage_path=value+'\\images')
                data = saved
            elif path == 'storage/picker':
                if picker_mode == 'failed':
                    return await route.fulfill(status=409, json={
                        'code':'storage_location_failed', 'message':'无法打开系统文件夹选择窗口，请直接填写路径后保存',
                        'detail':'Windows picker failed; returncode=7; stderr=empty'})
                if picker_mode == 'pending':
                    await release_picker.wait()
                    data = {'path': 'C:\\迟到的选择'}
                elif picker_mode == 'selected': data = {'path': 'C:\\已选择'}
                else: data = {'path': None}
            elif path == 'system':
                data = {key: {'ready':True,'detail':'ready'} for key in ['python','playwright','chromium','cookie','yt_dlp','ffmpeg']}
                data.update(saved)
            elif path == 'summary/config': data = {'configured': False, 'model':'', 'base_url':''}
            elif path == 'transcription/config': data = {'configured':False, 'provider':'siliconflow','has_api_key':False}
            elif path.endswith('/status'): data = {'status':'ready'}
            elif path == 'material-tags': data = {'tags':[], 'assignments':{}}
            elif path.startswith('jobs'): data = {'jobs':[]}
            else: data = {}
            await route.fulfill(json=data)
        await page.route('**/api/**', handle)
        await page.goto(static_app)
        await expect(page.locator('#storage-editor')).to_be_hidden()
        await page.get_by_role('button', name='更改位置', exact=True).click()
        await expect(page.locator('#storage-path-input')).to_have_value('C:\\素材')
        assert 'storage/picker' not in calls
        await page.locator('#storage-browse').click()
        await expect(page.locator('#storage-path-feedback')).to_contain_text('选择窗口')
        await page.locator('#storage-error-details summary').click()
        await expect(page.locator('#storage-error-detail')).to_contain_text('returncode=7')
        await expect(page.locator('#storage-path-input')).to_be_enabled()
        await expect(page.locator('#storage-save')).to_be_enabled()
        await page.locator('#storage-path-input').fill('C:\\不存在')
        await page.locator('#storage-save').click()
        await expect(page.locator('#storage-path-feedback')).to_contain_text('文件夹不存在')
        await expect(page.locator('#storage-editor')).to_be_visible()
        assert saved['media_root_path'] == 'C:\\素材'
        await page.locator('#storage-path-input').fill('C:\\用户\\中文 O\'Brien')
        await page.locator('#storage-path-input').press('Enter')
        await expect(page.locator('#storage-editor')).to_be_hidden()
        await expect(page.locator('#video-storage-path')).to_contain_text("中文 O'Brien")
        assert len(writes) == 2
        await page.reload()
        await page.locator('#storage-change').click()
        await expect(page.locator('#storage-path-input')).to_have_value("C:\\用户\\中文 O'Brien")
        picker_mode = 'selected'
        await page.locator('#storage-browse').click()
        await expect(page.locator('#storage-path-input')).to_have_value('C:\\已选择')
        assert len(writes) == 2, 'Browsing must not save before explicit Save'
        await page.locator('#storage-cancel').click()
        await expect(page.locator('#storage-editor')).to_be_hidden()
        await page.locator('#storage-change').click()
        await expect(page.locator('#storage-path-input')).to_have_value(saved['media_root_path'])
        picker_mode = 'pending'
        await page.locator('#storage-browse').click()
        await expect(page.locator('#storage-browse')).to_be_disabled()
        await expect(page.locator('#storage-save')).to_be_enabled()
        await page.locator('#storage-path-input').fill('C:\\手动最终位置')
        await page.locator('#storage-save').click()
        await expect(page.locator('#storage-editor')).to_be_hidden()
        release_picker.set()
        await expect(page.locator('#storage-browse')).to_be_enabled()
        assert saved['media_root_path'] == 'C:\\手动最终位置'
        await page.locator('#storage-change').click()
        await expect(page.locator('#storage-path-input')).to_have_value('C:\\手动最终位置')
        await page.locator('#storage-editor').screenshot(path=f'/tmp/voxpull-storage-editor-{width}.png')
        boxes = [await page.locator('#'+name).bounding_box() for name in ['storage-browse','storage-cancel','storage-save']]
        assert max(box['y'] for box in boxes) - min(box['y'] for box in boxes) <= 1
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert errors == []
        await browser.close()
