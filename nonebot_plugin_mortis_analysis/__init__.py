import asyncio
from functools import wraps
import os.path
from pathlib import Path
import re
from typing import Iterable, List, Union
from urllib.parse import parse_qs, urlparse
from uuid import uuid4

from bilibili_api import video, Credential, live, article
from bilibili_api.favorite_list import get_video_favorite_list_content
from nonebot import get_driver, get_plugin_config, logger, on_command, on_regex, require
from nonebot.adapters.onebot.v11 import Bot, Event, GROUP_ADMIN, GROUP_OWNER, Message, MessageSegment
from nonebot.adapters.onebot.v11.event import GroupMessageEvent, PrivateMessageEvent
from nonebot.exception import MatcherException
from nonebot.matcher import current_bot
from nonebot.params import CommandArg
from nonebot.permission import SUPERUSER
from nonebot.plugin import PluginMetadata
from nonebot.rule import to_me

require('nonebot_plugin_htmlrender')
require('nonebot_plugin_localstore')

from .config import Config
from .constants import BILIBILI_HEADER, COMMON_HEADER, NETEASE_TEMP_API, NETEASE_TEMP_API_FALLBACK, VIDEO_MAX_MB
from .core.bili23 import download_b_file, extra_bili_info, merge_file_to_mp4
from .core.common import (
    CACHE_DIR,
    download_audio,
    download_img,
    download_video,
    load_comment_mode_map,
    load_or_initialize_comment_list,
    load_or_initialize_list,
    load_platform_shutdown_map,
    load_sub_user,
    save_comment_list,
    save_comment_mode_map,
    save_platform_shutdown_map,
    save_sub_user,
    split_and_strip,
)
from .core.douyin.parser import DouyinParser
from .core.kuaishou import KuaishouParser
from .core.netease import handle_netease
from .core.network import close_clients, request as async_http_request
from .core.xiaohongshu import XiaohongshuParser
from .registry import PLATFORM_DISPLAY, extract_resource_key, resolve_platform_alias
from .runtime import dedupe_context
from .settings import get_store, initialize
from .video_limits import VideoLimitExceeded, send_limit_notice

__plugin_meta__ = PluginMetadata(
    name="小睦解析",
    description="解析视频、图文与 GitHub 分享，生成平台主题信息长图、AI 总结和热门评论，并顺序发送媒体。",
    usage=(
        "发送 B站/抖音/小红书/快手/GitHub/网易云链接即可自动解析；"
        "群管理可 @机器人 开启解析/关闭解析 [平台]、开启评论/关闭评论、切换评论模式、查看解析状态；"
        "发送「提取音频 <B站链接>」可单独提取音频。"
    ),
    type="application",
    homepage="https://github.com/Ryshcyn/nonebot-plugin-mortis-analysis",
    config=Config,
    supported_adapters={"~onebot.v11"},
)

global_config = get_plugin_config(Config)
initialize({
    'enabled': global_config.mortis_analysis_enabled,
    'nickname': global_config.mortis_analysis_nickname or global_config.r_global_nickname or '小睦解析',
    'hot_comment_count': global_config.mortis_analysis_hot_comment_count,
    'video_max_duration': global_config.mortis_analysis_video_max_duration,
    'video_max_size_mb': global_config.mortis_analysis_video_max_size_mb,
    'dedupe_seconds': global_config.mortis_analysis_dedupe_seconds,
    'concurrency': global_config.mortis_analysis_concurrency,
    'notice_mode': global_config.mortis_analysis_notice_mode,
    'notice_emoji_id': global_config.mortis_analysis_notice_emoji_id,
    'bili_ai_summary': global_config.mortis_analysis_bili_ai_summary,
    'send_live_photo': global_config.mortis_analysis_send_live_photo,
    'blocked_platforms': [x.strip() for x in (global_config.global_resolve_controller or '').split(',') if x.strip()],
    'bili_sessdata': (
        global_config.bili_sessdata
        if global_config.mortis_analysis_bili_sessdata is None
        else global_config.mortis_analysis_bili_sessdata
    ) or '',
    'xhs_ck': (
        global_config.xhs_ck
        if global_config.mortis_analysis_xhs_ck is None
        else global_config.mortis_analysis_xhs_ck
    ) or '',
    'github_token': global_config.mortis_analysis_github_token or '',
})

get_driver().on_shutdown(close_clients)


