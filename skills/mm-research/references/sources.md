# 信息源与检索工具

## 公开讨论

- 小红书、抖音等平台使用当前获准的浏览器查看公开页面。记录检索词、时间范围、排序方式和实际阅读的样本，避免把页面显示的评论总数当作已分析的评论数。
- 区分作者自述、评论中的不同体验和产品官方说明。没有实际查看的图片、视频或评论不可作为证据。需要登录或验证时停止，避免复制登录凭据。
- 微信公众号可按标题、主题或作者查找公开索引。摘要用于发现线索，引用前通过作者官网、获准使用的刊载页或用户提供的文件核对正文。
- 对 X 公开帖，官方 oEmbed 通常只提供预览。遇到长文，按[长文阅读](../../mm-longread/SKILL.md)核对原始版本与阅读范围。

## 命令行

在技能目录中执行。将示例替换为公开检索词或目标链接。

```bash
python3.12 scripts/sources.py bilibili search '智能硬件 产品体验' --limit 3
python3.12 scripts/sources.py youtube search 'product demo' --limit 3
python3.12 scripts/sources.py github search 'speech recognition language:Python' --limit 3
python3.12 scripts/sources.py x read 'https://x.com/作者/status/帖子编号'
```

B 站支持 `bilibili read BV号`。YouTube 支持 `youtube read 视频ID` 和 `youtube subtitle 视频ID`，需要中文字幕时加 `--lang zh-Hans,zh`。数字与引语应回看原始版本。GitHub 支持 `github read owner/repo` 和 `github read owner/repo/issues/编号`。

B 站、YouTube 和 GitHub 的脚本依赖安装在 `~/.codex/mm-research-runtime/venv` 中的 [Agent Reach](https://github.com/Panniantong/Agent-Reach)、bilibili-cli 和 yt-dlp。脚本使用独立的运行目录。X 预览使用[官方 oEmbed](https://docs.x.com/x-for-websites/oembed-api)。网络限制、身份验证或超时可能导致检索不完整。
