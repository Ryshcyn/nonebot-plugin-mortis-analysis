"""Ordered long-card and media delivery shared by platform handlers."""
import asyncio
from pathlib import Path
import re
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from bilibili_api import video, Credential
from bilibili_api.opus import Opus
from nonebot import logger
from nonebot.adapters.onebot.v11 import MessageSegment

from .card import render_card
from .opus import parse_opus_content
from .runtime import get_download_semaphore
from .settings import get_store
from .share_links import extract_message_links
from .video_limits import VideoLimitExceeded, maximum_bytes, check_size, check_metadata, send_limit_notice


def select_dash_video_stream(videos: list[dict], audio: dict, duration: int, max_bytes: int) -> dict:
    """Pick the best AVC stream (preferring <=720p) estimated to fit within max_bytes."""
    compatible = [s for s in videos if str(s.get('codecs', '')).startswith('avc')]
    candidates = compatible or videos
    audio_bw = int(audio.get('bandwidth') or 0)

    def estimated_bytes(stream: dict) -> float:
        video_bw = int(stream.get('bandwidth') or 0)
        if duration and duration > 0 and video_bw > 0:
            return (video_bw + audio_bw) * duration / 8.0 * 1.05
        return 0.0

    fitting = [s for s in candidates if estimated_bytes(s) <= max_bytes]
    pool = fitting or candidates
    under_720 = [s for s in pool if int(s.get('height') or 0) <= 720]
    if under_720:
        return max(under_720, key=lambda s: (int(s.get('height') or 0), int(s.get('bandwidth') or 0)))
    return min(pool, key=lambda s: (abs(int(s.get('height') or 720) - 720), int(s.get('bandwidth') or 0)))


async def handle_bilibili_live(bot, event, room_id):
    """Read live-room metadata and send local images with a text fallback."""
    import aiohttp
    from bilibili_api import live
    from . import send_both
    from .core.common import CACHE_DIR, download_img
    info = await asyncio.wait_for(live.LiveRoom(room_display_id=room_id).get_room_info(), timeout=20)
    room = info.get('room_info') or {}
    anchor = (info.get('anchor_info') or {}).get('base_info') or {}
    status = {0: '未开播', 1: '直播中', 2: '轮播中'}.get(room.get('live_status'), '状态未知')
    lines = [f"{get_store().current()['nickname']}识别：哔哩哔哩直播",
             str(room.get('title') or '未命名直播间')]
    if anchor.get('uname'):
        lines.append('主播：' + str(anchor['uname']))
    lines.extend([status, f'https://live.bilibili.com/{room_id}'])
    text = MessageSegment.text('\n'.join(lines))
    paths, images = [], []
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=10)) as session:
            for url in dict.fromkeys(room.get(key) for key in ('cover', 'keyframe')):
                if not isinstance(url, str) or not url.startswith(('http://', 'https://')):
                    continue
                path = CACHE_DIR / (uuid4().hex + '.jpg')
                paths.append(path)
                try:
                    await download_img(url, path=str(path), session=session,
                                       headers={'Referer': 'https://live.bilibili.com/'})
                    if path.is_file() and path.stat().st_size:
                        images.append(MessageSegment.image(path.resolve().as_uri()))
                except Exception as exc:
                    logger.warning(f'[小睦解析] 直播图片读取失败：{type(exc).__name__}')
        if images:
            try:
                from nonebot.adapters.onebot.v11 import Message
                await send_both(bot, event, Message(images + [text]))
                return
            except Exception as exc:
                logger.warning(f'[小睦解析] 直播图片发送失败，发送文字信息：{type(exc).__name__}')
        await send_both(bot, event, text)
    finally:
        for path in paths:
            path.unlink(missing_ok=True)


async def handle_bilibili_bangumi(bot, event, *, ep_id: int | None = None, season_id: int | None = None):
    """Fetch Bilibili Bangumi metadata and send a Bilibili-themed card."""
    from . import send_both
    from .core.bili_ai import fetch_bangumi_info
    settings = get_store().current()
    try:
        data = await fetch_bangumi_info(
            ep_id=ep_id,
            season_id=season_id,
            sessdata=settings.get('bili_sessdata') or '',
        )
    except Exception as exc:
        logger.warning(f'[小睦解析] B站番剧读取失败：{type(exc).__name__}')
        await send_both(bot, event, MessageSegment.text('B站番剧信息暂时无法读取，请稍后重试。'))
        return
    await send_information(bot, event, data, [], bili=True)


