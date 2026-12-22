"""Local checks with synthetic input. No service credentials, API calls or model required."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
import yaml

import manage

ROOT = manage.ROOT
READER = ROOT / "skills/mm-longread/scripts/reader.py"
SOURCES = ROOT / "skills/mm-research/scripts/sources.py"


def run(script, *args, expected=0, home=None):
    env = dict(os.environ)
    env.pop("X_APP_BEARER_TOKEN", None)
    env.pop("MM_TRANSCRIBE_HOME", None)
    if home:
        env["HOME"] = str(home)
    result = subprocess.run([sys.executable, "-B", script, *args], env=env,
                            capture_output=True, text=True, timeout=15)
    if result.returncode != expected:
        raise AssertionError(result.stderr or result.stdout)
    return result.stdout


class Skills(unittest.TestCase):
    def test_metadata_and_links(self):
        for name in manage.FILES:
            skill = ROOT / "skills" / name
            header = (skill / "SKILL.md").read_text().split("---", 2)[1]
            meta = yaml.safe_load(header)
            self.assertEqual(meta["name"], name)
            self.assertTrue(meta["description"])
            agent = yaml.safe_load((skill / "agents/openai.yaml").read_text())
            self.assertIn("$" + name, agent["interface"]["default_prompt"])
            for md in skill.rglob("*.md"):
                for link in re.findall(r"\]\(([^)]+)\)", md.read_text()):
                    if "://" not in link:
                        self.assertTrue((md.parent / link).is_file(), link)

    def test_portable_sources(self):
        files = [rel for rel, _ in manage.sources()]
        files += [Path(name) for name in (".gitignore", "README.md", "manage.py", "requirements.txt", "test_skills.py")]
        for rel in files:
            data = (ROOT / rel).read_text()
            self.assertIsNone(manage.PRIVATE.search(data), str(rel))
            if rel.suffix == ".py":
                compile(data, str(rel), "exec")
        self.assertIsNotNone(manage.PRIVATE.search("/" + "Users/" + "example/demo.txt"))

    def test_no_reverse_sync(self):
        with TemporaryDirectory() as tmp:
            run(ROOT / "manage.py", "export", home=tmp, expected=2)

    def test_source_guard(self):
        reply = json.loads(run(SOURCES, "bilibili", "read", "bad-id", expected=1))
        self.assertFalse(reply["ok"])
        self.assertIn("BV", reply["message"])

    def test_longread_and_preview(self):
        with TemporaryDirectory() as tmp:
            doc, cache = Path(tmp) / "article.txt", Path(tmp) / "cache.json"
            doc.write_text("请登录后阅读全文")
            brief = json.loads(run(READER, "file", doc, "--save", cache, expected=2))
            self.assertEqual(brief["status"], "preview_only")
            self.assertFalse(cache.exists())
            doc.write_text("一次模拟访谈中的提问与回答。\n" * 25 + "核对结束。")
            result = json.loads(run(READER, "file", doc, "--save", cache))
            self.assertEqual(result["status"], "body_available")
            part = json.loads(run(READER, "file", cache, "--section", "1"))
            self.assertTrue(part["text"].endswith("核对结束。"))

    def test_transcript_export(self):
        sys.path.insert(0, str(ROOT / "tools/mm-transcribe"))
        try:
            from transcribe import export
        finally:
            sys.path.pop(0)
        with TemporaryDirectory() as tmp:
            rows = [{"start": 1200, "end": 2600, "text": "一段测试。"}]
            info = {"title": "模拟", "filename": "sample.wav", "seconds": 3}
            path = export(rows, info, tmp)
            self.assertNotEqual(path, export(rows, info, tmp))
            self.assertEqual((path / "逐字稿.txt").read_text().strip(), rows[0]["text"])
            self.assertIn("00:01", (path / "时间码.md").read_text())
            self.assertIn("00:00:01,200 --> 00:00:02,600", (path / "字幕.srt").read_text())

    def test_clean_install_and_conflict(self):
        with TemporaryDirectory() as tmp:
            cli = ROOT / "manage.py"
            run(cli, "install", home=tmp)
            run(cli, "check", home=tmp)
            installed = Path(tmp) / ".codex/skills"
            self.assertTrue(os.access(installed / "mm-transcribe/scripts/transcribe", os.X_OK))
            absent = installed / "mm-longread/SKILL.md"
            absent.unlink()
            edited = installed / "mm-research/SKILL.md"
            edited.write_text("本地版本")
            run(cli, "install", home=tmp, expected=1)
            self.assertEqual(edited.read_text(), "本地版本")
            self.assertFalse(absent.exists())


if __name__ == "__main__":
    unittest.main()
