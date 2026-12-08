"""还原 OneBot 消息转义后提取分享链接。"""
import re
from nonebot.adapters.onebot.v11.utils import unescape


def message_text(message):
    return unescape(str(message))


def extract_message_links(parser, message):
    # 文本与分享卡片序列化时都会转义链接中的 &。
    return parser.extract_links(message_text(message))


def extract_bilibili_link(message):
    """提取 B站完整链接（含移动端/番剧）、短链或 BV/av 号，保留查询参数。"""
    text = message_text(message).strip().replace('\\/', '/')
    if re.fullmatch(r'BV[0-9A-Za-z]{10}', text):
        return 'https://www.bilibili.com/video/' + text
    match = re.search(
        r'https?://(?:(?:www|m|space|live|t)\.bilibili\.com|b23\.tv|bili2233\.cn)/[^\s<>"\'\\\[\]()]+',
        text,
        re.I,
    )
    if match:
        return match.group().rstrip('，。！？,.;!')
    bv_match = re.search(r'(?<![0-9A-Za-z])(BV[0-9A-Za-z]{10})(?![0-9A-Za-z])', text)
    if bv_match:
        return 'https://www.bilibili.com/video/' + bv_match.group(1)
    return None


def extract_github_link(message):
    """提取 GitHub 仓库、Issue、PR 或 Release 链接。"""
    text = message_text(message).strip().replace('\\/', '/')
    match = re.search(
        r'https?://(?:www\.)?github\.com/[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+(?:/(?:issues|pull)/\d+|/releases/tag/[^\s<>"\'\\\[\]()]+)?',
        text,
        re.I,
    )
    return match.group().rstrip('，。！？,.;!/') if match else None