def refresh_runtime():
    global GLOBAL_NICKNAME, BILI_SESSDATA, credential
    values = get_store().current()
    GLOBAL_NICKNAME = values['nickname']
    BILI_SESSDATA = values['bili_sessdata']
    credential = Credential(sessdata=BILI_SESSDATA or None)
    return values


GLOBAL_NICKNAME: str = str(getattr(global_config, "r_global_nickname", ""))
GLOBAL_RESOLVE_CONTROLLER: list = split_and_strip(str(getattr(global_config, "global_resolve_controller", "[]")), ",")
BILI_SESSDATA: str = str(getattr(global_config, "bili_sessdata", ""))
credential = Credential(sessdata=BILI_SESSDATA or None)

# 平台链接匹配器
bili23 = on_regex(
    r"(bilibili\.com|b23\.tv|bili2233\.cn|(?<![0-9A-Za-z])BV[0-9a-zA-Z]{10}(?![0-9A-Za-z]))",
    priority=1,
)
douyin = on_regex(
    r"(v\.douyin\.com|iesdouyin\.com|douyin\.com/(video|note|slides))",
    priority=1,
    block=True,
)
xhs = on_regex(
    r"(xhslink\.(?:com|cn)|xiaohongshu\.com)",
    priority=1,
)
ks = on_regex(
    r"(v\.kuaishou\.com|kuaishou\.com/(short-video|f)/)",
    priority=1,
)
gh = on_regex(
    r"https?://(?:www\.)?github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+",
    priority=1,
)
ncm = on_regex(
    r"(music\.163\.com|163cn\.tv)",
)

# 管理与实用指令
enable_resolve = on_command('开启解析', rule=to_me(), permission=GROUP_ADMIN | GROUP_OWNER | SUPERUSER)
disable_resolve = on_command('关闭解析', rule=to_me(), permission=GROUP_ADMIN | GROUP_OWNER | SUPERUSER)
check_resolve = on_command('查看关闭解析', permission=SUPERUSER)
status_resolve = on_command('查看解析状态', rule=to_me(), permission=GROUP_ADMIN | GROUP_OWNER | SUPERUSER)
enable_comment = on_command('开启评论', rule=to_me(), permission=GROUP_ADMIN | GROUP_OWNER | SUPERUSER)
disable_comment = on_command('关闭评论', rule=to_me(), permission=GROUP_ADMIN | GROUP_OWNER | SUPERUSER)
switch_comment_mode = on_command('切换评论模式', rule=to_me(), permission=GROUP_ADMIN | GROUP_OWNER | SUPERUSER)
reload_comment_template = on_command('重载评论模板', permission=SUPERUSER)
extract_audio_cmd = on_command('提取音频', aliases={'bm'}, priority=5, block=True)

resolve_shutdown_list_in_memory: list = load_or_initialize_list()
comment_shutdown_list_in_memory: list = load_or_initialize_comment_list()
comment_mode_map_in_memory: dict = load_comment_mode_map()
platform_shutdown_map_in_memory: dict = load_platform_shutdown_map()


def resolve_handler(func):
    """解析开关装饰器（全局 + 群/私聊级）。"""

    @wraps(func)
    async def wrapper(*args, **kwargs):
        event = kwargs.get('event') or args[1]
        send_id = get_id_both(event)
        settings = refresh_runtime()
        if settings['enabled'] and send_id not in resolve_shutdown_list_in_memory:
            return await func(*args, **kwargs)
        logger.info(f"发送者/群 {send_id} 已关闭解析，不再执行")
        return None

    return wrapper


@enable_resolve.handle()
async def enable(bot: Bot, event: Event, args: Message = CommandArg()):
    send_id = get_id_both(event)
    target = args.extract_plain_text().strip()
    if target:
        platform = resolve_platform_alias(target)
        if not platform:
            supported = '、'.join(PLATFORM_DISPLAY.values())
            await enable_resolve.finish(f'未识别的平台：{target}\n支持：{supported}')
        disabled = list(platform_shutdown_map_in_memory.get(str(send_id), []))
        if platform in disabled:
            disabled.remove(platform)
            if disabled:
                platform_shutdown_map_in_memory[str(send_id)] = disabled
            else:
                platform_shutdown_map_in_memory.pop(str(send_id), None)
            await asyncio.to_thread(save_platform_shutdown_map, platform_shutdown_map_in_memory)
            await enable_resolve.finish(f'已在本会话开启 {PLATFORM_DISPLAY[platform]} 解析')
        await enable_resolve.finish(f'{PLATFORM_DISPLAY[platform]} 解析已是开启状态')

    if send_id in resolve_shutdown_list_in_memory:
        resolve_shutdown_list_in_memory.remove(send_id)
        await asyncio.to_thread(save_sub_user, resolve_shutdown_list_in_memory)
        await enable_resolve.finish('解析已开启')
    await enable_resolve.finish('解析已开启，无需重复开启')


