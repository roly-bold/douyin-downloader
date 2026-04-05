"""
抖音视频解析模块
支持短链、长链、分享文本的解析，提取无水印视频下载地址
"""

import json
import re
import urllib.parse
from dataclasses import dataclass

import httpx

# 抖音 URL 匹配模式
DOUYIN_SHORT_URL = re.compile(r'https?://v\.douyin\.com/[\w]+/?')
DOUYIN_LONG_URL = re.compile(r'https?://www\.douyin\.com/video/(\d+)')
DOUYIN_NOTE_URL = re.compile(r'https?://www\.douyin\.com/note/(\d+)')
URL_EXTRACTOR = re.compile(r'https?://[^\s<>"\']+')

# 匹配 iesdouyin 分享链接中的 video_id
IESDOUYIN_URL = re.compile(r'https?://www\.iesdouyin\.com/share/video/(\d+)')

# 请求头（桌面端，用于短链解析）
HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/131.0.0.0 Safari/537.36"
    ),
    "Referer": "https://www.douyin.com/",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

# 移动端请求头（用于 iesdouyin 分享页，该页面有 SSR 数据）
MOBILE_HEADERS = {
    "User-Agent": (
        "Mozilla/5.0 (iPhone; CPU iPhone OS 16_6 like Mac OS X) "
        "AppleWebKit/605.1.15 (KHTML, like Gecko) "
        "Version/16.6 Mobile/15E148 Safari/604.1"
    ),
    "Referer": "https://www.douyin.com/",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9,en;q=0.8",
}

# 允许的域名白名单（防止 SSRF）
ALLOWED_DOMAINS = {"v.douyin.com", "www.douyin.com", "www.iesdouyin.com"}


class ParseError(Exception):
    """解析错误基类"""
    pass


class InvalidURLError(ParseError):
    """无效的 URL"""
    pass


class VideoNotFoundError(ParseError):
    """视频不存在或已删除"""
    pass


class ExtractionError(ParseError):
    """提取视频信息失败"""
    pass


@dataclass
class VideoInfo:
    """视频信息"""
    title: str
    author: str
    author_avatar: str
    cover: str
    duration: int
    video_url: str
    video_id: str


def extract_url_from_text(text: str) -> str:
    """从分享文本中提取抖音链接"""
    text = text.strip()

    # 先尝试直接匹配抖音短链
    match = DOUYIN_SHORT_URL.search(text)
    if match:
        return match.group(0)

    # 尝试匹配抖音长链
    match = DOUYIN_LONG_URL.search(text)
    if match:
        return match.group(0)

    match = DOUYIN_NOTE_URL.search(text)
    if match:
        return match.group(0)

    # 从文本中提取任意 URL，过滤出抖音域名
    urls = URL_EXTRACTOR.findall(text)
    for url in urls:
        parsed = urllib.parse.urlparse(url)
        if parsed.hostname in ALLOWED_DOMAINS:
            return url

    raise InvalidURLError("请输入有效的抖音链接")


def validate_url(url: str) -> None:
    """验证 URL 安全性（SSRF 防护）"""
    parsed = urllib.parse.urlparse(url)
    if parsed.hostname not in ALLOWED_DOMAINS:
        raise InvalidURLError("请输入有效的抖音链接")


async def resolve_short_url(client: httpx.AsyncClient, short_url: str) -> str:
    """解析短链，获取 video_id"""
    validate_url(short_url)

    try:
        # 不跟踪重定向，只获取 Location
        resp = await client.get(short_url, follow_redirects=False, headers=HEADERS)
    except httpx.TimeoutException:
        raise ExtractionError("请求超时，请检查网络后重试")

    location = resp.headers.get("location", "")

    # 从 Location 中提取 video_id（支持 douyin.com 和 iesdouyin.com）
    for pattern in (DOUYIN_LONG_URL, DOUYIN_NOTE_URL, IESDOUYIN_URL):
        match = pattern.search(location)
        if match:
            return match.group(1)

    # 有时需要多次跟踪重定向
    try:
        resp = await client.get(short_url, follow_redirects=True, headers=HEADERS)
    except httpx.TimeoutException:
        raise ExtractionError("请求超时，请检查网络后重试")

    final_url = str(resp.url)
    for pattern in (DOUYIN_LONG_URL, DOUYIN_NOTE_URL, IESDOUYIN_URL):
        match = pattern.search(final_url)
        if match:
            return match.group(1)

    raise VideoNotFoundError("无法从链接中提取视频ID，链接可能已过期")


def extract_video_id(url: str) -> str | None:
    """从长链中直接提取 video_id"""
    match = DOUYIN_LONG_URL.search(url)
    if match:
        return match.group(1)

    match = DOUYIN_NOTE_URL.search(url)
    if match:
        return match.group(1)

    return None


def _get_no_watermark_url(video_data: dict) -> str:
    """从视频数据中提取无水印视频地址"""
    # 尝试 bit_rate 列表（按清晰度排序）
    bit_rate = video_data.get("bit_rate") or video_data.get("bitRateList")
    if bit_rate and isinstance(bit_rate, list) and len(bit_rate) > 0:
        sorted_rates = sorted(
            bit_rate,
            key=lambda x: x.get("bit_rate", x.get("bitRate", 0)),
            reverse=True,
        )
        play_addr = sorted_rates[0].get("play_addr", sorted_rates[0].get("playAddr"))
        if play_addr:
            url_list = play_addr.get("url_list", play_addr.get("urlList", []))
            if url_list:
                url = url_list[-1]
                return url.replace("playwm", "play")

    # 回退到 play_addr
    play_addr = video_data.get("play_addr", video_data.get("playAddr"))
    if play_addr:
        url_list = play_addr.get("url_list", play_addr.get("urlList", []))
        if url_list:
            url = url_list[-1]
            return url.replace("playwm", "play")

    raise ExtractionError("无法提取视频下载地址")


