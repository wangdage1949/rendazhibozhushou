# -*- coding: utf-8 -*-
"""GPU 枚举

客户机器上有几张显卡事先不知道，所以不做任何假设：
能查到几张就列几张，查不到就退化成「自动」。

用 nvidia-smi 而不是 torch：主程序（Qt 进程）没装 torch，
而变脸走 DirectML、变声走 CUDA，两边都需要同一份列表。
"""
from __future__ import annotations

import subprocess


def list_gpus() -> list[dict]:
    """返回 [{"index":0, "name":"RTX 3060 Ti", "vram":8.0}, ...]

    查不到就返回空列表，调用方按「单卡/自动」处理。
    """
    try:
        r = subprocess.run(
            ["nvidia-smi", "--query-gpu=index,name,memory.total",
             "--format=csv,noheader,nounits"],
            capture_output=True, text=True, timeout=8,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        if r.returncode != 0:
            return []
    except Exception:
        return []

    out: list[dict] = []
    for line in (r.stdout or "").strip().splitlines():
        parts = [p.strip() for p in line.split(",")]
        if len(parts) < 3:
            continue
        try:
            idx = int(parts[0])
        except ValueError:
            continue
        name = parts[1]
        try:
            vram = round(float(parts[2]) / 1024, 1)
        except ValueError:
            vram = 0.0
        out.append({"index": idx, "name": name, "vram": vram})
    return out


def gpu_label(g: dict) -> str:
    v = f"{g['vram']:.0f}G" if g.get("vram") else ""
    return f"GPU {g['index']} · {g['name']}" + (f"（{v}）" if v else "")


def default_index() -> int:
    gs = list_gpus()
    return gs[0]["index"] if gs else 0