@disable_resolve.handle()
async def disable(bot: Bot, event: Event, args: Message = CommandArg()):
    send_id = get_id_both(event)
    target = args.extract_plain_text().strip()
    if target:
        platform = resolve_platform_alias(target)
        if not platform:
            supported = '、'.join(PLATFORM_DISPLAY.values())
            await disable_resolve.finish(f'未识别的平台：{target}\n支持：{supported}')
        disabled = list(platform_shutdown_map_in_memory.get(str(send_id), []))
        if platform not in disabled:
            disabled.append(platform)
            platform_shutdown_map_in_memory[str(send_id)] = disabled
            await asyncio.to_thread(save_platform_shutdown_map, platform_shutdown_map_in_memory)
            await disable_resolve.finish(f'已在本会话关闭 {PLATFORM_DISPLAY[platform]} 解析')
        await disable_resolve.finish(f'{PLATFORM_DISPLAY[platform]} 解析已是关闭状态')

    if send_id not in resolve_shutdown_list_in_memory:
        resolve_shutdown_list_in_memory.append(send_id)
        await asyncio.to_thread(save_sub_user, resolve_shutdown_list_in_memory)
        await disable_resolve.finish('解析已关闭')
    await disable_resolve.finish('解析已关闭，无需重复关闭')


@status_resolve.handle()
async def show_status(bot: Bot, event: Event):
    send_id = get_id_both(event)
    settings = refresh_runtime()
    session_enabled = settings['enabled'] and send_id not in resolve_shutdown_list_in_memory
    comment_enabled = send_id not in comment_shutdown_list_in_memory
    comment_mode = comment_mode_map_in_memory.get(str(send_id), 'image')
    disabled_platforms = set(settings.get('blocked_platforms', [])) | set(
        platform_shutdown_map_in_memory.get(str(send_id), [])
    )
    platform_lines = [
        f"· {label}：{'关闭' if key in disabled_platforms else '开启'}"
        for key, label in PLATFORM_DISPLAY.items()
    ]
    lines = [
        f"{GLOBAL_NICKNAME}当前状态：",
        f"总开关：{'开启' if session_enabled else '关闭'}",
        f"热评：{'开启' if comment_enabled else '关闭'}（{'文字转发' if comment_mode == 'text' else '信息长图'}）",
        *platform_lines,
    ]
    await status_resolve.finish('\n'.join(lines))


@check_resolve.handle()
async def check_disable(bot: Bot, event: Event):
    memory_disable_list = [str(item) + "--" + (await bot.get_group_info(group_id=item))['group_name'] for item in
                           resolve_shutdown_list_in_memory]
    memory_disable_list = "1. 在【内存】中的名单有：\n" + '\n'.join(memory_disable_list)
    persistence_disable_list = [str(item) + "--" + (await bot.get_group_info(group_id=item))['group_name'] for item in
                                list(await asyncio.to_thread(load_sub_user))]
    persistence_disable_list = "2. 在【持久层】中的名单有：\n" + '\n'.join(persistence_disable_list)

    await check_resolve.send(Message("已经发送到私信了~"))
    await bot.send_private_msg(user_id=event.user_id, message=Message(
        "[nonebot_plugin_mortis_analysis 关闭名单如下：]" + "\n\n" + memory_disable_list + '\n\n' + persistence_disable_list + "\n\n" + "🌟 温馨提示：如果想关闭解析需要艾特我然后输入: 关闭解析"))


@enable_comment.handle()
async def enable_cmt(bot: Bot, event: Event):
    send_id = get_id_both(event)
    if send_id in comment_shutdown_list_in_memory:
        comment_shutdown_list_in_memory.remove(send_id)
        await asyncio.to_thread(save_comment_list, comment_shutdown_list_in_memory)
        await enable_comment.finish('评论已开启')
    await enable_comment.finish('评论已开启，无需重复开启')


