# 抖音视频下载 Web 应用

粘贴抖音链接，一键下载无水印视频。

## 功能

- 支持抖音短链（`v.douyin.com`）、长链（`www.douyin.com/video/xxx`）
- 支持从 App 分享文本中自动提取链接
- 粘贴后自动解析，显示视频封面、标题、作者、时长
- 下载无水印视频
- 后端流式代理下载，绕过 CORS/Referer 限制
- 响应式设计，支持手机端

## 快速启动

```bash
cd douyin_downloader
pip install -r requirements.txt
python app.py
```

浏览器打开 http://127.0.0.1:8000

## 项目结构

```
douyin_downloader/
├── app.py              # FastAPI 后端（API + 静态文件服务）
├── douyin_parser.py    # 抖音链接解析核心模块
├── requirements.txt    # Python 依赖（fastapi, uvicorn, httpx）
└── static/
    ├── index.html      # 前端页面
    ├── style.css       # 样式
    └── script.js       # 前端交互逻辑
```

## 技术方案

| 组件 | 选型 |
|------|------|
| 后端 | FastAPI + uvicorn |
| HTTP 客户端 | httpx（异步） |
| 前端 | HTML + Tailwind CDN + vanilla JS |
| 数据来源 | iesdouyin.com 分享页 SSR 数据（`_ROUTER_DATA`） |

### 解析流程

```
用户粘贴链接
  → 提取 URL（支持短链/长链/分享文本）
  → 短链跟踪 302 重定向，提取 video_id
  → 请求 iesdouyin.com/share/video/{id}/（移动端 UA）
  → 解析 _ROUTER_DATA 中的 JSON 数据
  → 提取视频信息（标题/作者/封面/播放地址）
  → 替换 playwm → play 获取无水印地址
  → 后端流式代理下载
```

### API 接口

| 方法 | 路径 | 说明 |
|------|------|------|
| GET | `/` | 前端页面 |
| POST | `/api/parse` | 解析抖音链接，返回视频信息 |
| GET | `/api/download?video_id=xxx` | 代理下载视频文件 |

**POST /api/parse 请求：**
```json
{ "url": "https://v.douyin.com/xxx/ 或分享文本" }
```

**成功响应：**
```json
{
  "title": "视频标题",
  "author": "作者",
  "author_avatar": "头像URL",
  "cover": "封面URL",
  "duration": 68,
  "video_url": "无水印视频URL",
  "video_id": "7617423992874658953"
}
```

## 安全措施

- **SSRF 防护**：URL 域名白名单（仅允许 douyin.com / iesdouyin.com）
- **有界缓存**：最多 200 条，自动淘汰最旧条目
- **文件名编码**：RFC 5987 编码，正确处理中文文件名
- **仅绑定 localhost**：默认只监听 127.0.0.1

## 已知限制

- 抖音页面结构可能变化，导致解析失败（需更新 `douyin_parser.py`）
- 不支持图文笔记、直播回放
- 不支持批量下载（仅单链接）
- 视频 CDN 地址有时效性，解析后应尽快下载

## 依赖

```
fastapi>=0.115.0
uvicorn>=0.30.0
httpx>=0.27.0
```

Python 3.10+
