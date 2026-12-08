"""Tests for GitHub repository, issue, pull request, and release parser."""
import atexit
import importlib
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import nonebot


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


class GitHubParserTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        _ensure_plugin_loaded()
        cls.github = importlib.import_module('nonebot_plugin_mortis_analysis.core.github')

    def test_parse_github_targets(self):
        parse_github_target = self.github.parse_github_target
        repo = parse_github_target('https://github.com/Ryshcyn/nonebot-plugin-mortis-analysis')
        self.assertEqual(repo['kind'], 'repo')
        self.assertEqual(repo['owner'], 'Ryshcyn')
        self.assertEqual(repo['repo'], 'nonebot-plugin-mortis-analysis')
        self.assertEqual(repo['resource_key'], 'github:ryshcyn/nonebot-plugin-mortis-analysis')

        issue = parse_github_target('https://github.com/Ryshcyn/nonebot-plugin-mortis-analysis/issues/12')
        self.assertEqual(issue['kind'], 'issues')
        self.assertEqual(issue['number'], 12)

        pr = parse_github_target('https://github.com/Ryshcyn/nonebot-plugin-mortis-analysis/pull/34')
        self.assertEqual(pr['kind'], 'pull')
        self.assertEqual(pr['number'], 34)

        rel = parse_github_target('https://github.com/Ryshcyn/nonebot-plugin-mortis-analysis/releases/tag/v1.3.1')
        self.assertEqual(rel['kind'], 'release')
        self.assertEqual(rel['tag'], 'v1.3.1')

        self.assertIsNone(parse_github_target('https://github.com/settings/profile'))
        self.assertIsNone(parse_github_target('https://github.com/explore/topics'))

    async def test_parse_repo_payload(self):
        parser = self.github.GitHubParser()
        sample = {
            'full_name': 'Ryshcyn/nonebot-plugin-mortis-analysis',
            'owner': {'login': 'Ryshcyn', 'avatar_url': 'https://avatars.githubusercontent.com/u/1'},
            'description': '小睦解析插件',
            'language': 'Python',
            'license': {'spdx_id': 'MulanPSL-2.0'},
            'topics': ['nonebot2', 'bilibili'],
            'stargazers_count': 128,
            'forks_count': 16,
            'open_issues_count': 3,
            'subscribers_count': 9,
            'pushed_at': '2026-12-08T07:00:00Z',
            'html_url': 'https://github.com/Ryshcyn/nonebot-plugin-mortis-analysis',
        }
        with patch.object(parser, '_get_json', AsyncMock(return_value=sample)):
            data = await parser.parse('https://github.com/Ryshcyn/nonebot-plugin-mortis-analysis')
        self.assertEqual(data['platform'], 'github')
        self.assertEqual(data['title'], 'Ryshcyn/nonebot-plugin-mortis-analysis')
        self.assertEqual(data['custom_metrics'][0]['label'], 'Star')
        self.assertEqual(data['custom_metrics'][0]['value'], 128)
        self.assertIn('语言 Python', data['extra_tags'])
        self.assertIn('协议 MulanPSL-2.0', data['extra_tags'])

    async def test_parse_pr_and_comments(self):
        parser = self.github.GitHubParser(hot_comment_count=2)
        pr_payload = {
            'title': 'Add GitHub parser',
            'state': 'closed',
            'merged': True,
            'user': {'login': 'Ryshcyn', 'avatar_url': 'https://avatars.githubusercontent.com/u/1'},
            'body': 'Support repo, issue, PR, and release cards.',
            'labels': [{'name': 'enhancement'}],
            'comments': 1,
            'commits': 3,
            'changed_files': 5,
            'additions': 200,
            'created_at': '2026-12-08T06:00:00Z',
        }
        comments_payload = [{
            'user': {'login': 'reviewer', 'avatar_url': 'https://avatars.githubusercontent.com/u/2'},
            'body': 'LGTM!',
            'reactions': {'total_count': 2},
            'created_at': '2026-12-08T06:30:00Z',
        }]
        with patch.object(parser, '_get_json', AsyncMock(side_effect=[pr_payload, comments_payload])):
            data = await parser.parse('https://github.com/Ryshcyn/nonebot-plugin-mortis-analysis/pull/5')
        self.assertIn('[PR #5]', data['title'])
        self.assertIn('状态 已合并 (Merged)', data['extra_tags'])
        self.assertEqual(len(data['hot_comments']), 1)
        self.assertEqual(data['hot_comments'][0]['username'], 'reviewer')


if __name__ == '__main__':
    unittest.main()
