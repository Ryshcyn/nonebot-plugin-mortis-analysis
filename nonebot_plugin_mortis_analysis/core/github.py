"""GitHub repository, issue, pull request, and release parser."""
from datetime import datetime
import re
from urllib.parse import unquote, urlparse

from nonebot import logger

from .network import get_client

GITHUB_URL_PATTERN = re.compile(
    r'https?://(?:www\.)?github\.com/([A-Za-z0-9_.-]+)/([A-Za-z0-9_.-]+)'
    r'(?:/(issues|pull)/(\d+)|/releases/tag/([^\s<>"\'\\\[\]()/?#]+))?',
    re.I,
)

RESERVED_OWNERS = {
    'about', 'account', 'collections', 'contact', 'enterprise', 'events',
    'explore', 'features', 'issues', 'login', 'logout', 'marketplace',
    'new', 'notifications', 'organizations', 'orgs', 'pricing', 'pulls',
    'search', 'security', 'sessions', 'settings', 'signup', 'sponsors',
    'stars', 'topics', 'trending', 'users', 'watching',
}


def parse_github_target(url: str) -> dict | None:
    """Parse a GitHub URL into structured target info."""
    if not url:
        return None
    match = GITHUB_URL_PATTERN.search(url)
    if not match:
        return None
    owner, repo, kind, number, tag = match.groups()
    if owner.lower() in RESERVED_OWNERS:
        return None
    repo = repo.removesuffix('.git')
    if kind and number:
        return {
            'kind': kind.lower(),
            'owner': owner,
            'repo': repo,
            'number': int(number),
            'canonical_url': f'https://github.com/{owner}/{repo}/{kind.lower()}/{number}',
            'resource_key': f'github:{owner.lower()}/{repo.lower()}:{kind.lower()}:{number}',
        }
    if tag:
        decoded_tag = unquote(tag)
        return {
            'kind': 'release',
            'owner': owner,
            'repo': repo,
            'tag': decoded_tag,
            'canonical_url': f'https://github.com/{owner}/{repo}/releases/tag/{tag}',
            'resource_key': f'github:{owner.lower()}/{repo.lower()}:release:{decoded_tag}',
        }
    return {
        'kind': 'repo',
        'owner': owner,
        'repo': repo,
        'canonical_url': f'https://github.com/{owner}/{repo}',
        'resource_key': f'github:{owner.lower()}/{repo.lower()}',
    }


def _iso_to_timestamp(value: str | None) -> int | None:
    if not value:
        return None
    try:
        return int(datetime.fromisoformat(value.replace('Z', '+00:00')).timestamp())
    except ValueError:
        return None


def _truncate(text: str | None, limit: int = 500) -> str:
    cleaned = (text or '').strip()
    if len(cleaned) <= limit:
        return cleaned
    return cleaned[: limit - 1].rstrip() + '…'


