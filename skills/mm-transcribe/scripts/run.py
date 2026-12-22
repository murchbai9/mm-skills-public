"""Skill adapter for the installed MM transcription engine."""
import argparse
import importlib.util
from pathlib import Path
import re
import shutil
import subprocess
import sys
from tempfile import TemporaryDirectory
import wave

ENGINE = Path(sys.argv.pop(1)).expanduser().resolve()
sys.path.insert(0, str(ENGINE))

try:
    from speech import MODEL, recognize
    from transcribe import export, stamp
    from xhs_audio import Problem, extract
except ImportError as exc:
    sys.exit(f"MM 转写依赖缺失，请检查 {ENGINE} 的虚拟环境（{exc.name}）。")

MEDIA = {".mp3", ".m4a", ".wav", ".aac", ".flac", ".opus", ".ogg", ".aif", ".aiff",
         ".mp4", ".mov", ".webm", ".mkv", ".m4v", ".avi", ".caf", ".amr", ".3gp"}
LINK = re.compile(r"https?://(?:[\w-]+\.)*(?:xiaohongshu\.com|xhslink\.com)/[a-zA-Z0-9_/?.=&%+~@:#-]+", re.I)


def check():
    missing = [k for k in ("opencc", "mlx_whisper", "yt_dlp") if not importlib.util.find_spec(k)]
    if missing:
        raise Problem("缺少 Python 依赖 " + ", ".join(missing))
    if not all((MODEL / f).is_file() for f in ("config.json", "weights.safetensors")):
        raise Problem(f"本地模型文件不完整，请检查 {MODEL}")
    if not shutil.which("ffmpeg"):
        raise Problem("未找到 FFmpeg。")


def local_audio(src, wav):
    if src.suffix.lower() not in MEDIA or not src.is_file():
        raise Problem("未找到可读的本地音视频文件。请使用单个音视频文件路径。")
    try:
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-protocol_whitelist", "file,pipe",
            "-i", str(src.resolve()), "-map", "0:a:0", "-vn", "-ac", "1", "-ar", "16000",
            "-c:a", "pcm_s16le", str(wav)
        ], check=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    except subprocess.CalledProcessError:
        raise Problem("本地文件没有可用音轨或解码失败，未生成文稿。") from None
    return {"title": src.stem, "filename": src.name}


def audible_ranges(pcm, rate):
    """Keep a little room around speech and skip long stretches of near-digital silence."""
    import numpy as np
    audio = np.frombuffer(pcm, dtype="<i2")
    width = rate // 10
    blocks = np.pad(audio, (0, -len(audio) % width)).reshape(-1, width)
    active = np.flatnonzero((blocks.max(axis=1) >= 12) | (blocks.min(axis=1) <= -12))
    if not active.size:
        return
    for part in np.split(active, np.flatnonzero(np.diff(active) >= 51) + 1):
        left = max(0, (int(part[0]) - 4) * width)
        right = min(audio.size, (int(part[-1]) + 5) * width)
        yield left, right