@disable_comment.handle()
async def disable_cmt(bot: Bot, event: Event):
    send_id = get_id_both(event)
    if send_id not in comment_shutdown_list_in_memory:
        comment_shutdown_list_in_memory.append(send_id)
        await asyncio.to_thread(save_comment_list, comment_shutdown_list_in_memory)
        await disable_comment.finish('评论已关闭')
    await disable_comment.finish('评论已关闭，无需重复关闭')


@switch_comment_mode.handle()
async def switch_cmt_mode(bot: Bot, event: Event):
    send_id = str(get_id_both(event))
    current_mode = comment_mode_map_in_memory.get(send_id, 'image')
    new_mode = 'text' if current_mode == 'image' else 'image'

    comment_mode_map_in_memory[send_id] = new_mode
    await asyncio.to_thread(save_comment_mode_map, comment_mode_map_in_memory)

    mode_name = "【文字合并转发】" if new_mode == 'text' else "【HTML图片渲染】"
    await switch_comment_mode.finish(f'已切换至 {mode_name} 评论模式')


@reload_comment_template.handle()
async def reload_tpl(bot: Bot, event: Event):
    try:
        from .core.comment import load_bili_template, load_template
        await asyncio.to_thread(load_template, force_reload=True)
        await asyncio.to_thread(load_bili_template, force_reload=True)
    except Exception as e:
        await reload_comment_template.finish(f'模板重载失败: {e}')
    await reload_comment_template.finish('评论 HTML 模板重载成功！')


async def _send_parse_notice(bot: Bot, event: Event, settings: dict) -> None:
    mode = getattr(global_config, 'mortis_analysis_notice_mode', settings.get('notice_mode', 'text'))
    if mode == 'off':
        return
    if mode == 'emoji':
        emoji_id = str(getattr(global_config, 'mortis_analysis_notice_emoji_id', settings.get('notice_emoji_id', '124')))
        try:
            await bot.call_api('set_msg_emoji_like', message_id=event.message_id, emoji_id=emoji_id)
            return
        except Exception as exc:
            logger.debug(f'[小睦解析] 表情回应不可用，回退文字提示：{type(exc).__name__}')
    notice = global_config.mortis_analysis_parse_notice.strip()
    if notice:
        message = MessageSegment.reply(event.message_id) + MessageSegment.text(notice)
        await send_both(bot, event, message)


def resolve_controller(func):
    """全局/群级平台开关、去重保护、解析提示与统一异常捕获。"""

    logger.debug(
        f"[nonebot_plugin_mortis_analysis][解析全局控制] 加载 {func.__name__} "
        f"{'禁止' if func.__name__ in GLOBAL_RESOLVE_CONTROLLER else '允许'}"
    )

    @wraps(func)
    async def wrapper(*args, **kwargs):
        settings = get_store().current()
        platform = func.__name__
        if platform in settings['blocked_platforms']:
            logger.warning(f"[nonebot_plugin_mortis_analysis][解析全局控制] {platform} 被禁止执行")
            return None

        from inspect import signature
        arguments = signature(func).bind_partial(*args, **kwargs).arguments
        event = arguments.get('event')
        bot = arguments.get('bot') or current_bot.get()
        send_id = get_id_both(event) if event is not None else None

        if send_id is not None and platform in platform_shutdown_map_in_memory.get(str(send_id), []):
            logger.info(f"[小睦解析] 会话 {send_id} 已关闭 {platform} 解析")
            return None

        resource_key = extract_resource_key(platform, event.message) if event is not None else ''
        ttl = float(settings.get('dedupe_seconds', 60))

        async with dedupe_context(send_id, resource_key, ttl) as acquired:
            if not acquired:
                logger.info(f"[小睦解析] 命中去重窗口，跳过重复解析：{resource_key}")
                return None

            logger.info(f"[nonebot_plugin_mortis_analysis][解析全局控制] {platform}...")
            if event is not None:
                try:
                    await _send_parse_notice(bot, event, settings)
                except Exception as exc:
                    logger.warning(f'[小睦解析] 解析提示发送失败：{type(exc).__name__}')
            try:
                return await func(*args, **kwargs)
            except VideoLimitExceeded as exc:
                await send_limit_notice(bot, event, exc)
            except MatcherException:
                raise
            except Exception as exc:
                logger.warning(f'[小睦解析] 解析未完成：{type(exc).__name__}')
                await send_both(bot, event, MessageSegment.text('解析暂时未能完成，请检查链接、平台凭据或稍后重试。'))

    return wrapper


