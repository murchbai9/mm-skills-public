"""Read local DOCX and PDF text only. Never follow links or run embedded content."""
from pathlib import Path
from zipfile import ZipFile

from defusedxml import ElementTree
from pypdf import PdfReader

MAX_FILE = 64 * 1024 * 1024
MAX_XML = 16 * 1024 * 1024
MAX_PAGES = 500


def _docx(stream, result):
    with ZipFile(stream) as archive:
        member = archive.getinfo("word/document.xml")
        if member.file_size > MAX_XML:
            raise ValueError("DOCX 正文过大")
        root = ElementTree.fromstring(archive.read(member), forbid_dtd=True)
    parts, text = [], []
    images = result["images"]

    def walk(node):
        tag = node.tag.rsplit("}", 1)[-1]
        if tag in {"del", "moveFrom", "Fallback"}:
            return
        if tag in {"blip", "imagedata"}:
            images.append(f"图 {len(images) + 1}")
            parts.append(f"[{images[-1]}]")
        elif tag == "t":
            text.append(node.text or "")
            parts.append(node.text or "")
        elif tag in {"br", "cr", "tab"}:
            parts.append("\t" if tag == "tab" else "\n")
        else:
            for child in node:
                walk(child)
            if tag == "p":
                parts.append("\n\n")

    walk(root)
    if images:
        result["warnings"].append("DOCX 图片仅按位置标记，未识别图中文字。")
    body = "".join(parts).strip()
    if any(t.strip() for t in text):
        result.update(body=body, status="body_available")
    else:
        result["warnings"].append("未提取到 DOCX 正文文字，可能为空白或纯图片。")


def _pdf(stream, result):
    reader = PdfReader(stream)
    if reader.is_encrypted:
        result["warnings"].append("PDF 已加密，请提供可直接阅读的文件。")
        return
    count = len(reader.pages)
    if count > MAX_PAGES:
        result["warnings"].append(f"PDF 共 {count} 页，超过 {MAX_PAGES} 页的读取上限，请分段提供。")
        return
    pages, missing = [], []
    for num in range(1, count + 1):
        try:
            text = (reader.pages[num - 1].extract_text() or "").strip()
        except Exception:
            text = ""
        if not text:
            missing.append(str(num))
        pages.append(f"[第 {num} 页]\n{text or '（未提取到文字）'}")
    if not count or count == len(missing):
        result["warnings"].append("PDF 未提取到可读文字，可能是扫描件、空白页或不支持的编码。未执行 OCR。")
        return
    result.update(body="\n\n".join(pages), status="preview_only" if missing else "body_available")
    result["warnings"].append("仅读取 PDF 文字层，未识别图片，分栏和阅读顺序需核对。")
    if missing:
        result["warnings"].append("以下页未提取到文字，可能为空白或扫描页：" + "、".join(missing))


def read_doc(path):
    path = Path(path)
    kind = path.suffix.lower()
    fmt = {".docx": "Word 文档", ".pdf": "PDF 文档"}.get(kind)
    result = dict(source="本地" + (fmt or "文件"), url="", title=path.stem, author="", date="",
                  body="", images=[], warnings=[], status="not_available")
    try:
        if not fmt:
            result["warnings"].append("文档模块仅支持 DOCX 和 PDF。")
        elif not path.is_file() or not 0 < path.stat().st_size <= MAX_FILE:
            result["warnings"].append("文件不存在、为空或超过 64 MiB。")
        else:
            with path.open("rb") as stream:
                (_docx if kind == ".docx" else _pdf)(stream, result)
    except Exception as exc:
        result["warnings"].append(f"未能读取文档，请检查格式、权限或大小限制（{type(exc).__name__}）。")
    if result["body"]:
        result["warnings"].append("标题取自文件名。仅核对本地副本，网页全文及原始署名、发布时间未确认。")
    return result
