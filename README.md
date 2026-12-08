<div align="center">
  <a href="https://v2.nonebot.dev/store">
    <img src="https://raw.githubusercontent.com/A-kirami/nonebot-plugin-template/resources/nbp_logo.png" width="180" height="180" alt="NoneBotPluginLogo">
  </a>
  <br>
  <p>
    <img src="https://raw.githubusercontent.com/A-kirami/nonebot-plugin-template/resources/NoneBotPlugin.svg" width="240" alt="NoneBotPluginText">
  </p>
</div>

<div align="center">

# nonebot-plugin-mortis-analysis

_✨ 小睦解析 · 多平台视频、图文与 GitHub 链接解析插件（平台主题长图 / 热门评论 / B站 AI 总结） ✨_

<a href="./LICENSE">
  <img src="https://img.shields.io/github/license/Ryshcyn/nonebot-plugin-mortis-analysis.svg" alt="license">
</a>
<a href="https://pypi.python.org/pypi/nonebot-plugin-mortis-analysis">
  <img src="https://img.shields.io/pypi/v/nonebot-plugin-mortis-analysis.svg" alt="pypi">
</a>
<img src="https://img.shields.io/badge/python-3.10+-blue.svg" alt="python">
<a href="https://v2.nonebot.dev/">
  <img src="https://img.shields.io/badge/nonebot-2.3+-red.svg" alt="nonebot">
</a>
<a href="https://github.com/nonebot/adapter-onebot">
  <img src="https://img.shields.io/badge/adapter-OneBot%20v11-brightgreen.svg" alt="onebot v11">
</a>
<a href="https://github.com/Ryshcyn/nonebot-plugin-mortis-analysis/stargazers">
  <img src="https://img.shields.io/github/stars/Ryshcyn/nonebot-plugin-mortis-analysis.svg?style=social" alt="stars">
</a>

</div>

---

## 📖 介绍

适用于 **NoneBot2 / OneBot v11** 的多平台视频、图文与 GitHub 分享链接自动解析插件。群聊或私聊中发送分享链接即可自动获取作品信息长图、热门评论、B站 AI 总结以及可播放媒体。

### ✨ 核心特性

- **平台主题信息长图**：封面、标题、作者、发布时间、点赞/评论/收藏/转发数据与简介集中排版，热门评论直接内嵌于长图下方。
- **按平台专属配色**：哔哩哔哩蓝粉、抖音红青、小红书红白、快手暖橙、GitHub 暗夜。
- **B站高阶能力**：支持视频/分P（按码率自动挑选不超限的最高清晰度 AVC 流）、**AI 视频总结**、番剧（`ep`/`ss`）、动态、直播间、专栏、收藏夹、移动端链接、消息内嵌 BV 号，以及 `提取音频` 指令。
- **GitHub 链接解析**：支持仓库、Issue、Pull Request 与 Release 链接，生成暗夜主题卡片（含 Star/Fork/Issue/状态/语言/协议/标签与评论）。
- **匿名解析与凭据隔离**：抖音、快手匿名可用；小红书 Cookie 仅注入官方 HTTPS 域名，不传给短链或媒体 CDN。
- **稳定性与防刷屏**：内置会话级 TTL 去重、并发下载限流、分阶段视频上限拦截（默认 8 分钟 / 80 MB，不转码不静默截断）、B站音视频流与图集并发下载。
- **灵活交互与降级**：支持引用回复文案 / OneBot v11 表情回应（`emoji` 模式）/ 静默模式；支持群级按平台单独开关；长图渲染或单条媒体失败时自动优雅降级。

---

## 🖼️ 效果示例

先回复解析提示，再依次发送信息长图与原始媒体（点击图片可查看大图）：

**群聊发送效果**