@bili23.handle()
@resolve_handler
@resolve_controller
async def bilibili(bot: Bot, event: Event) -> None:
    """哔哩哔哩解析（视频/分P、番剧、动态、直播、专栏、收藏夹）。"""
    from .share_links import extract_bilibili_link
    url = extract_bilibili_link(event.message)
    if not url:
        await send_both(bot, event, MessageSegment.text('未找到有效的 B站链接，请重新分享。'))
        return
    if urlparse(url).hostname in {'b23.tv', 'bili2233.cn'}:
        try:
            from .core.bili_link import resolve_short_url
            url = await resolve_short_url(url, headers=BILIBILI_HEADER)
        except Exception as exc:
            response = getattr(exc, 'response', None)
            status = getattr(response, 'status_code', None)
            logger.warning(f'[小睦解析] B站短链读取失败：{type(exc).__name__}，HTTP={status}')
            await send_both(bot, event, MessageSegment.text('B站短链暂时无法读取，请使用完整链接或稍后重试。'))
            return
    parsed = urlparse(url)
    if parsed.hostname == 't.bilibili.com' or parsed.path.startswith('/opus/'):
        from .delivery import handle_bilibili_opus
        await handle_bilibili_opus(bot, event, url)
        return
    if parsed.hostname == 'live.bilibili.com':
        match = re.fullmatch(r'/(\d+)/?', parsed.path)
        if not match:
            await send_both(bot, event, MessageSegment.text('未找到有效的 B站直播间编号。'))
            return
        from .delivery import handle_bilibili_live
        await handle_bilibili_live(bot, event, int(match.group(1)))
        return
    bangumi_match = re.search(r'/bangumi/play/(ep|ss)(\d+)', parsed.path, re.I)
    if bangumi_match:
        kind, raw_id = bangumi_match.group(1).lower(), int(bangumi_match.group(2))
        from .delivery import handle_bilibili_bangumi
        await handle_bilibili_bangumi(
            bot, event,
            ep_id=raw_id if kind == 'ep' else None,
            season_id=raw_id if kind == 'ss' else None,
        )
        return
    if parsed.path.startswith('/read/'):
        match = re.fullmatch(r'/read/cv(\d+)/?', parsed.path)
        if not match:
            await send_both(bot, event, MessageSegment.text('未找到有效的 B站专栏编号。'))
            return
        ar = article.Article(int(match.group(1)), credential=credential)
        if await ar.is_note():
            ar = ar.turn_to_note()
        await ar.fetch_content()
        markdown_path = str(CACHE_DIR / (uuid4().hex + '.md'))
        markdown = await asyncio.to_thread(ar.markdown)
        await asyncio.to_thread(Path(markdown_path).write_text, markdown, encoding='utf8')
        try:
            await send_both(bot, event, Message(f"{GLOBAL_NICKNAME}识别：哔哩哔哩专栏"))
            await upload_both(bot, event, markdown_path, f'专栏_{match.group(1)}.md')
        finally:
            await asyncio.to_thread(Path(markdown_path).unlink, missing_ok=True)
        return
    if parsed.path.rstrip('/').endswith('/favlist'):
        fav_id = parse_qs(parsed.query).get('fid', [''])[0]
        if not fav_id.isdigit():
            await send_both(bot, event, MessageSegment.text('收藏夹链接缺少有效的 fid，请重新分享。'))
            return
        fav_list = (await get_video_favorite_list_content(int(fav_id), credential=credential)).get('medias') or []
        fav_list = fav_list[:10]
        if not fav_list:
            await send_both(bot, event, MessageSegment.text('收藏夹暂无可读取的作品，请检查访问权限和登录凭据。'))
            return
        favs = []
        for fav in fav_list:
            title, cover, intro = fav.get('title', ''), fav.get('cover', ''), fav.get('intro', '')
            link = fav.get('link') or ('https://www.bilibili.com/video/' + fav['bvid'] if fav.get('bvid') else '')
            favs.append([
                MessageSegment.image(cover),
                MessageSegment.text(f'🧉 标题：{title}\n📝 简介：{intro}\n🔗 链接：{link}'),
            ])
        await send_both(bot, event, MessageSegment.text(f'{GLOBAL_NICKNAME}识别：哔哩哔哩收藏夹'))
        await send_forward_both(bot, event, make_node_segment(bot.self_id, favs))
        return
    from .delivery import handle_bilibili_video
    await handle_bilibili_video(bot, event, url)


