# MM Skills｜市场调研与内容策划

我用这 3 个 Codex Skills 做行业调研、准备嘉宾采访和整理产品营销素材。

- **[市场调研](skills/mm-research/SKILL.md)**　从行业资料和社媒讨论中整理用户关心的问题，附上原始链接。
- **[长文阅读](skills/mm-longread/SKILL.md)**　提炼文章的核心观点和关键数据，对照原文核实出处。
- **[音视频转写](skills/mm-transcribe/SKILL.md)**　在本地把录音和视频转成带时间码的逐字稿和 SRT 字幕。

<details>
<summary><strong>安装、测试与版本维护</strong></summary>

## 安装

在仓库根目录运行以下命令。需要 Python 3.12。本地语音识别还需要 Apple 芯片 Mac 和 FFmpeg。

```bash
python3.12 manage.py install
python3.12 manage.py check
```

安装程序将三项技能写入 `~/.codex/skills/`，将[转写引擎](tools/mm-transcribe/)写入 `~/.codex/mm-transcribe-runtime/`。若已有同名文件且内容不同，安装会停止，避免覆盖现有配置。新建 Codex 对话即可检查技能列表。

### 调研与长文阅读

两项技能共用一个独立环境。联网安装所需软件包后，可以离线运行测试。

```bash
R="$HOME/.codex/mm-research-runtime"
mkdir -p "$R/home"
python3.12 -m venv "$R/venv"
"$R/venv/bin/python" -m pip install -r requirements.txt
"$R/venv/bin/python" -B test_skills.py -v
```

X 付费接口默认关闭，普通阅读无需提供密钥。

### 本地转写

转写引擎使用单独的 Python 环境。请确认 `ffmpeg` 可执行。模型下载约 1.61 GB，已有模型时可以复用对应的两个文件。

```bash
T="$HOME/.codex/mm-transcribe-runtime"
python3.12 -m venv "$T/.venv"
"$T/.venv/bin/python" -m pip install -r "$T/requirements.txt"
"$T/.venv/bin/hf" download mlx-community/whisper-large-v3-turbo config.json weights.safetensors \
  --local-dir "$T/.models/whisper-large-v3-turbo"
"$HOME/.codex/skills/mm-transcribe/scripts/transcribe" --check
```

将示例路径换成有权处理的本地文件。

```bash
"$HOME/.codex/skills/mm-transcribe/scripts/transcribe" -- "/素材路径/访谈.m4a"
```

文稿默认存放在当前目录的 `output/transcripts/`，同名作品会另建目录。双击引擎目录中的 `.command` 处理小红书公开链接时，默认输出到 `~/Documents/Transcripts/`。如需使用其他引擎目录，请在安装和调用前设置 `MM_TRANSCRIBE_HOME` 为可信的绝对路径。交付前回听人名、数字、术语和直接引用。

## 维护

`python3.12 manage.py check` 只读核对仓库文件与安装版本的差异。请直接在仓库中维护通用规则，个人资料、令牌、音视频和文稿留在仓库之外。离线测试不验证外部平台可用性和语音识别效果。

</details>
