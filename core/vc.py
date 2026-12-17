# -*- coding: utf-8 -*-
"""精细模型（训练出来的音色）在配音流程里的接入点。

为什么是两段式
--------------
精细模型是「变声（VC）」模型，只能把一段声音换成另一种音色，不能把文字念出来。
所以流程是：先用一个中性底音做 TTS → 再用精细模型把这段声音转成目标音色。

用法
----
配音页的音色下拉里会出现 `vc:<模型名>` 这种 key。遇到它：
    1. 用 BASE_VOICE 合成
    2. 把合成结果批量丢给引擎（一次进程，模型只加载一次）
    3. 用转换后的文件继续后面的合并/播放
"""
from __future__ import annotations

import json
import subprocess
import tempfile
from pathlib import Path

from core.config import CFG, app_dir, data_dir

VC_PREFIX = "vc:"
# 底音：只负责把字念清楚，音色会被后面的变声完全覆盖
BASE_VOICE = "xiaoxiao_warm"


# ---------------------------------------------------------------- 引擎定位
def rvc_dir() -> Path | None:
    """定位 RVC(Applio) 引擎目录（含 rvc_worker.py 和独立 .venv）。"""
    cands: list[Path] = []
    saved = CFG.get("vc.rvc_dir")
    if saved:
        cands.append(Path(saved))
    cands += [
        app_dir() / "rvc_applio",
        app_dir().parent / "rvc_applio",
        data_dir() / "rvc_applio",
    ]
    try:
        base = app_dir()
        for _ in range(4):
            cands.append(base / "rvc_applio")
            for sub in ("02_AI引擎_实时变声变脸", "AI引擎", "engine"):
                cands.append(base / sub / "rvc_applio")
            if base.parent == base:
                break
            base = base.parent
    except Exception:
        pass
    cands.append(Path("E:/直播配音助手/rvc_applio"))
    for c in cands:
        try:
            if (c / "rvc_worker.py").is_file() and \
               (c / ".venv" / "Scripts" / "python.exe").is_file():
                return c
        except Exception:
            continue
    return None


def list_rvc_models() -> list[dict]:
    """已训练好的 RVC 模型（rvc_applio/logs/<名字>/*.pth）。

    同一目录里会有很多中间 epoch 的存档（xxx_10e_410s.pth …），
    优先选跟目录同名的最终模型；没有就选最新修改的那个。
    训练过程的 G_/D_ 检查点必须排除。
    """
    root = rvc_dir()
    if root is None:
        return []
    logs = root / "logs"
    if not logs.exists():
        return []
    out: list[dict] = []
    for d in sorted(logs.iterdir()):
        if not d.is_dir():
            continue
        pths = [p for p in d.glob("*.pth")
                if not p.name.startswith(("G_", "D_"))]
        if not pths:
            continue
        best = None
        for p in pths:
            if p.stem == d.name:
                best = p
                break
        if best is None:
            best = max(pths, key=lambda p: p.stat().st_mtime)
        idx = ""
        for cand in d.glob("*.index"):
            if "added" in cand.name:
                idx = str(cand)
                break
        try:
            size_mb = round(best.stat().st_size / 1024 / 1024)
        except Exception:
            size_mb = 0
        out.append({
            "name": best.stem,
            "model": str(best),
            "index": idx,
            "size_mb": size_mb,
        })
    return out


def engine_dir() -> Path | None:
    cands: list[Path] = []
    saved = CFG.get("vc.engine_dir")
    if saved:
        cands.append(Path(saved))
    cands += [
        app_dir() / "realtime_vc",
        app_dir().parent / "realtime_vc",
        data_dir() / "realtime_vc",
    ]
    # 交付包布局：exe 在 01_主程序_双击即用\仁达直播配音助手\，
    # 引擎在 02_AI引擎_实时变声变脸\realtime_vc\。
    # 客户解压的层级不可控（可能多套一层文件夹），所以从 exe 目录
    # 向上找 4 层，每一层都看看有没有 realtime_vc（含子目录里的）。
    try:
        base = app_dir()
        for _ in range(4):
            cands.append(base / "realtime_vc")
            for sub in ("02_AI引擎_实时变声变脸", "AI引擎", "engine"):
                cands.append(base / sub / "realtime_vc")
            if base.parent == base:
                break
            base = base.parent
    except Exception:
        pass
    cands.append(Path("E:/直播配音助手/realtime_vc"))
    for c in cands:
        try:
            if (c / "vc_worker.py").is_file() and \
               (c / ".venv" / "Scripts" / "python.exe").is_file():
                return c
        except Exception:
            continue
    return None


