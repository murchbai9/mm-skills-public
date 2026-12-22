"""Small public research client for MM. No user credentials, posting, or login import."""
import argparse
import datetime
import json
import os
from html.parser import HTMLParser
from pathlib import Path
import re
import subprocess
import sys
import urllib.parse
import urllib.request
import urllib.error

RUNTIME = Path(__file__).resolve().parents[3] / "mm-research-runtime"
if not RUNTIME.is_dir():
    RUNTIME = Path.home() / ".codex/mm-research-runtime"
BACKENDS = {"bilibili": "bili-cli", "youtube": "yt-dlp", "github": "github-api"}
STATUS = re.compile(r"https://(?:(?:www|mobile)\.)?(?:x|twitter)\.com/([A-Za-z0-9_]{1,15})/status/([0-9]{1,22})(?:/[^?#]*)?(?:[?#].*)?",re.I)

class Post(HTMLParser):
    def __init__(self):
        super().__init__()
        self.body, self.tail, self.links, self.active = [], [], [], False
    def handle_starttag(self, tag, attrs):
        if tag == "p":
            self.active = True
        if tag == "br" and self.active:
            self.body.append("\n")
        if tag == "a" and self.active:
            link = dict(attrs).get("href","")
            if link.startswith("https://"):
                self.links.append(link)
    def handle_data(self, data):
        (self.body if self.active else self.tail).append(data)
    def handle_endtag(self, tag):
        if tag == "p":
            self.active = False

def xpost(target):
    match = STATUS.fullmatch(target)
    if not match:
        raise ValueError("请给公开 X 帖子的 https://x.com/作者/status/数字 链接。")
    link = "https://x.com/{}/status/{}".format(*match.groups())
    params = urllib.parse.urlencode({"url": link, "omit_script":"1", "dnt":"true", "hide_thread":"true"})
    endpoint = "https://publish.x.com/oembed?" + params
    # Use only the published oEmbed service. Do not execute HTML or follow links in a post.
    req = urllib.request.Request(endpoint, headers={"Accept":"application/json"})
    with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(req,timeout=22) as res:
        data = json.loads(res.read(512000))
    actual = STATUS.fullmatch(data.get("url", ""))
    if not actual or actual[2] != match[2]:
        raise ValueError("X 返回的帖子编号无法核对。")
    doc = Post()
    doc.feed(data["html"])
    body = "".join(doc.body).strip()
    tail = "".join(doc.tail)
    found = re.search(r'[A-Z][a-z]+ [0-9]{1,2}, [0-9]{4}',tail)
    only_link = not re.sub(r'https?://\S+', '', body).strip()
    return {"ok":True, "source":"X oEmbed", "url":data["url"], "author":data.get("author_name"),
            "date_as_displayed":found.group(0) if found else None, "links":doc.links,
            "oembed_text":body, "access":"metadata_or_link_only" if only_link else "embedded_excerpt",
            "note":"仅限嵌入预览。外链、长文、媒体与回复未核实。"}

def reach(site, action, target, limit, lang):
    if site not in BACKENDS or action not in ("search","read","subtitle") or (action=="subtitle" and site!="youtube"):
        raise ValueError("此入口仅开放公开检索、详情与 YouTube 公开字幕。")
    if not target or target.startswith("-") or len(target)>500 or any(ord(c)<32 for c in target):
        raise ValueError("搜索词或目标格式错误。")
    if action!="search":
        if site=="bilibili" and not re.fullmatch(r"BV[A-Za-z0-9]{10}",target):
            raise ValueError("请使用 B 站 BV 号。")
        if site=="youtube" and not re.fullmatch(r"[a-zA-Z0-9_-]{11}",target):
            raise ValueError("请使用 YouTube 视频 ID。")
        if site=="github" and (not re.fullmatch(r"[\w.-]+/[\w.-]+(?:/(?:issues|pull)/\d+)?",target) or ".." in target):
            raise ValueError("请使用 GitHub 的 owner/repo 或 owner/repo/issues/编号。")
    bin_dir = RUNTIME/"venv/bin"
    exe = bin_dir/"agent-reach"
    if not exe.is_file():
        raise ValueError("未找到 MM 独立环境中的 Agent Reach。请用现有 GitHub 连接器或公开网页检索。")
    args = [str(exe),site,action,"--timeout","40","--backend",BACKENDS[site]]
    if action=="search":
        args.extend(["--limit",str(limit)])
    if action=="subtitle":
        args.extend(["--lang", lang])
    args.extend(["--",target])
    env = {"HOME":str(RUNTIME/"home"),"PATH":f"{bin_dir}:/usr/bin:/bin:/usr/sbin",
           "PYTHONNOUSERSITE":"1","PYTHONUTF8":"1","LANG":"en_US.UTF-8","NO_PROXY":"*","no_proxy":"*"}
    out = subprocess.run(args, capture_output=True, env=env, cwd=RUNTIME/"home",timeout=55,text=True)
    try:
        result = json.loads(out.stdout)
    except ValueError:
        raise ValueError(f"来源服务未返回可用数据，退出码 {out.returncode}。请回退到公开网页。") from None
    if not result.get("ok"):
        error=result.get("error") or {}
        if not isinstance(error,dict):
            error={"code":str(error),"message":result.get("message","")}
        message = {
            "PLATFORM_BLOCKED":"平台要求验证，停止本次请求，注明实际可见范围。",
            "NEED_LOGIN":"该内容需要登录，当前入口仅读公开数据。",
            "RATE_LIMITED":"平台暂时限流，请使用其他独立来源。",
        }.get(error.get("code"),str(error.get("message",""))[:220])
        return {"ok":False,"source":site,"error":error.get("code"),"message":message}
    return result

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("site",choices=[*BACKENDS,"x"])
    p.add_argument("action",choices=["read","search","subtitle"])
    p.add_argument("target")
    p.add_argument("--limit",type=int,choices=range(1,11),default=4)
    p.add_argument("--lang",choices=["en-orig,en","zh-Hans,zh","zh-Hant,zh","en-orig,en,zh-Hans,zh"],default="en-orig,en,zh-Hans,zh")
    a=p.parse_args()
    try:
        if a.site=="x" and a.action!="read":
            raise ValueError("本地 X 入口只读取指定公开链接。要发现新帖请先查公开网页索引。")
        result=xpost(a.target.strip()) if a.site=="x" else reach(a.site,a.action,a.target.strip(),a.limit,a.lang)
    except (ValueError, KeyError, OSError, subprocess.TimeoutExpired) as e:
        result={"ok":False,"source":a.site,"message":str(e)[:225]}
    result["checked_at"]=datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["ok"] else 1
if __name__=="__main__":
    sys.exit(main())