@extract_audio_cmd.handle()
async def extract_audio(bot: Bot, event: Event, args: Message = CommandArg()) -> None:
    """按需提取 B站视频音频。"""
    from .share_links import extract_bilibili_link
    refresh_runtime()
    target_msg = args
    if not extract_bilibili_link(target_msg) and getattr(event, 'reply', None):
        target_msg = event.reply.message
    url = extract_bilibili_link(target_msg)
    if not url:
        await extract_audio_cmd.finish('请附带 B站视频链接或 BV 号，或回复包含 B站链接的消息。')
    if urlparse(url).hostname in {'b23.tv', 'bili2233.cn'}:
        from .core.bili_link import resolve_short_url
        url = await resolve_short_url(url, headers=BILIBILI_HEADER)
    from .delivery import handle_bilibili_audio
    await handle_bilibili_audio(bot, event, url)


async def parse_public_share(bot: Bot, event: Event, parser) -> None:
    from .delivery import handle_public_share
    await handle_public_share(bot, event, parser)


@douyin.handle()
@resolve_handler
@resolve_controller
async def dy(bot: Bot, event: Event) -> None:
    await parse_public_share(bot, event, DouyinParser(hot_comment_count=get_store().current()['hot_comment_count']))


@xhs.handle()
@resolve_handler
@resolve_controller
async def xiaohongshu(bot: Bot, event: Event):
    settings = get_store().current()
    await parse_public_share(
        bot, event,
        XiaohongshuParser(hot_comment_count=settings['hot_comment_count'], cookie=settings['xhs_ck']),
    )


@ks.handle()
@resolve_handler
@resolve_controller
async def kuaishou(bot: Bot, event: Event) -> None:
    await parse_public_share(bot, event, KuaishouParser(hot_comment_count=get_store().current()['hot_comment_count']))


@gh.handle()
@resolve_handler
@resolve_controller
async def github(bot: Bot, event: Event) -> None:
    from .delivery import handle_github
    from .share_links import extract_github_link
    url = extract_github_link(event.message)
    if not url:
        return
    await handle_github(bot, event, url)


@ncm.handle()
@resolve_handler
@resolve_controller
async def netease(bot: Bot, event: Event):
    await handle_netease(bot, event, matcher=ncm, nickname=GLOBAL_NICKNAME, upload_both=upload_both)


def make_node_segment(user_id, segments: Union[MessageSegment, List]) -> Union[
    MessageSegment, Iterable[MessageSegment]
]:
    if isinstance(segments, list):
        return [
            MessageSegment.node_custom(user_id=user_id, nickname=GLOBAL_NICKNAME, content=Message(segment))
            for segment in segments
        ]
    return MessageSegment.node_custom(user_id=user_id, nickname=GLOBAL_NICKNAME, content=Message(segments))


async def send_forward_both(bot: Bot, event: Event, segments: Union[MessageSegment, List]) -> None:
    if isinstance(event, GroupMessageEvent):
        await bot.send_group_forward_msg(group_id=event.group_id, messages=segments)
    else:
        await bot.send_private_forward_msg(user_id=event.user_id, messages=segments)


async def send_both(bot: Bot, event: Event, segments: MessageSegment, *, timeout=None) -> None:
    options = {'_timeout': timeout} if timeout is not None else {}
    if isinstance(event, GroupMessageEvent):
        await bot.send_group_msg(group_id=event.group_id, message=Message(segments), **options)
    elif isinstance(event, PrivateMessageEvent):
        await bot.send_private_msg(user_id=event.user_id, message=Message(segments), **options)


async def upload_both(bot: Bot, event: Event, file_path: str, name: str) -> None:
    name = re.sub(r'[/\\]', '、', name)
    name = re.sub(r'[:*?"<>|]', '_', name)
    if isinstance(event, GroupMessageEvent):
        await bot.upload_group_file(group_id=event.group_id, file=file_path, name=name)
    elif isinstance(event, PrivateMessageEvent):
        await bot.upload_private_file(user_id=event.user_id, file=file_path, name=name)


def get_id_both(event: Event):
    if isinstance(event, GroupMessageEvent):
        return event.group_id
    elif isinstance(event, PrivateMessageEvent):
        return event.user_id
