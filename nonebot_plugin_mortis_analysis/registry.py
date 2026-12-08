"""Centralized platform registry, aliases, and resource key extraction."""
import re
from urllib.parse import urlparse

from .core.github import parse_github_target
from .share_links import extract_bilibili_link, extract_github_link, message_text

PLATFORM_DISPLAY = {
    'bilibili': '哔哩哔哩',
    'dy': '抖音',
    'xiaohongshu': '小红书',
    'kuaishou': '快手',
    'github': 'GitHub',
    'netease': '网易云音乐',
}

PLATFORM_ALIASES = {
    'bilibili': 'bilibili', 'bili': 'bilibili', 'b站': 'bilibili', '哔哩哔哩': 'bilibili',
    'dy': 'dy', 'douyin': 'dy', '抖音': 'dy',
    'xiaohongshu': 'xiaohongshu', 'xhs': 'xiaohongshu', '小红书': 'xiaohongshu',
    'kuaishou': 'kuaishou', 'ks': 'kuaishou', '快手': 'kuaishou',
    'github': 'github', 'gh': 'github',
    'netease': 'netease', 'ncm': 'netease', '网易云': 'netease', '网易云音乐': 'netease',
}


def resolve_platform_alias(name: str) -> str | None:
    key = (name or '').strip().lower()
    return PLATFORM_ALIASES.get(key)


def extract_resource_key(platform: str, message) -> str:
    """Return a normalized key for session-level deduplication, or empty string if none."""
    text = message_text(message)
    if platform == 'bilibili':
        url = extract_bilibili_link(message)
        if not url:
            return ''
        parsed = urlparse(url)
        return f'bilibili:{parsed.netloc.lower()}{parsed.path}?{parsed.query}'
    if platform == 'github':
        url = extract_github_link(message)
        target = parse_github_target(url) if url else None
        return target['resource_key'] if target else ''
    match = re.search(r'https?://[^\s<>"\'\\\[\]()]+', text, re.I)
    if match:
        return f'{platform}:{match.group(0).rstrip("，。！？,.;!")}'
    return ''
