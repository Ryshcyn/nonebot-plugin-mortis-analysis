"""Bilibili AI summary and Bangumi metadata helpers."""
import asyncio

from nonebot import logger

from ..constants import BILIBILI_HEADER
from .network import get_client


async def fetch_bili_ai_summary(video_obj, *, cid: int | None = None, up_mid: int | None = None, timeout: float = 8.0) -> str:
    """Fetch Bilibili AI conclusion text when available; return empty string on failure."""
    try:
        result = await asyncio.wait_for(
            video_obj.get_ai_conclusion(cid=cid, up_mid=up_mid),
            timeout=timeout,
        )
    except Exception as exc:
        logger.debug(f'[小睦解析] B站 AI 总结不可用：{type(exc).__name__}')
        return ''
    if not isinstance(result, dict):
        return ''
    model_result = result.get('model_result') or {}
    summary = str(model_result.get('summary') or '').strip()
    outline = model_result.get('outline') or []
    parts = []
    if summary:
        parts.append(summary)
    if isinstance(outline, list):
        bullets = [
            f'• {item["title"].strip()}'
            for item in outline[:4]
            if isinstance(item, dict) and str(item.get('title') or '').strip()
        ]
        if bullets:
            parts.append('\n'.join(bullets))
    return '\n'.join(parts).strip()


async def fetch_bangumi_info(*, ep_id: int | None = None, season_id: int | None = None, sessdata: str = '') -> dict:
    """Fetch Bilibili Bangumi season/episode metadata."""
    params = {}
    if ep_id:
        params['ep_id'] = str(ep_id)
    elif season_id:
        params['season_id'] = str(season_id)
    else:
        raise ValueError('Bangumi ep_id or season_id required')

    headers = dict(BILIBILI_HEADER)
    if sessdata:
        headers['Cookie'] = f'SESSDATA={sessdata}'
    client = get_client()
    response = await client.get(
        'https://api.bilibili.com/pgc/view/web/season',
        params=params,
        headers=headers,
        timeout=15,
    )
    response.raise_for_status()
    payload = response.json()
    if payload.get('code') != 0 or not isinstance(payload.get('result'), dict):
        raise RuntimeError(payload.get('message') or 'Bangumi API error')
    result = payload['result']
    stat = result.get('stat') or {}
    rating = result.get('rating') or {}
    episode_title = ''
    if ep_id:
        for ep in result.get('episodes') or []:
            if isinstance(ep, dict) and ep.get('id') == ep_id:
                episode_title = ep.get('share_copy') or ep.get('long_title') or ep.get('title') or ''
                break
    title = result.get('title') or '哔哩哔哩番剧'
    if episode_title and episode_title not in title:
        title = f'{title} · {episode_title}'
    extra_tags = []
    if rating.get('score'):
        extra_tags.append(f'评分 {rating["score"]}')
    if result.get('new_ep', {}).get('desc'):
        extra_tags.append(str(result['new_ep']['desc']))
    return {
        'platform': 'bilibili',
        'item_id': f'ep{ep_id}' if ep_id else f'ss{season_id}',
        'title': title,
        'author': result.get('up_info', {}).get('uname') or result.get('type_name') or '哔哩哔哩番剧',
        'avatar': result.get('up_info', {}).get('avatar') or '',
        'cover': result.get('cover') or '',
        'timestamp': None,
        'duration': 0,
        'desc': str(result.get('evaluate') or '').strip(),
        'extra_tags': extra_tags,
        'stats': {
            'like': stat.get('likes'),
            'reply': stat.get('reply'),
            'favorite': stat.get('favorites'),
            'share': stat.get('share'),
            'view': stat.get('views'),
            'coin': stat.get('coins'),
            'danmaku': stat.get('danmakus'),
        },
        'url': result.get('link') or f'https://www.bilibili.com/bangumi/play/{"ep" + str(ep_id) if ep_id else "ss" + str(season_id)}',
    }
