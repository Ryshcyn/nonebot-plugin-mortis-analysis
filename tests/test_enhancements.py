"""Tests for P0/P1/P2 enhancements: dedupe, stream selection, Kuaishou, aliases, and links."""
import atexit
import importlib
import json
import os
from pathlib import Path
import tempfile
import unittest

import nonebot
from nonebot.adapters.onebot.v11 import Message


def _ensure_plugin_loaded():
    try:
        nonebot.get_driver()
    except ValueError:
        tmpdir = tempfile.TemporaryDirectory()
        atexit.register(tmpdir.cleanup)
        original = Path.cwd()
        try:
            os.chdir(tmpdir.name)
            nonebot.init(driver='~fastapi', _env_file=None, localstore_use_cwd=True, log_level='WARNING')
            nonebot.load_plugin('nonebot_plugin_mortis_analysis')
        finally:
            os.chdir(original)
        return
    if not nonebot.get_plugin('nonebot_plugin_mortis_analysis'):
        nonebot.load_plugin('nonebot_plugin_mortis_analysis')


class EnhancementTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        _ensure_plugin_loaded()
        cls.kuaishou = importlib.import_module('nonebot_plugin_mortis_analysis.core.kuaishou')
        cls.delivery = importlib.import_module('nonebot_plugin_mortis_analysis.delivery')
        cls.registry = importlib.import_module('nonebot_plugin_mortis_analysis.registry')
        cls.runtime = importlib.import_module('nonebot_plugin_mortis_analysis.runtime')
        cls.share_links = importlib.import_module('nonebot_plugin_mortis_analysis.share_links')

    async def test_dedupe_guard_ttl_and_failure_release(self):
        guard = self.runtime.DedupeGuard()
        self.assertTrue(await guard.try_acquire('group1', 'bili:BV1', 60))
        self.assertFalse(await guard.try_acquire('group1', 'bili:BV1', 60))
        self.assertTrue(await guard.try_acquire('group2', 'bili:BV1', 60))
        await guard.release('group1', 'bili:BV1', remember=False)
        self.assertTrue(await guard.try_acquire('group1', 'bili:BV1', 60))
        await guard.release('group1', 'bili:BV1', remember=True)
        self.assertFalse(await guard.try_acquire('group1', 'bili:BV1', 60))
        await guard.release('group2', 'bili:BV1', remember=False)

    def test_select_dash_video_stream_downgrades_when_over_budget(self):
        videos = [
            {'height': 1080, 'codecs': 'avc1.640028', 'bandwidth': 6_000_000},
            {'height': 720, 'codecs': 'avc1.64001f', 'bandwidth': 3_000_000},
            {'height': 480, 'codecs': 'avc1.64001e', 'bandwidth': 1_000_000},
        ]
        audio = {'bandwidth': 128_000}
        picked_short = self.delivery.select_dash_video_stream(videos, audio, duration=60, max_bytes=80 * 1024 * 1024)
        self.assertEqual(picked_short['height'], 720)
        picked_long = self.delivery.select_dash_video_stream(videos, audio, duration=300, max_bytes=80 * 1024 * 1024)
        self.assertEqual(picked_long['height'], 480)

    def test_mobile_bangumi_inline_bv_and_github_links(self):
        self.assertEqual(
            self.share_links.extract_bilibili_link(Message('https://m.bilibili.com/video/BV178xW6cE6G?p=2')),
            'https://m.bilibili.com/video/BV178xW6cE6G?p=2',
        )
        self.assertEqual(
            self.share_links.extract_bilibili_link(Message('https://www.bilibili.com/bangumi/play/ep123456')),
            'https://www.bilibili.com/bangumi/play/ep123456',
        )
        self.assertEqual(
            self.share_links.extract_bilibili_link(Message('快看这个视频 BV178xW6cE6G 太强了')),
            'https://www.bilibili.com/video/BV178xW6cE6G',
        )
        self.assertEqual(
            self.share_links.extract_github_link(Message('推荐一个插件 https://github.com/Ryshcyn/nonebot-plugin-mortis-analysis！')),
            'https://github.com/Ryshcyn/nonebot-plugin-mortis-analysis',
        )

    def test_platform_aliases(self):
        resolve_platform_alias = self.registry.resolve_platform_alias
        self.assertEqual(resolve_platform_alias('B站'), 'bilibili')
        self.assertEqual(resolve_platform_alias('抖音'), 'dy')
        self.assertEqual(resolve_platform_alias('小红书'), 'xiaohongshu')
        self.assertEqual(resolve_platform_alias('快手'), 'kuaishou')
        self.assertEqual(resolve_platform_alias('GitHub'), 'github')
        self.assertEqual(resolve_platform_alias('网易云'), 'netease')
        self.assertIsNone(resolve_platform_alias('unknown'))

    async def test_kuaishou_parser_extracts_init_state(self):
        parser = self.kuaishou.KuaishouParser()
        links = parser.extract_links('看看这个 https://v.kuaishou.com/abc123 快手视频')
        self.assertEqual(links, ['https://v.kuaishou.com/abc123'])

        payload = {
            'tusjoh': {
                'photo': {
                    'photoId': 'ks999',
                    'caption': '快手测试视频',
                    'userName': '测试作者',
                    'headUrl': 'https://tx2.a.kwimgs.com/head.jpg',
                    'coverUrls': [{'url': 'https://tx2.a.kwimgs.com/cover.jpg'}],
                    'mainMvUrls': [{'url': 'https://tx2.a.kwimgs.com/video.mp4'}],
                    'duration': 15000,
                    'likeCount': 88,
                    'commentCount': 12,
                }
            }
        }
        html = f'<script>window.INIT_STATE = {json.dumps(payload)};</script>'

        class FakeResp:
            url = 'https://www.kuaishou.com/short-video/ks999'

            def raise_for_status(self):
                pass

            async def text(self):
                return html

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

        class FakeSession:
            def get(self, *args, **kwargs):
                return FakeResp()

        data = await parser.parse(FakeSession(), links[0])
        self.assertEqual(data['platform'], 'kuaishou')
        self.assertEqual(data['item_id'], 'ks999')
        self.assertEqual(data['duration'], 15)
        self.assertEqual(data['video_urls'], [['https://tx2.a.kwimgs.com/video.mp4']])


if __name__ == '__main__':
    unittest.main()
