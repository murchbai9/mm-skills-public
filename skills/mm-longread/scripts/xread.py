"""MM 只读 X 文章阅读器。仅显式授权后向官方接口请求一篇帖子。"""
import http.client
import json
import os
import re
import urllib.error
import urllib.parse
import urllib.request

_ID = re.compile(r"[1-9][0-9]{0,19}")
_STATUS = re.compile(
    r"https://(?:(?:www|mobile)\.)?(?:x|twitter)\.com/"
    r"(?:[a-z0-9_]{1,15}|i/web)/status/([1-9][0-9]{0,19})"
    r"(?:/(?:photo|video)/[1-9][0-9]?)?/?(?:[?#][^\s]*)?", re.I | re.ASCII
)
_LIMIT = 4 * 1024 * 1024


def _blank(post_id=""):
    return {"source":"X", "url":f"https://x.com/i/web/status/{post_id}" if post_id else "",
            "title":"", "author":"", "date":"", "body":"", "images":[],
            "warnings":[], "status":"not_available"}


def _error(reason, post_id=""):
    result = _blank(post_id)
    result["warnings"].append(reason)
    return result


def _text(value):
    return value.strip() if isinstance(value, str) else ""


def _obj(v):
    return v if isinstance(v, dict) else {}


def _items(v):
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _only_links(value):
    return not re.sub(r"https?://\S+", "", value, flags=re.I).strip()


def _blocks(article):
    state = _obj(article.get("content_state"))
    return "\n\n".join(t for b in _items(state.get("blocks")) if (t := _text(b.get("text"))))


def parse_x(payload, expected_id=None):
    """Parse the official post lookup JSON offline. Presence of text is not proof of completeness."""
    root = _obj(payload)
    data = _obj(root.get("data"))
    post_id = str(data.get("id", ""))
    if not data or not _ID.fullmatch(post_id):
        return _error("X 没有返回可核实的帖子。请确认提供的是发布帖链接，且内容可见。")
    if expected_id is not None and str(expected_id) != post_id:
        return _error("返回的帖子编号与请求不符，已舍弃结果。")
    result = _blank(post_id)
    warnings = result["warnings"]
    if root.get("errors") or root.get("error"):
        return _error("X 在响应中报告了错误，无法核实内容完整性。", post_id)
    result["date"] = _text(data.get("created_at"))
    author_id = str(data.get("author_id") or "")
    for user in _items(_obj(root.get("includes")).get("users")):
        if author_id and str(user.get("id")) == author_id:
            handle = _text(user.get("username"))
            result["author"] = _text(user.get("name")) or ("@" + handle if handle else "")
            if re.fullmatch("[A-Za-z0-9_]{1,15}", handle):
                result["url"] = f"https://x.com/{handle}/status/{post_id}"
            break

    article = _obj(data.get("article"))
    note = _obj(data.get("note_post")) or _obj(data.get("note_tweet"))
    title = data.get("article_title")
    result["title"] = (_text(article.get("title")) or _text(title)
                       or _text(_obj(title).get("title")) or _text(_obj(title).get("text")))
    short = _text(data.get("text"))
    preview = _text(article.get("preview_text"))
    body = ""
    if data.get("article") is not None or data.get("article_title") is not None:
        result["source"] = "X Article"
        body = _text(article.get("plain_text")) or _blocks(article) or _text(article.get("text"))
        if body:
            warnings.append("已提取文章文本。配图、排版和嵌入内容未逐项核对。")
    elif data.get("note_post") is not None or data.get("note_tweet") is not None:
        result["source"] = "X 长帖"
        body = _text(note.get("text"))
    else:
        result["source"] = "X 帖子"
        body = short
        if body.endswith(("…", "...")) or data.get("truncated"):
            body = ""
    if body and not _only_links(body):
        result.update(body=body, status="body_available")
    elif preview or short or body or result["title"]:
        result.update(body=preview or short or body, status="preview_only")
        warnings.append("仅有标题、摘要或跳转链接，未取得长文正文。")
    else:
        warnings.append("此帖没有可提取的正文。")
    return result


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def read_x(url, allow_paid=False):
    """One post lookup, with no user/media expansions, retries or redirects."""
    match = _STATUS.fullmatch(_text(url))
    if not match:
        return _error("请提供 https://x.com/作者/status/数字 格式的发布帖链接。独立文章编号不等同于帖子编号。")
    post_id = match[1]
    if allow_paid is not True:
        return _error("未授权本次按量计费的 X API 查询，未发起请求。", post_id)
    token = os.environ.get("X_APP_BEARER_TOKEN", "")
    if not re.fullmatch(r"[!-~]+", token):
        return _error("本地未正确配置 X 应用只读令牌，请勿在聊天中发送密钥。", post_id)
    query = urllib.parse.urlencode({"post.fields":"article,article_title,note_post,text,created_at"})
    try:
        req = urllib.request.Request(f"https://api.x.com/2/tweets/{post_id}?{query}",
                                     headers={"Accept":"application/json"})
        req.add_unredirected_header("Authorization", "Bearer " + token)
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
        with opener.open(req, timeout=22) as response:
            if response.status != 200:
                return _error("X 返回了非预期状态，未重试。", post_id)
            raw = response.read(_LIMIT + 1)
        if len(raw) > _LIMIT:
            return _error("响应超过大小限制，未将截断内容当作正文。", post_id)
        payload = json.loads(raw)
        result = parse_x(payload, expected_id=post_id)
        if token in json.dumps(result, ensure_ascii=False):
            return _error("响应包含敏感字段，已舍弃。")
        return result
    except urllib.error.HTTPError as exc:
        message = {400:"请求字段或帖子编号不受支持。", 401:"应用授权未通过。",
                   402:"X 接口额度不足。", 403:"应用无权限访问该内容。",
                   404:"未找到此帖。", 429:"已达到请求频率限制。"}.get(exc.code,"请求失败或被重定向。")
        return _error("X 接口" + message + "未自动重试。", post_id)
    except (OSError, ValueError, RecursionError, http.client.HTTPException):
        return _error("X 接口暂时不可达或响应格式异常，未自动重试。", post_id)