async def handle_bilibili_opus(bot, event, url):
    """读取动态并发送全部正文与图片，为失败和超时返回明确提示。"""
    from . import send_both, send_forward_both, make_node_segment
    match = re.search(r'/(?:opus/)?(\d+)(?:/)?$', urlparse(url).path)
    if not match:
        await send_both(bot, event, MessageSegment.text('无法识别这条 B站动态链接，请重新分享原链接。'))
        return
    try:
        value = get_store().current()['bili_sessdata']
        info = await asyncio.wait_for(Opus(int(match.group(1)), Credential(sessdata=value or None)).get_info(), timeout=20)
        title, text, pictures = parse_opus_content(info)
    except asyncio.TimeoutError:
        await send_both(bot, event, MessageSegment.text('B站动态读取超时，请稍后重试。'))
        return
    except Exception as exc:
        logger.warning(f'[小睦解析] B站动态读取失败：{type(exc).__name__}')
        await send_both(bot, event, MessageSegment.text('B站动态暂时无法读取，请检查链接及登录凭据后重试。'))
        return
    if not text and not pictures:
        await send_both(bot, event, MessageSegment.text(f'{title}\n这条动态暂无可发送的正文或图片，请打开原链接查看。'))
        return
    nickname = get_store().current()['nickname']
    await send_both(bot, event, MessageSegment.text(f'{nickname}识别：B站动态，{title}' + ('\n' + text if text else '')))
    if pictures:
        nodes = [make_node_segment(bot.self_id, MessageSegment.image(url)) for url in pictures]
        await send_forward_both(bot, event, nodes)


async def handle_github(bot, event, url):
    """Parse GitHub repository / issue / PR / release links and send a themed card."""
    from . import send_both
    from .core.github import GitHubParser
    settings = get_store().current()
    parser = GitHubParser(
        token=settings.get('github_token') or '',
        hot_comment_count=settings.get('hot_comment_count', 5),
    )
    try:
        data = await parser.parse(url)
    except PermissionError:
        await send_both(bot, event, MessageSegment.text('GitHub API 请求达到速率限制，请配置 GitHub Token 或稍后重试。'))
        return
    except FileNotFoundError:
        await send_both(bot, event, MessageSegment.text('未找到对应的 GitHub 仓库或页面，可能为私有仓库或链接无效。'))
        return
    except Exception as exc:
        logger.warning(f'[小睦解析] GitHub 解析失败：{type(exc).__name__}')
        await send_both(bot, event, MessageSegment.text('GitHub 链接暂时无法解析，请稍后重试。'))
        return
    comments = data.pop('hot_comments', [])
    await send_information(bot, event, data, comments, bili=False)


def comment_state(event):
    from . import get_id_both, comment_shutdown_list_in_memory, comment_mode_map_in_memory
    sender = get_id_both(event)
    count = get_store().current()['hot_comment_count']
    return bool(count and sender not in comment_shutdown_list_in_memory), comment_mode_map_in_memory.get(str(sender), 'image')


async def send_information(bot, event, data, comments, bili=False):
    from . import send_both, send_forward_both, get_id_both, resolve_shutdown_list_in_memory
    from .core.comment import format_bili_comments_to_nodes, format_comments_to_nodes
    enabled, mode = comment_state(event)
    if get_id_both(event) in resolve_shutdown_list_in_memory:
        return False
    settings = get_store().current()
    show_comments = enabled and mode == 'image' and bool(comments)
    data = dict(data, brand=settings['nickname'], comments=comments if show_comments else [], show_comments=show_comments)
    try:
        image = await render_card(data)
    except Exception as exc:
        logger.warning(f'[小睦解析] 长图渲染失败：{type(exc).__name__}')
        lines = [data.get('title'), data.get('author'), data.get('desc'), data.get('ai_summary')]
        await send_both(bot, event, MessageSegment.text('\n'.join(str(x) for x in lines if x)))
        if enabled:
            mode = 'text'
    else:
        await send_both(bot, event, MessageSegment.image(image))
    if enabled and mode == 'text' and comments:
        formatter = format_bili_comments_to_nodes if bili else format_comments_to_nodes
        try:
            await send_forward_both(bot, event, formatter(bot.self_id, comments, data.get('title', ''), settings['nickname']))
        except Exception as exc:
            logger.warning(f'[小睦解析] 评论发送失败：{type(exc).__name__}')
    return True


