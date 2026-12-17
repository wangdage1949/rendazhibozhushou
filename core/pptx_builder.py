# -*- coding: utf-8 -*-
"""PPT 生成：模型出 JSON 大纲 → python-pptx 排版成 .pptx"""
from __future__ import annotations

import json
import re
import time
from pathlib import Path

from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_SHAPE
from pptx.util import Emu, Inches, Pt

from .config import data_dir

# ---------------- 主题 ----------------
C_BG = RGBColor(0x0B, 0x12, 0x20)
C_BG2 = RGBColor(0x11, 0x1B, 0x2E)
C_ACCENT = RGBColor(0x4D, 0x8D, 0xFF)
C_ACCENT2 = RGBColor(0x7C, 0x5C, 0xFF)
C_TITLE = RGBColor(0xFF, 0xFF, 0xFF)
C_BODY = RGBColor(0xC7, 0xD2, 0xE0)
C_MUTED = RGBColor(0x7C, 0x8A, 0xA0)

W = Inches(13.333)
H = Inches(7.5)


def ppt_dir() -> Path:
    d = data_dir() / "ppt"
    d.mkdir(parents=True, exist_ok=True)
    return d


# ---------------------------------------------------------------- 解析
def parse_outline(raw: str) -> dict:
    """从模型回复里抠出 JSON，容错处理"""
    if not raw:
        raise ValueError("模型没有返回内容")
    s = raw.strip()
    s = re.sub(r"^```(?:json)?\s*", "", s)
    s = re.sub(r"\s*```$", "", s)
    i, j = s.find("{"), s.rfind("}")
    if i < 0 or j <= i:
        raise ValueError("回复里没有找到 JSON 大纲")
    body = s[i:j + 1]
    for attempt in (body, re.sub(r",(\s*[}\]])", r"\1", body)):
        try:
            data = json.loads(attempt)
            if isinstance(data, dict) and data.get("slides"):
                return _normalize(data)
        except Exception:
            continue
    raise ValueError("JSON 解析失败，请重试一次")


def _normalize(d: dict) -> dict:
    slides = []
    for s in d.get("slides", [])[:40]:
        if not isinstance(s, dict):
            continue
        title = str(s.get("title") or "").strip() or "未命名"
        bullets = s.get("bullets") or s.get("points") or []
        if isinstance(bullets, str):
            bullets = [bullets]
        bullets = [str(b).strip() for b in bullets if str(b).strip()][:6]
        slides.append({
            "title": title,
            "bullets": bullets,
            "notes": str(s.get("notes") or "").strip(),
        })
    if not slides:
        raise ValueError("大纲里没有有效页面")
    return {
        "title": str(d.get("title") or "演示文稿").strip(),
        "subtitle": str(d.get("subtitle") or "").strip(),
        "slides": slides,
    }


# ---------------------------------------------------------------- 排版
def _fill_bg(slide, color=C_BG):
    shp = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, 0, 0, W, H)
    shp.fill.solid()
    shp.fill.fore_color.rgb = color
    shp.line.fill.background()
    shp.shadow.inherit = False
    return shp


def _text(slide, x, y, w, h, text, size=18, color=C_BODY, bold=False,
          align=None, font="Microsoft YaHei", line_spacing=1.35):
    box = slide.shapes.add_textbox(x, y, w, h)
    tf = box.text_frame
    tf.word_wrap = True
    tf.margin_left = 0
    tf.margin_right = 0
    tf.margin_top = 0
    tf.margin_bottom = 0
    lines = str(text).split("\n")
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.text = ln
        p.line_spacing = line_spacing
        if align is not None:
            p.alignment = align
        for run in p.runs:
            run.font.size = Pt(size)
            run.font.bold = bold
            run.font.color.rgb = color
            run.font.name = font
    return box


def _rect(slide, x, y, w, h, color, radius=None):
    shape_type = MSO_SHAPE.ROUNDED_RECTANGLE if radius else MSO_SHAPE.RECTANGLE
    shp = slide.shapes.add_shape(shape_type, x, y, w, h)
    shp.fill.solid()
    shp.fill.fore_color.rgb = color
    shp.line.fill.background()
    shp.shadow.inherit = False
    if radius:
        try:
            shp.adjustments[0] = radius
        except Exception:
            pass
    return shp