# ---------------------------------------------------------------- 模型列表
def list_models() -> list[dict]:
    """已训练好的精细模型（读 runs/*/meta.json）"""
    eng = engine_dir()
    if eng is None:
        return []
    runs = eng / "seed_vc" / "runs"
    if not runs.exists():
        return []
    out: list[dict] = []
    for d in sorted(runs.iterdir()):
        if not d.is_dir():
            continue
        model = d / "ft_model.pth"
        if not model.exists():
            continue
        meta = {}
        mp = d / "meta.json"
        if mp.exists():
            try:
                meta = json.loads(mp.read_text(encoding="utf-8"))
            except Exception:
                meta = {}
        ref = meta.get("ref") or ""
        if not ref or not Path(ref).exists():
            continue
        out.append({
            "name": meta.get("name") or d.name,
            "model": str(model),
            "ref": ref,
            "minutes": round(float(meta.get("seconds", 0)) / 60, 1),
        })
    return out


def get_model(name: str) -> dict | None:
    for m in list_models():
        if m["name"] == name:
            return m
    return None


def key_of(name: str) -> str:
    return VC_PREFIX + name


def is_vc(key: str) -> bool:
    return bool(key) and str(key).startswith(VC_PREFIX)


def name_of(key: str) -> str:
    return str(key)[len(VC_PREFIX):] if is_vc(key) else ""


# ---------------------------------------------------------------- 批量转换
def convert_files(pairs: list[tuple], on_progress=None) -> list:
    """把合成出来的音频批量过一遍变声。

    pairs: [(src_path, model_name), ...]，返回同样顺序的新路径。
    同一个模型只加载一次；不同模型会切换。
    """
    eng = engine_dir()
    if eng is None:
        raise RuntimeError("找不到变声引擎目录（realtime_vc）")

    jobs = []
    outs = []
    for i, (src, model_name) in enumerate(pairs):
        m = get_model(model_name)
        if m is None:
            raise RuntimeError(f"找不到精细模型：{model_name}")
        src = Path(src)
        out = src.with_name(src.stem + "_vc.wav")
        jobs.append({"src": str(src), "model": m["model"],
                     "ref": m["ref"], "out": str(out)})
        outs.append(out)

    tmp = Path(tempfile.gettempdir()) / "ttsstudio_vc_jobs.json"
    tmp.write_text(json.dumps({"jobs": jobs}, ensure_ascii=False), encoding="utf-8")

    py = eng / ".venv" / "Scripts" / "python.exe"
    script = eng / "vc_convert.py"
    if not py.exists() or not script.exists():
        raise RuntimeError("变声引擎不完整（缺 vc_convert.py）")

    env = dict(__import__("os").environ)
    env["PYTHONUTF8"] = "1"
    env["PYTHONIOENCODING"] = "utf-8"
    env.pop("HTTP_PROXY", None)
    env.pop("HTTPS_PROXY", None)

    flags = 0x08000000 if hasattr(subprocess, "CREATE_NO_WINDOW") else 0
    # 错误输出必须留档：之前丢到 DEVNULL，出问题完全查不到原因
    log_path = Path(data_dir()) / "vc_convert.log"
    try:
        log_f = open(log_path, "a", encoding="utf-8", errors="replace")
        log_f.write(f"\n===== {__import__('time').strftime('%Y-%m-%d %H:%M:%S')} "
                    f"jobs={len(jobs)} =====\n")
        log_f.flush()
    except Exception:
        log_f = subprocess.DEVNULL

    p = subprocess.Popen(
        [str(py), "-u", str(script), "--jobs", str(tmp)],
        cwd=str(eng), stdout=subprocess.PIPE, stderr=log_f,
        text=True, encoding="utf-8", errors="replace", env=env, bufsize=1,
        creationflags=flags)
    err_msg = ""
    for line in p.stdout:            # type: ignore[union-attr]
        line = line.strip()
        if not line.startswith("{"):
            continue
        try:
            ev = json.loads(line)
        except Exception:
            continue
        if ev.get("event") == "progress" and on_progress:
            on_progress(int(ev.get("i", 0)), int(ev.get("total", 1)))
        elif ev.get("event") == "error":
            err_msg = ev.get("message", "变声失败")
    p.wait()
    if log_f is not subprocess.DEVNULL:
        try:
            log_f.close()
        except Exception:
            pass
    if p.returncode != 0 or err_msg:
        tail = ""
        try:
            lines = log_path.read_text(encoding="utf-8", errors="replace").splitlines()
            tail = "\n".join(lines[-8:])
        except Exception:
            pass
        raise RuntimeError((err_msg or f"变声进程退出码 {p.returncode}")
                           + (("\n\n" + tail) if tail else ""))

    missing = [str(o) for o in outs if not Path(o).exists()]
    if missing:
        raise RuntimeError("变声没有产出文件：" + missing[0])
    return outs