async def send_local_video(bot, event, path):
    from . import send_both, get_id_both, resolve_shutdown_list_in_memory
    from .video_processing import probe
    if get_id_both(event) in resolve_shutdown_list_in_memory:
        return
    check_size(Path(path).stat().st_size, maximum_bytes())
    duration, _ = await probe(path)
    check_metadata(duration)
    await send_both(bot, event, MessageSegment.video(f'file://{path}'), timeout=300)


async def handle_bilibili_audio(bot, event, url):
    """Extract and send only the audio stream for a Bilibili video."""
    from . import send_both, upload_both
    from .core.bili23 import download_b_file
    from .core.common import CACHE_DIR
    settings = get_store().current()
    paths = []
    try:
        matched = re.fullmatch(r'/video/(BV[0-9A-Za-z]{10}|av[0-9]+)/?', urlparse(url).path, re.I)
        if not matched:
            await send_both(bot, event, MessageSegment.text('未找到有效的 B站视频编号。'))
            return
        identifier = matched.group(1)
        identity = {'aid': int(identifier[2:])} if identifier.lower().startswith('av') else {'bvid': identifier}
        v = video.Video(**identity, credential=Credential(sessdata=settings['bili_sessdata'] or None))
        info = await asyncio.wait_for(v.get_info(), timeout=20)
        page = int(parse_qs(urlparse(url).query).get('p', ['1'])[0]) - 1
        if page < 0 or page >= len(info.get('pages') or [None]):
            raise ValueError('Invalid page')
        streams = await asyncio.wait_for(v.get_download_url(page_index=page, html5=False), timeout=20)
        dash = streams.get('dash') or {}
        audio_list = dash.get('audio') or []
        if not audio_list:
            await send_both(bot, event, MessageSegment.text('未能获取到该视频的独立音频流。'))
            return
        audio_stream = audio_list[0]
        base = CACHE_DIR / uuid4().hex
        raw_path = str(base) + '.m4s'
        mp3_path = str(base) + '.mp3'
        paths.extend([raw_path, mp3_path])
        async with get_download_semaphore(settings.get('concurrency', 3)):
            await download_b_file(
                audio_stream.get('baseUrl') or audio_stream['base_url'],
                raw_path,
                lambda _: None,
                max_bytes=maximum_bytes(),
            )
            from .video_processing import run_process
            await run_process(
                'ffmpeg', '-v', 'error', '-y', '-i', raw_path,
                '-vn', '-b:a', '192k', mp3_path, timeout=90,
            )
        title = str(info.get('title') or identifier)[:60]
        await send_both(bot, event, MessageSegment.record(f'file://{mp3_path}'))
        try:
            await upload_both(bot, event, mp3_path, f'{title}.mp3')
        except Exception as exc:
            logger.warning(f'[小睦解析] 音频文件上传跳过：{type(exc).__name__}')
    except VideoLimitExceeded as exc:
        await send_limit_notice(bot, event, exc)
    except Exception as exc:
        logger.warning(f'[小睦解析] B站音频提取失败：{type(exc).__name__}')
        await send_both(bot, event, MessageSegment.text('B站音频提取失败，请检查链接或稍后重试。'))
    finally:
        for path in paths:
            Path(path).unlink(missing_ok=True)


