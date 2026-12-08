"""Kuaishou short-video and photo share parser."""
import json
import re
from urllib.parse import urlparse

from nonebot import logger

from .common import build_request_headers

KUAISHOU_LINK_PATTERN = re.compile(
    r'https?://(?:v\.kuaishou\.com/[A-Za-z0-9]+|(?:www\.)?kuaishou\.com/(?:short-video|f)/[^\s<>"\'\\\[\]()]+)',
    re.I,
)

INIT_STATE_PATTERN = re.compile(r'window\.INIT_STATE\s*=\s*(\{.*?\})\s*;?\s*</script>', re.S)
APOLLO_STATE_PATTERN = re.compile(r'window\.__APOLLO_STATE__\s*=\s*(\{.*?\})\s*;?\s*(?:window\.|</script>)', re.S)


def _find_photo_object(node):
    """Recursively locate a Kuaishou photo dictionary containing caption/mainMvUrls/ext_params."""
    if isinstance(node, dict):
        if any(k in node for k in ('mainMvUrls', 'photoUrl', 'manifest')) and (
            'caption' in node or 'userName' in node or 'photoId' in node
        ):
            return node
        if 'photo' in node and isinstance(node['photo'], dict):
            found = _find_photo_object(node['photo'])
            if found:
                return found
        for value in node.values():
            found = _find_photo_object(value)
            if found:
                return found
    elif isinstance(node, list):
        for item in node:
            found = _find_photo_object(item)
            if found:
                return found
    return None


class KuaishouParser:
    name = 'kuaishou'

    def __init__(self, hot_comment_count: int = 5):
        self.hot_comment_count = max(0, min(10, int(hot_comment_count)))

    def extract_links(self, text: str) -> list[str]:
        return [m.group(0).rstrip('，。！？,.;!') for m in KUAISHOU_LINK_PATTERN.finditer(text or '')]

    async def parse(self, session, url: str) -> dict:
        headers = build_request_headers(
            is_video=False,
            referer='https://www.kuaishou.com/',
            user_agent=(
                'Mozilla/5.0 (iPhone; CPU iPhone OS 17_0 like Mac OS X) '
                'AppleWebKit/605.1.15 (KHTML, like Gecko) Version/17.0 Mobile/15E148 Safari/604.1'
            ),
        )
        async with session.get(url, headers=headers, allow_redirects=True) as resp:
            resp.raise_for_status()
            final_url = str(resp.url)
            html = await resp.text()

        photo = None
        for pattern in (INIT_STATE_PATTERN, APOLLO_STATE_PATTERN):
            match = pattern.search(html)
            if not match:
                continue
            try:
                state = json.loads(match.group(1))
            except json.JSONDecodeError:
                continue
            photo = _find_photo_object(state)
            if photo:
                break

        if not photo:
            raise RuntimeError('Unable to extract Kuaishou media payload')

        caption = str(photo.get('caption') or photo.get('title') or '快手作品').strip()
        author = str(photo.get('userName') or (photo.get('author') or {}).get('name') or '快手用户')
        avatar = photo.get('headUrl') or (photo.get('author') or {}).get('headUrl') or ''
        cover_urls = [
            item.get('url')
            for item in (photo.get('coverUrls') or [])
            if isinstance(item, dict) and item.get('url')
        ]
        cover = cover_urls[0] if cover_urls else (photo.get('coverUrl') or '')

        video_urls = []
        mv_urls = [
            item.get('url')
            for item in (photo.get('mainMvUrls') or [])
            if isinstance(item, dict) and item.get('url')
        ]
        if mv_urls:
            video_urls.append(mv_urls)
        elif photo.get('photoUrl'):
            video_urls.append([photo['photoUrl']])

        image_urls = []
        atlas = (photo.get('ext_params') or {}).get('atlas') or {}
        cdn_list = atlas.get('cdn') or []
        atlas_list = atlas.get('list') or []
        if cdn_list and atlas_list:
            cdn_host = cdn_list[0]
            for path in atlas_list:
                if isinstance(path, str) and path:
                    image_urls.append(f'https://{cdn_host}{path}')

        duration_ms = photo.get('duration') or 0
        duration = int(duration_ms / 1000) if isinstance(duration_ms, (int, float)) and duration_ms > 1000 else int(duration_ms or 0)
        item_id = str(photo.get('photoId') or urlparse(final_url).path.rstrip('/').split('/')[-1])

        logger.info(f'[小睦解析] 快手解析成功：{item_id}')
        return {
            'platform': 'kuaishou',
            'item_id': item_id,
            'title': caption,
            'desc': caption,
            'author': author,
            'avatar': avatar,
            'cover': cover,
            'timestamp': photo.get('timestamp'),
            'duration': duration,
            'stats': {
                'like': photo.get('likeCount') or photo.get('realLikeCount'),
                'reply': photo.get('commentCount'),
                'favorite': photo.get('collectCount'),
                'share': photo.get('shareCount'),
                'view': photo.get('viewCount'),
            },
            'video_urls': video_urls,
            'image_urls': image_urls,
            'audio_urls': [],
            'video_headers': build_request_headers(is_video=True, referer='https://www.kuaishou.com/'),
            'image_headers': build_request_headers(is_video=False, referer='https://www.kuaishou.com/'),
            'hot_comments': [],
        }