def _parse_render_data(html: str) -> dict:
    """从页面 HTML 中解析 RENDER_DATA"""
    # 方式1: RENDER_DATA script 标签
    match = re.search(
        r'<script\s+id="RENDER_DATA"\s*[^>]*>(.*?)</script>',
        html,
        re.DOTALL,
    )
    if match:
        try:
            decoded = urllib.parse.unquote(match.group(1))
            return json.loads(decoded)
        except (json.JSONDecodeError, UnicodeDecodeError):
            pass

    # 方式2: _ROUTER_DATA
    match = re.search(
        r'window\._ROUTER_DATA\s*=\s*(\{.*?\})\s*;?\s*</script>',
        html,
        re.DOTALL,
    )
    if match:
        try:
            return json.loads(match.group(1))
        except json.JSONDecodeError:
            pass

    # 方式3: SSR_DATA
    match = re.search(
        r'<script>self\.__next_f\.push\(\[1,".*?\\\"aweme\\\"',
        html,
        re.DOTALL,
    )

    return {}


def _find_aweme_detail(data: dict) -> dict:
    """从嵌套数据结构中查找 aweme detail"""
    # iesdouyin _ROUTER_DATA 结构:
    # loaderData -> "video_(id)/page" -> videoInfoRes -> item_list[0]
    loader_data = data.get("loaderData", {})
    for key, value in loader_data.items():
        if not isinstance(value, dict):
            continue
        video_info_res = value.get("videoInfoRes", {})
        item_list = video_info_res.get("item_list")
        if item_list and isinstance(item_list, list) and len(item_list) > 0:
            return item_list[0]

    # RENDER_DATA 结构: 直接包含 aweme 字段
    if "aweme" in data:
        detail = data["aweme"]
        if isinstance(detail, dict):
            if "detail" in detail:
                return detail["detail"]
            return detail

    # 遍历顶层 key 查找
    for key, value in data.items():
        if not isinstance(value, dict):
            continue

        # 查找 awemeDetail
        if "awemeDetail" in value:
            return value["awemeDetail"]

        # 查找嵌套的 aweme
        if "aweme" in value:
            aweme = value["aweme"]
            if isinstance(aweme, dict):
                if "detail" in aweme:
                    return aweme["detail"]
                return aweme

        # 深层搜索
        for sub_key, sub_value in value.items():
            if not isinstance(sub_value, dict):
                continue
            if "awemeDetail" in sub_value:
                return sub_value["awemeDetail"]

    return {}


async def fetch_video_info(client: httpx.AsyncClient, video_id: str) -> VideoInfo:
    """获取视频详细信息（通过 iesdouyin 分享页，含 SSR 数据）"""
    url = f"https://www.iesdouyin.com/share/video/{video_id}/"

    try:
        resp = await client.get(url, headers=MOBILE_HEADERS, follow_redirects=True)
    except httpx.TimeoutException:
        raise ExtractionError("请求超时，请检查网络后重试")

    if resp.status_code != 200:
        raise VideoNotFoundError("视频不存在或已被删除")

    html = resp.text

    # 解析页面数据
    render_data = _parse_render_data(html)
    if not render_data:
        raise ExtractionError("无法解析视频页面数据，抖音可能已更新页面结构")

    aweme = _find_aweme_detail(render_data)
    if not aweme:
        raise ExtractionError("无法提取视频信息，视频可能为私密或已删除")

    # 提取字段（兼容 camelCase 和 snake_case）
    desc = aweme.get("desc", "未知标题")

    author = aweme.get("author", aweme.get("authorInfo", {}))
    author_name = author.get("nickname", author.get("nickName", "未知作者"))
    author_avatar = ""
    avatar_data = author.get("avatar_thumb", author.get("avatarThumb"))
    if avatar_data and isinstance(avatar_data, dict):
        avatar_urls = avatar_data.get("url_list", avatar_data.get("urlList", []))
        if avatar_urls:
            author_avatar = avatar_urls[0]

    video = aweme.get("video", {})

    # 封面
    cover_url = ""
    cover_data = video.get("cover", video.get("originCover", video.get("dynamicCover")))
    if cover_data and isinstance(cover_data, dict):
        cover_urls = cover_data.get("url_list", cover_data.get("urlList", []))
        if cover_urls:
            cover_url = cover_urls[0]

    # 时长（毫秒转秒）
    duration = video.get("duration", 0)
    if duration > 1000:
        duration = duration // 1000

    # 无水印视频地址
    video_url = _get_no_watermark_url(video)

    return VideoInfo(
        title=desc,
        author=author_name,
        author_avatar=author_avatar,
        cover=cover_url,
        duration=duration,
        video_url=video_url,
        video_id=video_id,
    )


async def parse_douyin(client: httpx.AsyncClient, input_text: str) -> VideoInfo:
    """
    解析抖音链接的主入口
    支持：短链、长链、分享文本
    """
    # 1. 从输入中提取 URL
    url = extract_url_from_text(input_text)
    validate_url(url)

    # 2. 获取 video_id
    video_id = extract_video_id(url)
    if not video_id:
        # 短链需要跟踪重定向
        if DOUYIN_SHORT_URL.match(url):
            video_id = await resolve_short_url(client, url)
        else:
            raise InvalidURLError("无法识别该链接，请确认是抖音视频链接")

    # 3. 获取视频信息
    return await fetch_video_info(client, video_id)
