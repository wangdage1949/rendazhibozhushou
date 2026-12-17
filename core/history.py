# -*- coding: utf-8 -*-
"""AI 对话历史：每次对话自动落盘，异常退出也不丢"""
from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

from .config import data_dir

MAX_KEEP = 200          # 最多保留多少条


def hist_dir() -> Path:
    d = data_dir() / "history"
    d.mkdir(parents=True, exist_ok=True)
    return d


def new_conv() -> dict:
    now = time.time()
    return {
        "id": uuid.uuid4().hex[:12],
        "title": "",
        "created": now,
        "updated": now,
        "skill": "copy",
        "provider": "",
        "model": "",
        "blocks": [],          # [[role, text], ...]
    }


def save(conv: dict) -> None:
    if not conv or not conv.get("blocks"):
        return
    conv["updated"] = time.time()
    if not conv.get("title"):
        for role, text in conv["blocks"]:
            if role == "user" and text.strip():
                conv["title"] = text.strip().replace("\n", " ")[:24]
                break
    try:
        p = hist_dir() / f"{conv['id']}.json"
        p.write_text(json.dumps(conv, ensure_ascii=False), encoding="utf-8")
        _prune()
    except Exception:
        pass


def load(cid: str) -> dict | None:
    p = hist_dir() / f"{cid}.json"
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return None


def delete(cid: str) -> None:
    try:
        (hist_dir() / f"{cid}.json").unlink(missing_ok=True)
    except Exception:
        pass


def list_all() -> list[dict]:
    """按更新时间倒序，返回摘要"""
    out = []
    for p in hist_dir().glob("*.json"):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        blocks = d.get("blocks") or []
        turns = sum(1 for r, _t in blocks if r == "assistant" and _t.strip())
        out.append({
            "id": d.get("id") or p.stem,
            "title": d.get("title") or "（未命名）",
            "updated": d.get("updated") or 0,
            "turns": turns,
            "chars": sum(len(t) for r, t in blocks if r == "assistant"),
        })
    out.sort(key=lambda x: x["updated"], reverse=True)
    return out


def latest() -> dict | None:
    items = list_all()
    return load(items[0]["id"]) if items else None


def _prune() -> None:
    files = sorted(hist_dir().glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)
    for p in files[MAX_KEEP:]:
        try:
            p.unlink()
        except Exception:
            pass


def fmt_time(ts: float) -> str:
    if not ts:
        return ""
    return time.strftime("%m-%d %H:%M", time.localtime(ts))
