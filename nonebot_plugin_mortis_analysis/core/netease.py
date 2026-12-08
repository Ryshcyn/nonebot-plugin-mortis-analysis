"""NetEase Cloud Music share parser."""
import os
import re

from nonebot import logger
from nonebot.adapters.onebot.v11 import Message, MessageSegment

from ..constants import COMMON_HEADER, NETEASE_TEMP_API, NETEASE_TEMP_API_FALLBACK
from .common import download_audio
from .network import get_client


async def handle_netease(bot, event, *, matcher, nickname: str, upload_both) -> None:
    message = str(event.message)
    client = get_client()
    if "163cn.tv" in message:
        try:
            short_match = re.search(r"(http:|https:)\/\/163cn\.tv\/([a-zA-Z0-9]+)", message)
            if not short_match:
                raise ValueError("short link missing")
            head_resp = await client.head(short_match.group(0), follow_redirects=True, timeout=15)
            message = str(head_resp.url)
        except Exception as exc:
            logger.error(f"[NCM] 短链解析失败: {exc}")
            await matcher.finish(Message(f"❌ {nickname}无法解析此网易云短链接。"))

    match = re.search(r"id=(\d+)", message)
    if not match:
        await matcher.finish(Message(f"❌ {nickname}未能在链接中找到歌曲 ID。"))

    ncm_id = match.group(1)
    logger.info(f"[NCM] 歌曲 ID: {ncm_id}")

    api_candidates = [
        ("main", NETEASE_TEMP_API.replace('{}', ncm_id)),
        ("fallback", NETEASE_TEMP_API_FALLBACK.replace('{}', ncm_id)),
    ]

    ncm_url = None
    ncm_cover = None
    ncm_singer = '未知歌手'
    ncm_title = f'网易云歌曲_{ncm_id}'
    last_error = None

    for api_name, api_url in api_candidates:
        try:
            response = await client.get(api_url, headers=COMMON_HEADER, timeout=15)
            if response.status_code != 200:
                last_error = f"HTTP {response.status_code}"
                logger.warning(f"[NCM][{api_name}] 接口状态异常: {response.status_code}")
                continue

            resp_json = response.json()
            if api_name == "main":
                if resp_json.get('code') != 0:
                    last_error = resp_json.get('message', '未知错误')
                    continue
                data_list = resp_json.get('data')
                if not isinstance(data_list, list) or not data_list:
                    last_error = '接口未返回有效歌曲数据'
                    continue
                song_data = data_list[0]
                singers = song_data.get('singers') or []
                singer_names = [
                    singer.get('name') for singer in singers
                    if isinstance(singer, dict) and singer.get('name')
                ]
                ncm_url = song_data.get('url')
                ncm_cover = song_data.get('picurl')
                ncm_singer = ' / '.join(singer_names) if singer_names else '未知歌手'
                ncm_title = song_data.get('name') or f'网易云歌曲_{ncm_id}'
            else:
                if resp_json.get('status') != 200:
                    last_error = resp_json.get('msg', '未知错误')
                    continue
                ncm_url = resp_json.get('url')
                ncm_cover = resp_json.get('pic')
                ncm_singer = resp_json.get('ar_name') or '未知歌手'
                ncm_title = resp_json.get('name') or f'网易云歌曲_{ncm_id}'

            if ncm_url:
                logger.info(f"[NCM] 使用 {api_name} 接口解析成功")
                break
            last_error = '未获取到播放链接'
        except Exception as exc:
            last_error = str(exc)
            logger.error(f"[NCM][{api_name}] 接口请求失败: {exc}")

    if not ncm_url:
        await matcher.finish(f"❌ 未获取到播放链接，主备接口均失败：{last_error or '未知错误'}")
        return

    segments = []
    if ncm_cover:
        segments.append(MessageSegment.image(ncm_cover))
    segments.append(MessageSegment.text(
        f'{nickname}开始识别\n来源：网易云音乐\n歌名：{ncm_title} - {ncm_singer}'
    ))
    await matcher.send(Message(segments))

    ncm_music_path = None
    try:
        ncm_music_path = await download_audio(ncm_url)
        await matcher.send(Message(MessageSegment.record(ncm_music_path)))
        await upload_both(
            bot, event, ncm_music_path,
            f'{ncm_title}-{ncm_singer}.{ncm_music_path.split(".")[-1]}',
        )
    except Exception as exc:
        logger.error(f"[NCM] 音频下载/发送失败: {exc}")
        await matcher.send("❌ 音频下载或发送失败。")
    finally:
        if ncm_music_path and os.path.exists(ncm_music_path):
            os.unlink(ncm_music_path)
