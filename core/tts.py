# -*- coding: utf-8 -*-
"""语音合成：Edge-TTS 内置音色 + 克隆音色统一入口"""
from __future__ import annotations

import asyncio
import re
import time
from pathlib import Path

from .config import cache_dir
from .voices import get_voice

# ---------------------------------------------------------------- 文本切分

_SENT_END = "。！？!?…；;\n"
_SOFT_END = "，,、：:）)】」』"


def split_text(text: str, max_chars: int = 260) -> list[str]:
    """按句切成适合朗读的分段，便于长文快速开播与分段进度显示"""
    text = (text or "").strip()
    if not text:
        return []

    chunks: list[str] = []
    buf = ""
    for ch in text:
        buf += ch
        if ch in _SENT_END:
            if buf.strip():
                chunks.append(buf.strip())
            buf = ""
        elif len(buf) >= max_chars and ch in _SOFT_END:
            if buf.strip():
                chunks.append(buf.strip())
            buf = ""
        elif len(buf) >= max_chars * 2:
            if buf.strip():
                chunks.append(buf.strip())
            buf = ""

    if buf.strip():
        chunks.append(buf.strip())

    # 合并过短的片段，避免碎句影响停顿；同时控制每段长度，兼顾开播速度
    merged: list[str] = []
    for c in chunks:
        if merged and len(merged[-1]) < 140 and len(merged[-1]) + len(c) <= max_chars:
            merged[-1] = merged[-1] + c
        else:
            merged.append(c)
    return merged


def split_natural(text: str, max_chars: int = 480,
                  min_chars: int = 120) -> list[tuple[str, str]]:
    """自然模式：按段落切，段内整段交给 TTS。

    神经 TTS 在长上下文里会做句间语调衔接（上一句的尾音会影响下一句的起音），
    切成短句逐句合成，每句都是「从零起手」的平调 —— 这就是配音听起来没感情的主因。

    这里只按段落/空行切，段内标点原样保留，句间停顿和语气起伏交给 TTS 自己处理，
    段与段之间才用程序插入的停顿（那是真的该停）。
    """
    text = (text or "").strip()
    if not text:
        return []

    paras = re.split(r"\n\s*\n", text)
    out: list[tuple[str, str]] = []
    for p in paras:
        p = p.strip()
        if not p:
            continue
        # 单段内的软换行保留（TTS 会当停顿处理），但别留一堆空行
        p = re.sub(r"\n{2,}", "\n", p)
        # 只有整段太长才按句号切，避免单次请求过大
        while len(p) > max_chars:
            cut = p.rfind("。", 0, max_chars)
            if cut < max_chars * 0.55:
                cut = max_chars - 1
            out.append((p[:cut + 1].strip(), "period"))
            p = p[cut + 1:].lstrip()
        if p.strip():
            out.append((p, "para"))

    # 极短的段（一行标题、一句口号）并到相邻段，避免频繁重启韵律
    merged: list[tuple[str, str]] = []
    for s, k in out:
        if (merged and len(s) < min_chars
                and len(merged[-1][0]) + len(s) + 1 <= max_chars):
            merged[-1] = (merged[-1][0] + "\n" + s, k)
        else:
            merged.append((s, k))
    return merged


# 标点 → 停顿秒数（可乘强度系数）
PAUSE = {
    "comma": 0.28,      # 逗号、顿号
    "colon": 0.42,      # 冒号
    "semi": 0.50,       # 分号
    "period": 0.65,     # 句号
    "exclam": 0.70,     # 感叹号
    "question": 0.75,   # 问号（问完通常等回答，稍长）
    "newline": 0.90,    # 单个换行
    "ellipsis": 1.10,   # 省略号、破折号
    "para": 1.35,       # 空行（段落之间）
}
DEFAULT_PAUSE = 0.6


def split_text_ex(text: str, max_chars: int = 260,
                  comma_min: int = 26) -> list[tuple[str, str]]:
    """按标点切分，并标出这句结尾该停多久

    停顿类型：comma / colon / semi / period / exclam / question /
              newline / ellipsis / para
    逗号和顿号只在「已经攒够 comma_min 个字」时才切，避免「今天，」这种碎片。
    """
    text = (text or "").strip()
    if not text:
        return []

    out: list[tuple[str, str]] = []

    def push(s: str, kind: str) -> None:
        s = s.strip()
        if s:
            out.append((s, kind))

    paras = re.split(r"\n\s*\n", text)
    for pi, para in enumerate(paras):
        para = para.strip()
        if not para:
            continue
        para = re.sub(r"[…]{2,}", "…", para)
        para = re.sub(r"[—]{2,}", "—", para)
        buf = ""
        for ch in para:
            buf += ch
            if ch == "。":
                push(buf, "period")
                buf = ""
            elif ch in "！!":
                push(buf, "exclam")
                buf = ""
            elif ch in "？?":
                push(buf, "question")
                buf = ""
            elif ch in "…—":
                if buf[:-1].endswith(ch):
                    continue
                push(buf, "ellipsis")
                buf = ""
            elif ch in "；;":
                push(buf, "semi")
                buf = ""
            elif ch in "：:":
                push(buf, "colon")
                buf = ""
            elif ch == "\n":
                push(buf, "newline")
                buf = ""
            elif ch in "，,、":
                if len(buf) >= comma_min:
                    push(buf, "comma")
                    buf = ""
        push(buf, "period")
        if pi < len(paras) - 1 and out:
            out[-1] = (out[-1][0], "para")

    # 过长的段再按字数硬切
    refined: list[tuple[str, str]] = []
    for s_, kind in out:
        while len(s_) > max_chars:
            refined.append((s_[:max_chars], "comma"))
            s_ = s_[max_chars:]
        if s_.strip():
            refined.append((s_, kind))

    # 把「极短的碎片」并到前一段，避免"好。"单独成段
    merged: list[tuple[str, str]] = []
    for s_, kind in refined:
        if (merged and len(s_) <= 6
                and merged[-1][1] in ("comma", "colon", "semi")
                and len(merged[-1][0]) + len(s_) <= max_chars):
            merged[-1] = (merged[-1][0] + s_, kind)
        else:
            merged.append((s_, kind))
    return merged