async def handle_bilibili_video(bot, event, url):
    from . import send_both
    from .core.bili23 import download_b_file
    from .core.bili_ai import fetch_bili_ai_summary
    from .core.comment import get_bilibili_comments
    from .core.common import CACHE_DIR
    import aiohttp

    settings = get_store().current()
    paths = []
    information_sent = False
    try:
        matched = re.fullmatch(r'/video/(BV[0-9A-Za-z]{10}|av[0-9]+)/?', urlparse(url).path, re.I)
        if not matched:
            raise ValueError('Video ID missing')
        identifier = matched.group(1)
        identity = {'aid': int(identifier[2:])} if identifier.lower().startswith('av') else {'bvid': identifier}
        v = video.Video(**identity, credential=Credential(sessdata=settings['bili_sessdata'] or None))
        info = await asyncio.wait_for(v.get_info(), timeout=20)
        bvid = info.get('bvid') or (identifier if 'bvid' in identity else v.get_bvid())
        page = int(parse_qs(urlparse(url).query).get('p', ['1'])[0]) - 1
        pages = info.get('pages') or [None]
        if page < 0 or page >= len(pages):
            raise ValueError('Invalid page')
        page_info = pages[page] or {}
        duration = page_info.get('duration', info.get('duration', 0))
        cid = page_info.get('cid') or info.get('cid')
        owner = info.get('owner') or {}

        async def _load_comments():
            if not comment_state(event)[0]:
                return []
            async with aiohttp.ClientSession() as session:
                try:
                    loaded = await asyncio.wait_for(
                        get_bilibili_comments(session, info['aid'], settings['bili_sessdata'], bvid, owner.get('mid')),
                        timeout=12,
                    )
                    return loaded[:settings['hot_comment_count']]
                except Exception as exc:
                    logger.warning(f'[小睦解析] B站评论暂不可用，继续发送作品：{type(exc).__name__}')
                    return []

        async def _load_ai():
            if not settings.get('bili_ai_summary', True) or not settings.get('bili_sessdata'):
                return ''
            return await fetch_bili_ai_summary(v, cid=cid, up_mid=owner.get('mid'))

        comments, ai_summary = await asyncio.gather(_load_comments(), _load_ai())

        data = dict(
            platform='bilibili', bvid=bvid, title=info['title'], cover=info.get('pic'),
            avatar=owner.get('face'), author=owner.get('name', ''), timestamp=info.get('pubdate'),
            duration=duration, desc=info.get('desc', ''), ai_summary=ai_summary,
            stats=info.get('stat', {}),
        )
        if not await send_information(bot, event, data, comments, bili=True):
            return
        information_sent = True
        check_metadata(duration)
        streams = await asyncio.wait_for(v.get_download_url(page_index=page, html5=True), timeout=20)
        base = CACHE_DIR / uuid4().hex
        result = str(base) + '.mp4'
        paths.append(result)
        dash = streams.get('dash') or {}
        async with get_download_semaphore(settings.get('concurrency', 3)):
            if dash.get('video') and dash.get('audio'):
                audio = dash['audio'][0]
                stream = select_dash_video_stream(dash['video'], audio, int(duration or 0), maximum_bytes())
                vp, ap = str(base) + '.video.m4s', str(base) + '.audio.m4s'
                paths.extend([vp, ap])
                limit = maximum_bytes()
                await asyncio.gather(
                    download_b_file(stream.get('baseUrl') or stream['base_url'], vp, lambda _: None, max_bytes=limit),
                    download_b_file(audio.get('baseUrl') or audio['base_url'], ap, lambda _: None, max_bytes=limit),
                )
                check_size(Path(vp).stat().st_size + Path(ap).stat().st_size, limit)
                from .video_processing import run_process
                await run_process(
                    'ffmpeg', '-v', 'error', '-y', '-i', vp, '-i', ap,
                    '-c', 'copy', '-movflags', '+faststart', result, timeout=120,
                )
            else:
                segments = streams.get('durl') or []
                if len(segments) != 1:
                    raise RuntimeError('Unsupported segmented video')
                await download_b_file(segments[0]['url'], result, lambda _: None)
        await send_local_video(bot, event, result)
    except VideoLimitExceeded as exc:
        await send_limit_notice(bot, event, exc)
    except Exception as exc:
        logger.warning(f'[小睦解析] B站解析失败：{type(exc).__name__}')
        message = '作品信息已解析，但视频处理或发送未完成，请稍后重试。' if information_sent else '视频解析失败，请检查链接是否有效及平台登录凭据。'
        await send_both(bot, event, MessageSegment.text(message))
    finally:
        for path in paths:
            Path(path).unlink(missing_ok=True)