class GitHubParser:
    name = 'github'

    def __init__(self, *, token: str = '', hot_comment_count: int = 5):
        self.token = (token or '').strip()
        self.hot_comment_count = max(0, min(10, int(hot_comment_count)))

    def extract_links(self, text: str) -> list[str]:
        return [m.group(0).rstrip('，。！？,.;!/') for m in GITHUB_URL_PATTERN.finditer(text or '')]

    def _headers(self) -> dict[str, str]:
        headers = {
            'Accept': 'application/vnd.github+json',
            'User-Agent': 'nonebot-plugin-mortis-analysis',
            'X-GitHub-Api-Version': '2022-11-28',
        }
        if self.token:
            headers['Authorization'] = f'Bearer {self.token}'
        return headers

    async def _get_json(self, url: str) -> dict | list:
        client = get_client()
        response = await client.get(url, headers=self._headers(), timeout=15)
        if response.status_code == 403 and response.headers.get('X-RateLimit-Remaining') == '0':
            raise PermissionError('GitHub API rate limit exceeded')
        if response.status_code == 404:
            raise FileNotFoundError('GitHub resource not found')
        response.raise_for_status()
        return response.json()

    async def parse(self, url: str) -> dict:
        target = parse_github_target(url)
        if not target:
            raise ValueError('Invalid GitHub URL')
        kind = target['kind']
        owner = target['owner']
        repo = target['repo']
        if kind == 'repo':
            return await self._parse_repo(owner, repo, target)
        if kind in {'issues', 'pull'}:
            return await self._parse_issue_or_pr(owner, repo, target['number'], kind, target)
        return await self._parse_release(owner, repo, target['tag'], target)

    async def _parse_repo(self, owner: str, repo: str, target: dict) -> dict:
        data = await self._get_json(f'https://api.github.com/repos/{owner}/{repo}')
        owner_info = data.get('owner') or {}
        license_name = (data.get('license') or {}).get('spdx_id') or (data.get('license') or {}).get('name') or ''
        if license_name == 'NOASSERTION':
            license_name = ''
        topics = [t for t in (data.get('topics') or [])[:6] if isinstance(t, str)]
        extra_tags = []
        if data.get('language'):
            extra_tags.append(f'语言 {data["language"]}')
        if license_name:
            extra_tags.append(f'协议 {license_name}')
        if data.get('archived'):
            extra_tags.append('已归档')
        if topics:
            extra_tags.append('#' + ' #'.join(topics[:4]))
        return {
            'platform': 'github',
            'item_id': f'{owner}/{repo}',
            'title': data.get('full_name') or f'{owner}/{repo}',
            'author': owner_info.get('login') or owner,
            'avatar': owner_info.get('avatar_url') or '',
            'cover': f'https://opengraph.githubassets.com/1/{owner}/{repo}',
            'timestamp': _iso_to_timestamp(data.get('pushed_at') or data.get('updated_at')),
            'duration': 0,
            'desc': _truncate(data.get('description') or '该仓库暂无简介', 400),
            'extra_tags': extra_tags,
            'custom_metrics': [
                {'icon': 'star', 'label': 'Star', 'value': data.get('stargazers_count')},
                {'icon': 'share', 'label': 'Fork', 'value': data.get('forks_count')},
                {'icon': 'comment', 'label': 'Issue', 'value': data.get('open_issues_count')},
                {'icon': 'heart', 'label': 'Watch', 'value': data.get('subscribers_count')},
            ],
            'url': data.get('html_url') or target['canonical_url'],
            'hot_comments': [],
        }

    async def _parse_issue_or_pr(self, owner: str, repo: str, number: int, kind: str, target: dict) -> dict:
        is_pr = kind == 'pull'
        endpoint = f'https://api.github.com/repos/{owner}/{repo}/{"pulls" if is_pr else "issues"}/{number}'
        data = await self._get_json(endpoint)
        user = data.get('user') or {}
        state = str(data.get('state') or 'open')
        if is_pr and data.get('merged'):
            state_label = '已合并 (Merged)'
        elif is_pr and data.get('draft'):
            state_label = '草稿 (Draft)'
        elif state == 'closed':
            state_label = '已关闭 (Closed)'
        else:
            state_label = '开放中 (Open)'
        labels = [item.get('name') for item in (data.get('labels') or []) if isinstance(item, dict) and item.get('name')]
        extra_tags = [f'状态 {state_label}']
        if labels:
            extra_tags.append('标签 ' + ', '.join(labels[:5]))
        reactions = data.get('reactions') or {}
        if is_pr:
            metrics = [
                {'icon': 'comment', 'label': '评论', 'value': data.get('comments')},
                {'icon': 'share', 'label': '提交', 'value': data.get('commits')},
                {'icon': 'star', 'label': '文件', 'value': data.get('changed_files')},
                {'icon': 'heart', 'label': '新增行', 'value': data.get('additions')},
            ]
        else:
            metrics = [
                {'icon': 'comment', 'label': '评论', 'value': data.get('comments')},
                {'icon': 'heart', 'label': '回应', 'value': reactions.get('total_count')},
                {'icon': 'star', 'label': '+1', 'value': reactions.get('+1')},
                {'icon': 'share', 'label': '编号', 'value': number},
            ]
        comments = []
        if self.hot_comment_count > 0 and (data.get('comments') or 0) > 0:
            try:
                raw_comments = await self._get_json(
                    f'https://api.github.com/repos/{owner}/{repo}/issues/{number}/comments?per_page={self.hot_comment_count}'
                )
                if isinstance(raw_comments, list):
                    for item in raw_comments[: self.hot_comment_count]:
                        c_user = item.get('user') or {}
                        c_react = item.get('reactions') or {}
                        comments.append({
                            'username': c_user.get('login') or 'GitHub User',
                            'avatar': c_user.get('avatar_url') or '',
                            'content': _truncate(item.get('body'), 240),
                            'like': c_react.get('total_count', 0),
                            'timestamp': _iso_to_timestamp(item.get('created_at')),
                            'is_author': bool(c_user.get('login') and c_user.get('login') == user.get('login')),
                        })
            except Exception as exc:
                logger.warning(f'[小睦解析] GitHub 评论读取失败：{type(exc).__name__}')
        prefix = 'PR' if is_pr else 'Issue'
        return {
            'platform': 'github',
            'item_id': f'{owner}/{repo} #{number}',
            'title': f'[{prefix} #{number}] {data.get("title") or ""}',
            'author': user.get('login') or owner,
            'avatar': user.get('avatar_url') or '',
            'cover': '',
            'timestamp': _iso_to_timestamp(data.get('created_at')),
            'duration': 0,
            'desc': _truncate(data.get('body') or '暂无正文描述', 480),
            'extra_tags': extra_tags,
            'custom_metrics': metrics,
            'url': data.get('html_url') or target['canonical_url'],
            'hot_comments': comments,
        }

    async def _parse_release(self, owner: str, repo: str, tag: str, target: dict) -> dict:
        data = await self._get_json(f'https://api.github.com/repos/{owner}/{repo}/releases/tags/{tag}')
        author = data.get('author') or {}
        assets = data.get('assets') or []
        downloads = sum(int(a.get('download_count') or 0) for a in assets if isinstance(a, dict))
        extra_tags = [f'标签 {data.get("tag_name") or tag}']
        if data.get('prerelease'):
            extra_tags.append('预发布 Pre-release')
        return {
            'platform': 'github',
            'item_id': f'{owner}/{repo} · {tag}',
            'title': data.get('name') or f'{repo} {tag}',
            'author': author.get('login') or owner,
            'avatar': author.get('avatar_url') or '',
            'cover': f'https://opengraph.githubassets.com/1/{owner}/{repo}',
            'timestamp': _iso_to_timestamp(data.get('published_at') or data.get('created_at')),
            'duration': 0,
            'desc': _truncate(data.get('body') or '暂无更新说明', 480),
            'extra_tags': extra_tags,
            'custom_metrics': [
                {'icon': 'star', 'label': '附件数', 'value': len(assets)},
                {'icon': 'share', 'label': '下载量', 'value': downloads},
                {'icon': 'heart', 'label': '回应', 'value': (data.get('reactions') or {}).get('total_count', 0)},
                {'icon': 'comment', 'label': '仓库', 'value': None},
            ],
            'url': data.get('html_url') or target['canonical_url'],
            'hot_comments': [],
        }
