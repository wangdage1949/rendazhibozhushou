# -*- coding: utf-8 -*-
"""双人/多人对话脚本：解析、校验、配音准备"""
from __future__ import annotations

import re

# 【A】xxx   [A]xxx   （A）xxx   A：xxx
_PAT_BRACKET = re.compile(
    r"^\s*[【\[（(]\s*([^】\]）)]{1,10})\s*[】\]）)]\s*[:：]?\s*(.*)$")
# A：xxx   甲：xxx
_PAT_COLON = re.compile(r"^\s*([^\s:：]{1,8})\s*[:：]\s*(.*)$")

# 模型爱加的收尾语，直接丢掉
_CLOSING = re.compile(
    r"^[（(]?\s*(以上|完|全文完|结束|终|希望对\S*有帮助|如需\S*请\S*)\s*[)）]?[。.!！]?$")

# 这些词当角色名更可信
_KNOWN = {"a", "b", "c", "d", "甲", "乙", "丙", "丁", "旁白", "主持人",
          "主播", "观众", "嘉宾", "记者", "提问", "回答", "问", "答"}

MAX_SPEAKERS = 8


def _clean_name(n: str) -> str:
    return n.strip().strip("【】[]（）()：: 　")


def parse_script(text: str) -> tuple[list[dict], list[str]]:
    """返回 (turns, speakers)

    turns: [{"speaker": "A", "text": "..."}]
    speakers: 按出场顺序去重
    """
    text = (text or "").replace("\r\n", "\n").replace("\r", "\n")
    lines = [ln.strip() for ln in text.split("\n")]
    # 去掉模型可能带的 markdown 代码块与强调符号
    lines = [ln for ln in lines if ln and not ln.startswith("```")]
    lines = [ln.replace("**", "").replace("`", "") for ln in lines]
    lines = [ln for ln in lines if ln and not _CLOSING.match(ln)]

    # ---- 第一轮：方括号格式 ----
    turns: list[dict] = []
    for ln in lines:
        m = _PAT_BRACKET.match(ln)
        if m:
            name = _clean_name(m.group(1))
            body = m.group(2).strip()
            if body:
                turns.append({"speaker": name, "text": body})
            continue
        if turns:
            # 续行并入上一句
            turns[-1]["text"] += " " + ln

    if turns:
        return _finalize(turns)

    # ---- 第二轮：冒号格式（需要足够可信）----
    cand: list[tuple[str, str]] = []
    for ln in lines:
        m = _PAT_COLON.match(ln)
        if m:
            name = _clean_name(m.group(1))
            body = m.group(2).strip()
            if name and body and len(name) <= 6 and not any(c.isdigit() for c in name):
                cand.append((name, body))
                continue
        if cand:
            cand[-1] = (cand[-1][0], cand[-1][1] + " " + ln)

    if len(cand) >= 2:
        names = []
        for n, _ in cand:
            if n not in names:
                names.append(n)
        # 角色名要反复出现，或者是 A/B/甲/乙 这类常见写法
        repeated = all(sum(1 for n2, _ in cand if n2 == n) >= 2 for n in names)
        familiar = all(n.lower() in _KNOWN for n in names)
        if len(names) >= 2 and (repeated or familiar):
            return _finalize([{"speaker": n, "text": t} for n, t in cand])

    # ---- 兜底：整段当一个人说 ----
    body = " ".join(lines)
    return ([{"speaker": "A", "text": body}] if body else []), (["A"] if body else [])


def _finalize(turns: list[dict]) -> tuple[list[dict], list[str]]:
    speakers: list[str] = []
    for t in turns:
        if t["speaker"] not in speakers:
            speakers.append(t["speaker"])
    if len(speakers) > MAX_SPEAKERS:
        keep = speakers[:MAX_SPEAKERS]
        merged: list[dict] = []
        for t in turns:
            sp = t["speaker"] if t["speaker"] in keep else keep[-1]
            merged.append({"speaker": sp, "text": t["text"]})
        turns, speakers = merged, keep
    for t in turns:
        t["text"] = re.sub(r"\s{2,}", " ", t["text"]).strip()
    return turns, speakers


def total_chars(turns: list[dict]) -> int:
    return sum(len(t["text"]) for t in turns)


def to_plain(turns: list[dict]) -> str:
    return "\n".join(f"【{t['speaker']}】{t['text']}" for t in turns)


def speaker_counts(turns: list[dict]) -> dict[str, int]:
    sp: dict[str, int] = {}
    for t in turns:
        sp[t["speaker"]] = sp.get(t["speaker"], 0) + 1
    return sp


def stats(turns: list[dict]) -> str:
    if not turns:
        return "没有解析到对话"
    return f"{len(turns)} 句 · {total_chars(turns)} 字"