async def handle_public_share(bot, event, parser):
    import aiohttp
    from . import send_both, send_forward_both, make_node_segment, get_id_both, resolve_shutdown_list_in_memory
    from .core.common import download_img, download_video, download_audio, SkipParse
    links = extract_message_links(parser, event.message)
    if not links:
        return
    settings = get_store().current()
    paths = []
    information_sent = False
    try:
        async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=45)) as session:
            metadata = await parser.parse(session, links[0])
            if not metadata:
                raise RuntimeError('No public media')

            def first(value):
                while isinstance(value, list):
                    value = value[0] if value else ''
                return value or ''

            comments = [dict(c, content=c.get('message', c.get('content', '')), like=c.get('likes', c.get('like', 0)))
                        for c in metadata.get('hot_comments', [])]
            cover = first(metadata.get('video_cover_urls')) or metadata.get('cover') or first(metadata.get('image_urls'))
            data = dict(metadata, platform=parser.name, cover=cover)
            if not await send_information(bot, event, data, comments):
                return
            information_sent = True
            failures = {'image': 0, 'video': 0, 'audio': 0}

            # Concurrent image album downloads preserving original order.
            image_groups = metadata.get('image_urls') or []
            if image_groups:
                img_sem = asyncio.Semaphore(4)

                async def _download_one_image(group):
                    if get_id_both(event) in resolve_shutdown_list_in_memory:
                        return None
                    candidates = group if isinstance(group, list) else [group]
                    async with img_sem:
                        for url in dict.fromkeys(u for u in candidates if isinstance(u, str) and u):
                            try:
                                path = await download_img(url, session=session, headers=metadata.get('image_headers'))
                                if path:
                                    paths.append(path)
                                if not path or not Path(path).is_file() or not Path(path).stat().st_size:
                                    raise RuntimeError('Empty image')
                                return path
                            except Exception as exc:
                                logger.warning(f'[小睦解析] image 下载地址不可用，尝试备用地址：{type(exc).__name__}')
                    return None

                downloaded_images = await asyncio.gather(*(_download_one_image(g) for g in image_groups))
                image_nodes = []
                for path in downloaded_images:
                    if path:
                        image_nodes.append(make_node_segment(bot.self_id, MessageSegment.image(f'file://{path}')))
                    else:
                        failures['image'] += 1
                if image_nodes:
                    if get_id_both(event) in resolve_shutdown_list_in_memory:
                        return
                    try:
                        await send_forward_both(bot, event, image_nodes)
                    except Exception as exc:
                        failures['image'] += len(image_nodes)
                        logger.warning(f'[小睦解析] 图片合并转发失败：{type(exc).__name__}')

            # Video, optional Live Photo, and Audio downloads.
            video_groups = list(metadata.get('video_urls') or [])
            if settings.get('send_live_photo', True) and metadata.get('live_photo_urls'):
                video_groups.extend(metadata.get('live_photo_urls') or [])

            for kind, groups in (('video', video_groups), ('audio', metadata.get('audio_urls') or [])):
                if kind == 'video' and groups:
                    check_metadata(metadata.get('duration'))
                for group in groups:
                    if get_id_both(event) in resolve_shutdown_list_in_memory:
                        return
                    candidates = group if isinstance(group, list) else [group]
                    path = None
                    rejected = False
                    for url in dict.fromkeys(u for u in candidates if isinstance(u, str) and u):
                        try:
                            if kind == 'video':
                                async with get_download_semaphore(settings.get('concurrency', 3)):
                                    path = await download_video(url, ext_headers=metadata.get('video_headers'))
                            else:
                                path = await download_audio(url, headers=metadata.get('audio_headers'))
                            if path:
                                paths.append(path)
                            if not path or not Path(path).is_file() or not Path(path).stat().st_size:
                                raise RuntimeError('Empty media')
                            break
                        except VideoLimitExceeded as exc:
                            await send_limit_notice(bot, event, exc)
                            path = None
                            rejected = True
                            break
                        except Exception as exc:
                            path = None
                            logger.warning(f'[小睦解析] {kind} 下载地址不可用，尝试备用地址：{type(exc).__name__}')
                    if not path:
                        if not rejected:
                            failures[kind] += 1
                        continue
                    try:
                        if kind == 'video':
                            await send_local_video(bot, event, path)
                        else:
                            await send_both(bot, event, MessageSegment.record(f'file://{path}'))
                    except VideoLimitExceeded as exc:
                        await send_limit_notice(bot, event, exc)
                    except Exception as exc:
                        failures[kind] += 1
                        logger.warning(f'[小睦解析] {kind} 发送失败：{type(exc).__name__}')

            missing = [f'{count} {label}' for kind, label in [('image', '张图片'), ('video', '段视频'), ('audio', '段音频')]
                       if (count := failures[kind])]
            if missing:
                await send_both(bot, event, MessageSegment.text('作品信息已解析，但有 ' + '、'.join(missing) + '未能下载或发送，其余可用内容已发送。'))
    except SkipParse:
        return
    except VideoLimitExceeded as exc:
        await send_limit_notice(bot, event, exc)
    except PermissionError:
        await send_both(bot, event, MessageSegment.text('该平台要求登录或验证码，当前凭据无法读取这条分享。'))
    except Exception as exc:
        logger.warning(f'[小睦解析] 分享处理失败：{type(exc).__name__}')
        message = '作品信息已解析，但后续媒体处理未完成。' if information_sent else '分享解析失败，请检查链接和平台登录凭据。'
        await send_both(bot, event, MessageSegment.text(message))
    finally:
        for path in paths:
            Path(path).unlink(missing_ok=True)
