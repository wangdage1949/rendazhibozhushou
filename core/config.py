# -*- coding: utf-8 -*-
"""配置与路径管理：便携优先，写入失败自动回退到 %APPDATA%"""
from __future__ import annotations

import copy
import json
import os
import shutil
import sys
from pathlib import Path

APP_NAME = "TTSStudio"
APP_TITLE = "仁达直播配音助手"
APP_VERSION = "1.7.0"


def app_dir() -> Path:
    """程序所在目录（打包后为 exe 所在目录）"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _writable(d: Path) -> bool:
    try:
        d.mkdir(parents=True, exist_ok=True)
        probe = d / ".probe"
        probe.write_text("1", encoding="utf-8")
        probe.unlink()
        return True
    except Exception:
        return False


_DATA_DIR_CACHE: Path | None = None


def _migrate_from_local(target: Path) -> None:
    """把旧版散落在程序目录里的用户数据搬过来（只搬一次）。

    老版本配置跟着程序目录走，换新版一覆盖就全没了，用户每次都得重配。
    这里把「exe 同级 data」和「安装版默认目录」都找一遍。
    """
    try:
        marker = target / ".migrated"
        if marker.exists():
            return

        candidates = [app_dir() / "data"]
        base = os.environ.get("LOCALAPPDATA")
        if base:
            for name in (APP_TITLE, APP_NAME):
                candidates.append(Path(base) / "Programs" / name / "data")

        copied: list[str] = []
        for old in candidates:
            try:
                if not old.is_dir() or old.resolve() == target.resolve():
                    continue
            except Exception:
                continue
            for name in ("config.json", "license.json", "history", "audio", "clone"):
                src, dst = old / name, target / name
                if not src.exists() or dst.exists():
                    continue
                if src.is_dir():
                    shutil.copytree(src, dst)
                else:
                    shutil.copy2(src, dst)
                copied.append(name)

        if copied:
            marker.write_text("1", encoding="utf-8")
    except Exception:
        pass


def data_dir() -> Path:
    """数据目录：默认 %APPDATA%\\TTSStudio。

    和程序安装位置彻底解耦 —— 重装、换版本、换目录、换免安装包，配置都还在。
    想做成 U 盘便携版，就在 exe 旁边放一个空的 portable.txt，数据会跟着目录走。
    """
    global _DATA_DIR_CACHE
    if _DATA_DIR_CACHE is not None:
        return _DATA_DIR_CACHE

    # 便携模式（用户主动开启）
    if (app_dir() / "portable.txt").exists():
        d = app_dir() / "data"
        if _writable(d):
            _DATA_DIR_CACHE = d
            return d

    d = Path(os.environ.get("APPDATA") or Path.home()) / APP_NAME
    d.mkdir(parents=True, exist_ok=True)
    _migrate_from_local(d)
    _DATA_DIR_CACHE = d
    return d


def audio_dir() -> Path:
    d = data_dir() / "audio"
    d.mkdir(parents=True, exist_ok=True)
    return d


def safe_title(text: str, fallback: str = "", max_len: int = 40) -> str:
    """把 AI 提示词变成能当文件名的标题。

    「挺好，继续写，8000字左右，让他俩吵的更狠点」-> 「挺好 8000字 让他俩吵的更狠点」
    """
    import re as _re
    s = text or ""
    s = _re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", s)
    # 指令性废话去掉，留着反而是干扰
    s = _re.sub(r"(继续写|接着写|帮我写|写一段|写一个|写个|生成|再写|改一下|一下|"
                r"好吗|谢谢|左右|挺好|好的|不错)", "", s)
    s = _re.sub(r"[，。、；：！？,.;:!?（）()【】\[\]“”\"'‘’]+", " ", s)
    s = _re.sub(r"\s+", " ", s).strip(" -_")
    if not s:
        return fallback
    return (s[:max_len].strip() or fallback)


def unique_path(folder: Path, stem: str, ext: str = ".mp3") -> Path:
    """同名文件自动加 (2)(3)，不覆盖已有的"""
    p = folder / f"{stem}{ext}"
    i = 2
    while p.exists():
        p = folder / f"{stem}({i}){ext}"
        i += 1
    return p


def cache_dir() -> Path:
    """合成出来的分段音频放这里，不进「音频库」"""
    d = data_dir() / "cache" / "audio"
    d.mkdir(parents=True, exist_ok=True)
    return d


def clean_cache(hours: int = 6) -> None:
    """清掉缓存目录里超过 N 小时的分段，避免越堆越多"""
    import time as _t
    try:
        limit = _t.time() - hours * 3600
        for f in cache_dir().glob("*.mp3"):
            try:
                if f.stat().st_mtime < limit:
                    f.unlink()
            except Exception:
                pass
    except Exception:
        pass


def migrate_legacy_segments() -> None:
    """把旧版本留在 audio 里的分段（edge_* / clone_*）挪进 cache"""
    try:
        for pat in ("edge_*.mp3", "clone_*.mp3", "_silence.mp3"):
            for f in audio_dir().glob(pat):
                try:
                    f.replace(cache_dir() / f.name)
                except Exception:
                    pass
    except Exception:
        pass


def voice_lib_dir() -> Path:
    d = data_dir() / "voices"
    d.mkdir(parents=True, exist_ok=True)
    return d


def config_path() -> Path:
    return data_dir() / "config.json"


DEFAULT_SYSTEM_PROMPT = (
    "你是一位资深的直播间文案策划，服务过大量带货与知识分享型直播间。\n"
    "你的输出要求：\n"
    "1. 口语化，像真人主播在说话，不要书面语、不要括号旁白、不要表情符号；\n"
    "2. 句子短，一句话不超过 25 个字，方便直接朗读；\n"
    "3. 不要出现「大家好」「欢迎来到直播间」这类千篇一律的开头，除非我要求；\n"
    "4. 直接给成品文案，不要解释你的思路，不要加标题以外的任何说明；\n"
    "5. 数字、价格用中文读法写（如「九十九元」），避免朗读时出错。"
)

DEFAULTS: dict = {
    "general": {
        "output_dir": "",
        "auto_save_audio": True,
        "remember_text": True,
        "last_text": "",
        "volume": 92,
        "proxy": "",
        "theme": "dark",
    },
    "tts": {
        "voice_key": "xiaoxiao_warm",
        "rate": 0,
        "pitch": 0,
        "volume": 0,
    },
    "play": {
        "mode": "loop",
        "loop_total": 3,
        "interval_min": 5.0,
        "gap_sec": 0.4,
        "pause_factor": 1.0,
    },
    "dialogue": {
        "gap": 1.5,
        "voices": {},
        "roles": {},
    },
    "clone": {
        "provider": "siliconflow",
        "sample_text": "",
        "custom_base_url": "http://127.0.0.1:9880",
        "custom_model": "tts",
        "voices": [],  # [{id,name,provider,ref_text,created}]
    },
    "llm": {
        "provider": "deepseek",
        "model": "deepseek-chat",
        "keys": {},
        "base_urls": {},
        "temperature": 0.85,
        "max_tokens": 2048,
        "answer_len": "long",
        "system": DEFAULT_SYSTEM_PROMPT,
    },
}


def _deep_merge(base: dict, patch: dict) -> dict:
    out = copy.deepcopy(base)
    for k, v in (patch or {}).items():
        if isinstance(v, dict) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


class Config:
    """极简配置对象，支持 cfg.get('a.b.c') / cfg.set('a.b.c', v)"""

    def __init__(self) -> None:
        self.data = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self) -> None:
        p = config_path()
        if p.exists():
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                self.data = _deep_merge(DEFAULTS, raw)
            except Exception:
                self.data = copy.deepcopy(DEFAULTS)

    def save(self) -> None:
        try:
            config_path().write_text(
                json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8"
            )
        except Exception:
            pass

    # ---- 点路径读写 ----
    def get(self, path: str, default=None):
        cur = self.data
        for part in path.split("."):
            if not isinstance(cur, dict) or part not in cur:
                return default
            cur = cur[part]
        return cur

    def set(self, path: str, value, save: bool = True) -> None:
        parts = path.split(".")
        cur = self.data
        for part in parts[:-1]:
            nxt = cur.get(part)
            # 中间节点被写成了字符串/数字时（比如 llm.model 曾经存过纯字符串），
            # 直接换成字典，否则下面赋值会抛 TypeError，PyQt 会把整个程序打掉
            if not isinstance(nxt, dict):
                nxt = {}
                cur[part] = nxt
            cur = nxt
        cur[parts[-1]] = value
        if save:
            self.save()


CFG = Config()


_PROXY_PROBE = {"done": False, "url": ""}


def proxy_dict() -> dict | None:
    """读取代理配置，供 requests 使用（访问国际模型时必需）

    优先级：用户手动配置 → Windows 系统代理 → 自动探测本机常见端口 → 直连。

    ⚠ 刻意**不读环境变量** HTTP(S)_PROXY：
       那是别的程序（IDE、沙箱）设的，未必放行外网，
       之前就因为用了环境里的代理，Google 请求全部报 ProxyError。
    """
    p = (CFG.get("general.proxy") or "").strip()
    if not p:
        try:
            from . import proxy as _proxy
            p = _proxy.detect_system()
            if not p:
                # 只探一次，结果缓存，避免每次请求都扫端口
                if not _PROXY_PROBE["done"]:
                    ports = _proxy.scan_local_ports()
                    _PROXY_PROBE["url"] = f"http://127.0.0.1:{ports[0]}" if ports else ""
                    _PROXY_PROBE["done"] = True
                p = _PROXY_PROBE["url"]
        except Exception:
            p = ""
    if not p:
        return None
    if "://" not in p:
        p = "http://" + p
    return {"http": p, "https": p}
