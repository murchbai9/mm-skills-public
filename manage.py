"""Install or check the three skills. Never write local data to the source tree."""
import argparse
import os
from pathlib import Path
import re
import sys

ROOT = Path(__file__).resolve().parent
SKILLS = Path.home() / ".codex/skills"
ENGINE = Path(os.environ.get("MM_TRANSCRIBE_HOME") or Path.home() / ".codex/mm-transcribe-runtime").expanduser()
FILES = {
    "mm-longread": ("references/usage.md", "scripts/reader.py", "scripts/doc_import.py", "scripts/xread.py"),
    "mm-research": ("references/sources.md", "scripts/sources.py"),
    "mm-transcribe": ("scripts/run.py", "scripts/transcribe"),
}
ENGINE_FILES = ("transcribe.py", "speech.py", "xhs_audio.py", "requirements.txt", "小红书链接转逐字稿.command")
PRIVATE = re.compile(
    r"(?i)(?:https?://(?:[a-z0-9-]+\.)*notion\.(?:so|com|site)/|collection:[/]{2}|"
    r"[/]Users[/][^/\s]+/|\b[\da-f]{8}-(?:[\da-f]{4}-){3}[\da-f]{12}\b|"
    r"(?:gh[pousr]_|github_pat_|sk-proj-)[A-Za-z0-9_\-]{18,}|"
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----|[?&](?:xsec_token|access_token)=)"
)


def sources():
    for name, extra in FILES.items():
        for sub in ("SKILL.md", "agents/openai.yaml", *extra):
            yield Path("skills") / name / sub, SKILLS / name / sub
    for name in ENGINE_FILES:
        yield Path("tools/mm-transcribe") / name, ENGINE / name


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["check", "install"], nargs="?", default="check")
    action = parser.parse_args().action
    install = action == "install"
    changes = []
    for rel, dest in sources():
        src = ROOT / rel
        if not src.is_file() or src.is_symlink() or dest.is_symlink():
            sys.exit(f"请核对源文件和目标路径，缺失文件或符号链接不能同步。{rel}")
        data = src.read_text(encoding="utf-8")
        if PRIVATE.search(data):
            sys.exit(f"发现可能的私有配置，已停止。请检查 {rel}")
        if rel.suffix == ".py":
            compile(data, str(rel), "exec")
        executable = rel.name == "transcribe" or rel.suffix == ".command"
        if dest.exists():
            same = dest.read_text(encoding="utf-8") == data
            if same and (not executable or dest.stat().st_mode & 0o100):
                continue
            if install:
                sys.exit(f"本机文件已经存在且不同，未覆盖任何文件。请手动核对 {rel}")
        changes.append((rel, dest, data, executable))

    for rel, dest, data, executable in changes:
        print(rel)
        if install:
            dest.parent.mkdir(parents=True, exist_ok=True)
            with dest.open("x", encoding="utf-8") as file:
                file.write(data)
            if executable:
                dest.chmod(dest.stat().st_mode | 0o100)
    print(f"{action} · {len(changes)} 个文件" + ("有差异" if action == "check" else "已写入"))
    return int(action == "check" and bool(changes))


if __name__ == "__main__":
    sys.exit(main())