def transcribe_wav(wav):
    # Keep 16 kHz speech on disk. For interviews, split near a quiet interval.
    import numpy as np
    with wave.open(str(wav), "rb") as stream:
        rate, frames = stream.getframerate(), stream.getnframes()
        if (rate, stream.getnchannels(), stream.getsampwidth()) != (16000, 1, 2):
            raise Problem("音轨格式不正确。")
        if frames < rate // 2:
            raise Problem("音轨不足半秒，未生成文稿。")
        rows, start = [], 0
        while start < frames:
            end = frames
            if frames - start > 630 * rate:
                left = start + 580 * rate
                stream.setpos(left)
                window = np.frombuffer(stream.readframes(40 * rate), dtype="<i2")
                level = np.abs(window.astype(np.float32)).reshape(-1, rate // 4).mean(axis=1)
                end = left + int(level.argmin()) * (rate // 4) + rate // 8
            stream.setpos(start)
            pcm = stream.readframes(end - start)
            if len(pcm) != 2 * (end - start):
                raise Problem("音轨被截断。")
            for lo_frame, hi_frame in audible_ranges(pcm, rate):
                chunk = wav
                shift = round((start + lo_frame) * 1000 / rate)
                limit = round((start + hi_frame) * 1000 / rate)
                if start + lo_frame or start + hi_frame != frames:
                    chunk = wav.parent / "part.wav"
                    with wave.open(str(chunk), "wb") as output:
                        output.setparams((1, 2, rate, 0, "NONE", "not compressed"))
                        output.writeframes(pcm[lo_frame * 2:hi_frame * 2])
                    print(f"处理 {stamp(shift)} 至 {stamp(limit)}", flush=True)
                block = recognize(chunk, allow_empty=True)
                for cue in block:
                    lo = max(shift + cue["start"], rows[-1]["end"] if rows else 0)
                    hi = min(shift + cue["end"], limit)
                    if hi > lo:
                        rows.append({"text": cue["text"], "start": lo, "end": hi})
            start = end
    if not rows:
        raise Problem("未识别出人声，未生成文稿。")
    return rows, frames / rate


def inputs(args):
    for raw in args:
        links = LINK.findall(raw)
        if links:
            yield from links
        else:
            yield raw


def convert(item, out):
    with TemporaryDirectory(prefix="mm-transcribe-") as tmp:
        wav = Path(tmp) / "speech.wav"
        if LINK.fullmatch(item):
            info = extract(item, tmp)
        elif "://" in item:
            raise Problem("在线来源当前支持小红书视频笔记，也可传本地音视频文件。")
        else:
            info = local_audio(Path(item).expanduser(), wav)
        rows, seconds = transcribe_wav(wav)
        info["seconds"] = seconds
        folder = export(rows, info, out)
        if not all((folder / name).stat().st_size for name in ("逐字稿.txt", "时间码.md", "字幕.srt")):
            raise Problem("导出不完整，请检查输出目录。")
        print(f"{stamp(round(seconds) * 1000)}  ·  {len(rows)} 段  ·  {folder}", flush=True)
        if seconds - rows[-1]["end"] / 1000 > 6:
            print("提示：最后一句与音轨末尾相隔超过 6 秒，建议回听片尾。", flush=True)


def main():
    p = argparse.ArgumentParser(description="将小红书视频链接或本地中文音视频转成文字。")
    p.add_argument("sources", nargs="*", help="每个链接或文件路径单独传入")
    p.add_argument("--out", type=Path, default=Path.cwd() / "output/transcripts")
    p.add_argument("--check", action="store_true", help="检查本机依赖后退出")
    args = p.parse_args()
    check()
    if args.check:
        print(f"转写环境就绪  ·  {ENGINE}  ·  {MODEL.name}")
        return 0
    if not args.sources:
        if sys.stdin.isatty():
            p.error("请传入链接、分享文本或音视频路径。")
        # Only accept web links via stdin. A pasted share caption is never a local file path.
        args.sources = LINK.findall(sys.stdin.read())
        if not args.sources:
            raise Problem("分享文本里没有识别到小红书链接。")
    items = list(dict.fromkeys(inputs(args.sources)))
    failed = 0
    for index, item in enumerate(items, 1):
        print(f"[{index}/{len(items)}]", flush=True)
        try:
            convert(item, args.out.expanduser().resolve())
        except Problem as exc:
            print(f"第 {index} 项失败，{exc}", file=sys.stderr)
            failed += 1
        except Exception as exc:
            # Avoid including temporary share parameters in terminal output.
            print(f"第 {index} 项失败（{type(exc).__name__}），请检查来源和运行环境。", file=sys.stderr)
            failed += 1
    return int(failed > 0)


if __name__ == "__main__":
    try:
        sys.exit(main())
    except Problem as exc:
        sys.exit(str(exc))
    except KeyboardInterrupt:
        sys.exit("已停止。")