![群聊中依次发送解析提示、作品信息长图和视频](https://raw.githubusercontent.com/Ryshcyn/nonebot-plugin-mortis-analysis/main/assets/examples/chat.png)

| 哔哩哔哩 | 抖音 | 小红书 |
| :---: | :---: | :---: |
| <img src="https://raw.githubusercontent.com/Ryshcyn/nonebot-plugin-mortis-analysis/main/assets/examples/bilibili.png" width="260" alt="哔哩哔哩作品信息和热门评论"> | <img src="https://raw.githubusercontent.com/Ryshcyn/nonebot-plugin-mortis-analysis/main/assets/examples/douyin.png" width="260" alt="抖音作品信息和热门评论"> | <img src="https://raw.githubusercontent.com/Ryshcyn/nonebot-plugin-mortis-analysis/main/assets/examples/xiaohongshu.png" width="260" alt="小红书作品信息和热门评论"> |

---

## 🌐 平台支持

| 平台 | 作品与媒体 | 信息长图与评论 | 访问方式 |
| --- | --- | --- | --- |
| **哔哩哔哩** | 视频、分P（含按需 `提取音频`）；番剧、动态、直播、专栏、收藏夹 | 视频/番剧支持长图、热评与 AI 总结 | 公开内容可匿名；AI 总结等部分功能需 `SESSDATA` |
| **抖音** | 视频、图集、实况图、背景音乐 | 红青主题长图、可用热评 | 匿名访问，无需登录 Cookie |
| **小红书** | 视频、图文笔记、实况图 | 红白主题长图、页面可用评论 | 匿名或配置 Cookie；分享链接保留 `xsec_token` |
| **快手** | 短视频、图集 | 暖橙主题长图 | 匿名访问 |
| **GitHub** | 仓库、Issue、Pull Request、Release | 暗夜主题卡片、Issue/PR 评论 | 公开内容可匿名；可选配置 Token 提高速率上限 |
| **网易云音乐** | 音乐分享 | 音乐信息与音频 | 部分解析依赖第三方公开接口 |

> 网站接口、地区、登录状态及平台风控会影响可用性；本插件不处理验证码或付费授权。

---

## 💿 安装

### 环境要求
- Python 3.10+、NoneBot2（2.3+）、OneBot v11 适配器（支持图片、视频与合并转发接口）
- 系统安装 **FFmpeg**、**Chromium**、**中文字体** 和 **Node.js**

<details open>
<summary>使用 nb-cli 安装（推荐）</summary>

在 NoneBot2 项目的根目录下打开命令行，输入以下指令即可安装：

```bash
nb plugin install nonebot-plugin-mortis-analysis
```

</details>

<details>
<summary>使用包管理器安装</summary>

在 NoneBot2 项目的插件目录下，打开命令行，根据你使用的包管理器，输入相应的安装命令：

<details>
<summary>pip</summary>

```bash
pip install nonebot-plugin-mortis-analysis
```

</details>
<details>
<summary>uv</summary>

```bash
uv add nonebot-plugin-mortis-analysis
```

</details>
<details>
<summary>poetry</summary>

```bash
poetry add nonebot-plugin-mortis-analysis
```

</details>

打开 NoneBot2 项目根目录下的 `pyproject.toml` 文件，在 `[tool.nonebot]` 部分追加写入：

```toml
plugins = ["nonebot_plugin_mortis_analysis"]
```

</details>

---

## ⚙️ 配置

在 NoneBot2 项目的 `.env` 文件中添加下表中的**可选配置**（零配置即可加载运行；同时兼容旧前缀 `MORTIS_RESOLVER_*`，优先使用 `MORTIS_ANALYSIS_*`）：

| 配置项 | 必填 | 默认值 | 说明 |
| :--- | :---: | :---: | :--- |
| `MORTIS_ANALYSIS_ENABLED` | 否 | `true` | 全局启用解析 |
| `MORTIS_ANALYSIS_PARSE_NOTICE` | 否 | `小睦将为你解析～` | 引用原消息的解析提示语；设为空字符串可关闭提示 |
| `MORTIS_ANALYSIS_NOTICE_MODE` | 否 | `text` | 解析提示模式：`text`（引用文案）、`emoji`（贴表情回应，不支持时回退文案）、`off`（静默） |
| `MORTIS_ANALYSIS_NOTICE_EMOJI_ID` | 否 | `124` | `emoji` 模式下贴给原消息的 QQ 表情 ID |
| `MORTIS_ANALYSIS_NICKNAME` | 否 | `小睦解析` | 长图署名 |
| `MORTIS_ANALYSIS_HOT_COMMENT_COUNT` | 否 | `5` | 热评条数（`0`–`10`，`0` 表示不展示评论） |
| `MORTIS_ANALYSIS_VIDEO_MAX_DURATION` | 否 | `480` | 视频时长上限（秒），各平台统一使用 |
| `MORTIS_ANALYSIS_VIDEO_MAX_SIZE_MB` | 否 | `80` | 视频大小上限（MB，范围 `1`–`100`） |
| `MORTIS_ANALYSIS_DEDUPE_SECONDS` | 否 | `60` | 同一会话内相同链接的去重窗口（秒，`0` 表示关闭） |
| `MORTIS_ANALYSIS_CONCURRENCY` | 否 | `3` | 同时进行媒体下载/合并的最大并发数（`1`–`16`） |
| `MORTIS_ANALYSIS_BILI_AI_SUMMARY` | 否 | `true` | 配置 B站 `SESSDATA` 后是否在长图中展示 AI 总结 |
| `MORTIS_ANALYSIS_SEND_LIVE_PHOTO` | 否 | `true` | 存在实况图（Live Photo）时是否附带发送 |
| `MORTIS_ANALYSIS_BILI_SESSDATA` | 否 | 空 | B站 `SESSDATA` 值 |
| `MORTIS_ANALYSIS_XHS_CK` | 否 | 空 | 小红书完整 Cookie 请求头值 |
| `MORTIS_ANALYSIS_GITHUB_TOKEN` | 否 | 空 | 可选 GitHub Token（提高 API 速率上限） |
| `GLOBAL_RESOLVE_CONTROLLER` | 否 | 空 | 逗号分隔的全局禁用平台名：`bilibili,dy,xiaohongshu,kuaishou,github,netease` |
| `HTMLRENDER_BROWSER_EXECUTABLE_PATH` | 否 | 默认值 | 系统 Chromium 路径 |

> 兼容旧配置项：`BILI_SESSDATA`、`XHS_CK`、`R_GLOBAL_NICKNAME` 分别作为对应带 `MORTIS_ANALYSIS_` 前缀配置的后备值。修改 `.env` 后重启机器人生效。

---

## 🎉 使用

### 自动解析
在群聊或私聊中直接发送受支持平台的分享链接、卡片或 B站 BV 号即可自动解析。

### 指令表

| 指令 | 权限 | 需要@ | 范围 | 说明 |
| :--- | :---: | :---: | :---: | :--- |
| `开启解析 [平台]` | 群管/群主/主人 | 是 | 群聊/私聊 | 开启当前会话解析，或单独开启某平台（如 `开启解析 github`） |
| `关闭解析 [平台]` | 群管/群主/主人 | 是 | 群聊/私聊 | 关闭当前会话解析，或单独关闭某平台（如 `关闭解析 抖音`） |
| `查看解析状态` | 群管/群主/主人 | 是 | 群聊/私聊 | 查看当前会话的总开关、热评模式及各平台开关状态 |
| `开启评论` / `关闭评论` | 群管/群主/主人 | 是 | 群聊/私聊 | 控制当前会话是否抓取并展示热门评论 |
| `切换评论模式` | 群管/群主/主人 | 是 | 群聊/私聊 | 在【信息长图内嵌评论】与【文字合并转发】之间切换 |
| `提取音频 <B站链接/BV号>` | 所有人 | 否 | 群聊/私聊 | 单独提取 B站视频音频（别名 `bm`，支持回复含链接消息） |
| `查看关闭解析` | 主人 | 否 | 群聊/私聊 | 私信查看停用解析的会话列表 |
| `重载评论模板` | 主人 | 否 | 群聊/私聊 | 重载文字模式配套的独立评论模板 |

---

## 📦 数据持久化与开发

所有插件写入的文件均由 `nonebot-plugin-localstore` 管理（可通过 `LOCALSTORE_USE_CWD` 或 `LOCALSTORE_PLUGIN_*_DIR` 配置目录，容器部署建议持久化）。

```bash
python -m pip install -e '.[dev]'
python -m unittest discover -s tests -v
python scripts/check_package.py
python -m build
python -m twine check --strict dist/*
```

---

## 📄 许可证

本项目采用 [MulanPSL-2.0](./LICENSE) 开源许可证。平台名称和图标仅用于标识内容来源。
