"""
抖音视频下载 Web 应用
FastAPI 后端 + 静态前端
"""

import logging
from collections import OrderedDict
from contextlib import asynccontextmanager
from urllib.parse import quote

import httpx
from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from douyin_parser import (
    ExtractionError,
    InvalidURLError,
    ParseError,
    VideoNotFoundError,
    parse_douyin,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(message)s",
)
logger = logging.getLogger(__name__)

# 全局 HTTP 客户端
http_client: httpx.AsyncClient | None = None

# 视频信息缓存（有界，最多保留 200 条）
CACHE_MAX_SIZE = 200
video_cache: OrderedDict[str, dict] = OrderedDict()


@asynccontextmanager
async def lifespan(app: FastAPI):
    global http_client
    http_client = httpx.AsyncClient(
        timeout=httpx.Timeout(15.0, connect=5.0),
        follow_redirects=True,
    )
    logger.info("抖音视频下载服务已启动")
    yield
    if http_client:
        await http_client.aclose()
    logger.info("服务已关闭")


app = FastAPI(title="抖音视频下载", lifespan=lifespan)


# --- 数据模型 ---

class ParseRequest(BaseModel):
    url: str


class VideoInfoResponse(BaseModel):
    title: str
    author: str
    author_avatar: str
    cover: str
    duration: int
    video_url: str
    video_id: str


# --- API 路由 ---

@app.post("/api/parse", response_model=VideoInfoResponse)
async def parse_video(req: ParseRequest):
    """解析抖音链接，返回视频信息"""
    input_text = req.url.strip()
    if not input_text:
        raise HTTPException(status_code=400, detail="请输入抖音链接")

    logger.info(f"解析请求: {input_text[:100]}")

    try:
        info = await parse_douyin(http_client, input_text)
    except InvalidURLError as e:
        raise HTTPException(status_code=400, detail=str(e))
    except VideoNotFoundError as e:
        raise HTTPException(status_code=404, detail=str(e))
    except ExtractionError as e:
        raise HTTPException(status_code=502, detail=str(e))
    except ParseError as e:
        raise HTTPException(status_code=500, detail=str(e))
    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="请求超时，请检查网络后重试")
    except httpx.HTTPError:
        logger.exception("HTTP error during parse")
        raise HTTPException(status_code=502, detail="网络请求失败，请稍后重试")

    # 缓存视频信息（淘汰最旧条目）
    video_cache[info.video_id] = {
        "video_url": info.video_url,
        "title": info.title,
    }
    while len(video_cache) > CACHE_MAX_SIZE:
        video_cache.popitem(last=False)

    logger.info(f"解析成功: {info.title} (by {info.author})")

    return VideoInfoResponse(
        title=info.title,
        author=info.author,
        author_avatar=info.author_avatar,
        cover=info.cover,
        duration=info.duration,
        video_url=info.video_url,
        video_id=info.video_id,
    )


@app.get("/api/download")
async def download_video(video_id: str = Query(..., description="视频ID")):
    """代理下载视频文件"""
    cached = video_cache.get(video_id)
    if not cached:
        raise HTTPException(status_code=404, detail="请先解析视频链接")

    video_url = cached["video_url"]
    title = cached["title"]

    # 清理文件名中的非法字符
    safe_title = "".join(
        c for c in title if c not in r'\/:*?"<>|'
    ).strip() or video_id
    filename = f"{safe_title}.mp4"

    logger.info(f"下载请求: {video_id} -> {filename}")

    try:
        # 流式代理下载
        download_headers = {
            "User-Agent": (
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
            "Referer": "https://www.douyin.com/",
        }

        req = http_client.build_request("GET", video_url, headers=download_headers)
        resp = await http_client.send(req, stream=True)

        if resp.status_code != 200:
            await resp.aclose()
            raise HTTPException(status_code=502, detail="视频下载失败，请重新解析")

        content_length = resp.headers.get("content-length")
        encoded_filename = quote(filename)
        response_headers = {
            "Content-Disposition": (
                f'attachment; filename="{video_id}.mp4"; '
                f"filename*=UTF-8''{encoded_filename}"
            ),
        }
        if content_length:
            response_headers["Content-Length"] = content_length

        async def stream_video():
            try:
                async for chunk in resp.aiter_bytes(chunk_size=65536):
                    yield chunk
            except Exception:
                logger.warning(f"Download stream interrupted for {video_id}")
            finally:
                await resp.aclose()

        return StreamingResponse(
            stream_video(),
            media_type="video/mp4",
            headers=response_headers,
        )

    except httpx.TimeoutException:
        raise HTTPException(status_code=504, detail="下载超时，请重试")


# --- 静态文件 + 首页 ---

app.mount("/static", StaticFiles(directory="static"), name="static")


@app.get("/")
async def index():
    return FileResponse("static/index.html")


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="127.0.0.1", port=8000)
