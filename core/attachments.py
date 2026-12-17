# -*- coding: utf-8 -*-
"""附件解析：把客户上传的文件变成纯文本喂给模型"""
from __future__ import annotations

from pathlib import Path

MAX_CHARS = 24000          # 单个文件最多送入的字符数

TEXT_EXT = {".txt", ".md", ".markdown", ".csv", ".json", ".log", ".ini", ".yml", ".yaml",
            ".py", ".js", ".html", ".htm", ".xml", ".srt", ".ass"}
DOC_EXT = {".docx", ".pdf", ".pptx", ".xlsx", ".xlsm"}
IMAGE_EXT = {".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif"}

SUPPORTED = TEXT_EXT | DOC_EXT | IMAGE_EXT
FILTER = ("支持的文件 (*.txt *.md *.csv *.json *.docx *.pdf *.pptx *.xlsx *.png *.jpg);;"
          "所有文件 (*.*)")


def _read_text_file(p: Path) -> str:
    for enc in ("utf-8-sig", "utf-8", "gbk", "gb18030", "utf-16", "big5"):
        try:
            return p.read_text(encoding=enc)
        except Exception:
            continue
    return p.read_bytes().decode("utf-8", "ignore")


def _read_docx(p: Path) -> str:
    from docx import Document
    doc = Document(str(p))
    out = [para.text for para in doc.paragraphs if para.text.strip()]
    for tb in doc.tables:
        for row in tb.rows:
            cells = [c.text.strip() for c in row.cells]
            if any(cells):
                out.append(" | ".join(cells))
    return "\n".join(out)


def _read_pdf(p: Path) -> str:
    from pypdf import PdfReader
    reader = PdfReader(str(p))
    out = []
    for i, page in enumerate(reader.pages):
        try:
            t = page.extract_text() or ""
        except Exception:
            t = ""
        if t.strip():
            out.append(f"[第 {i + 1} 页]\n{t.strip()}")
    return "\n\n".join(out)


def _read_pptx(p: Path) -> str:
    from pptx import Presentation
    prs = Presentation(str(p))
    out = []
    for i, slide in enumerate(prs.slides, 1):
        texts = []
        for sh in slide.shapes:
            if sh.has_text_frame:
                t = sh.text_frame.text.strip()
                if t:
                    texts.append(t)
        if texts:
            out.append(f"[第 {i} 页]\n" + "\n".join(texts))
    return "\n\n".join(out)


def _read_xlsx(p: Path) -> str:
    from openpyxl import load_workbook
    wb = load_workbook(str(p), read_only=True, data_only=True)
    out = []
    for ws in wb.worksheets:
        rows = []
        for r in ws.iter_rows(values_only=True):
            cells = [str(c) for c in r if c is not None]
            if cells:
                rows.append(" | ".join(cells))
            if len(rows) > 400:
                rows.append("…（表格过长，已截断）")
                break
        if rows:
            out.append(f"[工作表 {ws.title}]\n" + "\n".join(rows))
    wb.close()
    return "\n\n".join(out)


def extract(path: str | Path) -> tuple[bool, str, str]:
    """返回 (是否成功, 正文, 说明)"""
    p = Path(path)
    if not p.exists():
        return False, "", "文件不存在"
    ext = p.suffix.lower()
    try:
        if ext in TEXT_EXT or ext == "":
            text = _read_text_file(p)
        elif ext == ".docx":
            text = _read_docx(p)
        elif ext == ".pdf":
            text = _read_pdf(p)
        elif ext == ".pptx":
            text = _read_pptx(p)
        elif ext in (".xlsx", ".xlsm"):
            text = _read_xlsx(p)
        elif ext in IMAGE_EXT:
            return False, "", "图片暂不支持直接解析，请把关键信息写成文字"
        else:
            return False, "", f"不支持的文件类型：{ext}"
    except Exception as e:
        return False, "", f"解析失败：{type(e).__name__} {e}"

    text = (text or "").strip()
    if not text:
        return False, "", "文件里没有提取到文字（可能是扫描件或空文件）"
    truncated = len(text) > MAX_CHARS
    if truncated:
        text = text[:MAX_CHARS] + "\n…（内容过长，已截断）"
    return True, text, f"{len(text)} 字" + ("（已截断）" if truncated else "")


class Attachment:
    def __init__(self, path: str, text: str, info: str):
        self.path = path
        self.text = text
        self.info = info

    @property
    def name(self) -> str:
        return Path(self.path).name

    def as_prompt(self) -> str:
        return f"【附件：{self.name}】\n{self.text}\n【附件结束】"