def rechunk(segments: list[tuple[str, str]], max_chars: int = 220
            ) -> list[tuple[str, str]]:
    """把切碎的段重新合并成大块。

    克隆音色每句都单独请求一次，音色和情绪会在句间跳，听起来很假。
    合并成 200 字左右的大块后，韵律由服务商自己处理，连贯得多。
    合并时保留原文标点，服务商自己会在逗号句号处停顿。
    """
    out: list[tuple[str, str]] = []
    for s, k in segments:
        if out and len(out[-1][0]) + len(s) <= max_chars:
            out[-1] = (out[-1][0] + s, k)
        else:
            out.append((s, k))
    return out


def pauses_for(segments: list[tuple[str, str]], factor: float = 1.0) -> list[float]:
    """把 (文本, 类型) 列表换算成每段之后的停顿时长"""
    f = max(0.2, min(3.0, float(factor or 1.0)))
    return [max(0.05, PAUSE.get(k, DEFAULT_PAUSE) * f) for _t, k in segments]


def clean_for_tts(text: str) -> str:
    """去掉 markdown 标记、表情等朗读时会被念出来的字符"""
    t = text or ""
    t = re.sub(r"[#*`>]+", "", t)
    t = re.sub(r"^\s*[-–—]\s*", "", t, flags=re.M)
    t = re.sub(r"\[(.*?)\]\(.*?\)", r"\1", t)
    t = re.sub(r"[\U0001F300-\U0001FAFF\u2600-\u27BF\uFE0F]", "", t)
    t = re.sub(r"\n{3,}", "\n\n", t)
    return t.strip()


def new_audio_path(tag: str = "tts", ext: str = "mp3") -> Path:
    """并发合成时必须保证文件名唯一，否则两个线程会抢同一个文件"""
    import uuid
    return cache_dir() / f"{tag}_{time.strftime('%Y%m%d_%H%M%S')}_{uuid.uuid4().hex[:8]}.{ext}"


# ---------------------------------------------------------------- Edge-TTS

def _norm_rate(v) -> str:
    """接受 0 / -5 / '+10%' 等，统一成 '+0%' 形式"""
    if isinstance(v, str):
        s = v.strip()
        if s.endswith("%"):
            return s if s[0] in "+-" else "+" + s
        try:
            v = int(float(s))
        except Exception:
            return "+0%"
    try:
        v = int(v)
    except Exception:
        v = 0
    return f"{v:+d}%"


def _norm_pitch(v) -> str:
    if isinstance(v, str):
        s = v.strip()
        if s.lower().endswith("hz"):
            return s if s[0] in "+-" else "+" + s
        try:
            v = int(float(s))
        except Exception:
            return "+0Hz"
    try:
        v = int(v)
    except Exception:
        v = 0
    return f"{v:+d}Hz"


async def _edge_save(text: str, voice: str, out: Path, rate, pitch, volume) -> None:
    import edge_tts

    comm = edge_tts.Communicate(
        text, voice, rate=_norm_rate(rate), pitch=_norm_pitch(pitch), volume=_norm_rate(volume)
    )
    await comm.save(str(out))


def synth_edge(text: str, voice_key: str, out: Path | None = None,
               rate=None, pitch=None, volume=None) -> Path:
    """用内置音色合成，返回音频文件路径"""
    v = get_voice(voice_key)
    out = out or new_audio_path("edge")
    out.parent.mkdir(parents=True, exist_ok=True)
    text = (text or "").strip()
    if not text:
        raise ValueError("文本为空")
    asyncio.run(_edge_save(
        text, v["voice"], out,
        v["rate"] if rate is None else rate,
        v["pitch"] if pitch is None else pitch,
        0 if volume is None else volume,
    ))
    if not out.exists() or out.stat().st_size < 512:
        raise RuntimeError("合成失败：未生成有效音频，请检查网络")
    return out


# ---------------------------------------------------------------- 统一入口

def synthesize(text: str, voice_key: str, rate=None, pitch=None,
               speed: float | None = None) -> Path:
    """voice_key 以 'clone:' 开头时走克隆音色，否则走内置音色

    rate   内置音色的语速百分比（如 +20）
    speed  克隆音色的语速倍率（1.0 正常，1.2 快 20%）
    """
    if voice_key.startswith("clone:"):
        from .clone import synth_clone
        spd = speed
        if spd is None and rate:
            # 克隆音色没有 rate 参数，把语速百分比换算成倍率
            spd = max(0.5, min(2.0, 1.0 + float(rate) / 100.0))
        return synth_clone(text, voice_key[6:], speed=spd)
    return synth_edge(text, voice_key, rate=rate, pitch=pitch)
