---
name: mm-transcribe
description: 在本地将中文录音、视频和公开小红书视频笔记转成逐字稿、时间码文稿和 SRT 字幕，适用于整理访谈、核对原话与制作字幕。
---

# 音视频转写

使用有权处理的音视频。支持 M4A、MP3、WAV、MP4、MOV、WebM 等格式，处理第一条音轨。启动前可检查本机环境。

```bash
TRANSCRIBE="$HOME/.codex/skills/mm-transcribe/scripts/transcribe"
"$TRANSCRIBE" --check
"$TRANSCRIBE" --out "$PWD/output/transcripts" -- "/素材路径/访谈.m4a"
```

小红书视频可通过标准输入传入完整分享文字，保留原链接参数，不把临时参数写进对外材料。

```bash
"$HOME/.codex/skills/mm-transcribe/scripts/transcribe" <<'SHARES'
在此粘贴完整的公开视频链接
SHARES
```

- 链接失效、需要登录或验证时停止，说明原因。其他平台的素材请使用获准处理的本地文件。
- 默认使用 `~/.codex/mm-transcribe-runtime` 的 Python 环境和 Whisper 模型。自定义目录可设置 `MM_TRANSCRIBE_HOME`。
- 默认输出到当前目录下的 `output/transcripts/`。同名素材会另建目录。批量任务逐项检查成功和失败情况。
- 检查逐字稿、时间码和字幕均有内容，核对音轨首尾。多位发言人不会自动分角色。引用姓名、金额、专业术语或原话之前要回听。