def build(outline: dict, out_path: Path | None = None) -> Path:
    prs = Presentation()
    prs.slide_width = W
    prs.slide_height = H
    blank = prs.slide_layouts[6]

    # ---------- 封面 ----------
    s = prs.slides.add_slide(blank)
    _fill_bg(s, C_BG)
    _rect(s, 0, 0, W, Emu(int(Inches(0.16))), C_ACCENT)
    _rect(s, Inches(0.9), Inches(2.35), Inches(0.9), Inches(0.09), C_ACCENT)
    _text(s, Inches(0.9), Inches(2.62), Inches(11.5), Inches(1.6),
          outline["title"], size=44, color=C_TITLE, bold=True, line_spacing=1.15)
    if outline.get("subtitle"):
        _text(s, Inches(0.92), Inches(4.28), Inches(11.2), Inches(1.0),
              outline["subtitle"], size=20, color=C_ACCENT)
    _text(s, Inches(0.92), Inches(6.55), Inches(11.2), Inches(0.4),
          "仁达直播配音助手 · 自动生成", size=12, color=C_MUTED)

    # ---------- 内容页 ----------
    total = len(outline["slides"])
    for idx, item in enumerate(outline["slides"], 1):
        s = prs.slides.add_slide(blank)
        _fill_bg(s, C_BG2)
        # 左侧强调条
        _rect(s, Inches(0.72), Inches(0.78), Inches(0.09), Inches(0.62), C_ACCENT)
        _text(s, Inches(0.98), Inches(0.72), Inches(10.6), Inches(0.8),
              item["title"], size=30, color=C_TITLE, bold=True)
        # 顶部细线
        _rect(s, Inches(0.72), Inches(1.62), Inches(11.9), Emu(9525), C_MUTED)

        y = Inches(2.05)
        for b in item["bullets"]:
            _rect(s, Inches(1.02), Emu(int(y) + Inches(0.11)), Inches(0.13), Inches(0.13),
                  C_ACCENT, radius=0.5)
            _text(s, Inches(1.38), y, Inches(10.9), Inches(0.8), b,
                  size=18, color=C_BODY)
            y = Emu(int(y) + Inches(0.86))

        _text(s, Inches(11.2), Inches(6.85), Inches(1.4), Inches(0.35),
              f"{idx} / {total}", size=11, color=C_MUTED)
        if item.get("notes"):
            s.notes_slide.notes_text_frame.text = item["notes"]

    # ---------- 结尾 ----------
    s = prs.slides.add_slide(blank)
    _fill_bg(s, C_BG)
    _text(s, Inches(0.9), Inches(3.1), Inches(11.5), Inches(1.0),
          "谢谢观看", size=40, color=C_TITLE, bold=True)
    _text(s, Inches(0.92), Inches(4.15), Inches(11.5), Inches(0.6),
          outline.get("subtitle") or outline["title"], size=16, color=C_ACCENT)

    out = out_path or (ppt_dir() / f"{_safe_name(outline['title'])}_{time.strftime('%Y%m%d_%H%M%S')}.pptx")
    out.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(out))
    return out


def _safe_name(s: str) -> str:
    bad = '\\/:*?"<>|\r\n\t'
    out = "".join(c for c in s if c not in bad).strip()
    return (out[:40] or "演示文稿")


# ---------------------------------------------------------------- 用模型生成
def generate_outline(provider: str, model: str, source_text: str) -> dict:
    from .llm import chat
    from .prompts import PPT_SKILL

    src = source_text.strip()
    if len(src) > 12000:
        src = src[:12000] + "\n…（内容过长，已截断）"
    pages = max(12, min(40, len(src) // 220))
    messages = [
        {"role": "system", "content": PPT_SKILL},
        {"role": "user", "content":
            f"请把下面这份内容整理成 PPT 大纲，**大约 {pages} 页**"
            f"（原文 {len(src)} 字，页数要够，不要压缩）：\n\n" + src},
    ]
    raw = chat(provider, model, messages, temperature=0.4, max_tokens=8000)
    return parse_outline(raw)


def make_ppt(provider: str, model: str, source_text: str) -> tuple[Path, dict]:
    outline = generate_outline(provider, model, source_text)
    return build(outline), outline
