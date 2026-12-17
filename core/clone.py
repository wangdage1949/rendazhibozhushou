# -*- coding: utf-8 -*-
"""声音克隆：支持硅基流动 CosyVoice2 / Fish Audio / MiniMax / 自建接口

流程统一为两步：
  1) enroll()  上传参考音频 -> 得到 voice_id（保存到本地音色库）
  2) synth()   用 voice_id 合成语音
"""
from __future__ import annotations

import json
import time
from pathlib import Path

import requests

from .config import CFG
from .tts import new_audio_path

TIMEOUT = 180

# 参考音频上限：超过这个长度 CosyVoice2 合成会大量返回残句（实测 19 秒约一半失败）
PROMPT_MAX_SEC = 10.0

PROVIDERS = [
    dict(id="siliconflow", name="硅基流动 · CosyVoice2（推荐，国内直连）",
         need="API Key", key_url="https://cloud.siliconflow.cn/account/ak",
         tip="10~30 秒清晰人声即可复刻，中文效果最稳，按量计费很便宜"),
    dict(id="fishaudio", name="Fish Audio（音色更像，需海外网络）",
         need="API Key", key_url="https://fish.audio/go-api",
         tip="克隆相似度高，适合追求「一听就是你」的场景"),
    dict(id="minimax", name="MiniMax 海螺（需要 GroupId）",
         need="API Key + GroupId", key_url="https://platform.minimaxi.com/user-center/basic-information",
         tip="国内可用，需要额外填写 GroupId"),
    dict(id="gptsovits", name="自建 GPT-SoVITS / api_v2（本机或局域网）",
         need="服务地址", key_url="",
         tip="完全本地免费，需要自己部署 GPT-SoVITS，填写参考音频路径"),
    dict(id="custom", name="自定义 OpenAI 兼容接口（CosyVoice/XTTS/IndexTTS）",
         need="接口地址 + Key", key_url="",
         tip="任何实现 /v1/audio/speech 的服务都能接"),
]

PROVIDER_MAP = {p["id"]: p for p in PROVIDERS}


# ------------------------------------------------------------------ 工具

def _key(provider: str) -> str:
    return (CFG.get(f"clone.keys.{provider}") or "").strip()


def _base(provider: str) -> str:
    default = {
        "siliconflow": "https://api.siliconflow.cn",
        "fishaudio": "https://api.fish.audio",
        "minimax": "https://api.minimaxi.com",
        "gptsovits": "http://127.0.0.1:9880",
        "custom": "http://127.0.0.1:8000",
    }.get(provider, "")
    return (CFG.get(f"clone.base_urls.{provider}") or default).rstrip("/")


def _err(resp: requests.Response) -> str:
    try:
        j = resp.json()
        for k in ("message", "error", "detail", "msg"):
            if k in j:
                e = j[k]
                if isinstance(e, dict):
                    return json.dumps(e, ensure_ascii=False)[:300]
                return str(e)[:300]
        return json.dumps(j, ensure_ascii=False)[:300]
    except Exception:
        return (resp.text or "")[:300]


# ------------------------------------------------------------------ 工具

def _slug(name: str) -> str:
    """服务商只接受 ASCII 字母/数字/_/-，中文名要转成安全标识"""
    s = "".join(c for c in (name or "") if (c.isascii() and c.isalnum()) or c in "-_")
    s = s.strip("-_")[:36]
    if s and s[0].isdigit():
        s = "v" + s
    tail = str(int(time.time() * 1000))[-7:]
    return f"{s}_{tail}" if s else f"voice_{tail}"


def _friendly_err(resp: requests.Response, action: str) -> str:
    body = _err(resp)
    low = body.lower()
    if "custom name" in low:
        return (f"{action}失败：音色名称只能包含英文字母、数字、下划线和短横线。"
                "（程序已自动转换，请重试一次；若仍失败，把音色名改成英文再试）")
    if "audio" in low and "duration" in low:
        return f"{action}失败：音频时长不符合要求（建议 10~30 秒）"
    if resp.status_code == 401:
        return f"{action}失败：API Key 无效，请到「设置」核对"
    if resp.status_code == 403:
        return f"{action}失败：没有权限或余额不足"
    return f"{action}失败 HTTP {resp.status_code}：{body}"


# ------------------------------------------------------------------ 上传音色

def enroll(provider: str, audio_path: str, name: str, ref_text: str = "") -> dict:
    """上传参考音频，返回 {id, name, provider, ...}"""
    p = Path(audio_path)
    if not p.exists():
        raise FileNotFoundError(f"参考音频不存在：{audio_path}")
    if provider == "siliconflow":
        e = _enroll_siliconflow(p, name, ref_text)
    elif provider == "fishaudio":
        e = _enroll_fish(p, name, ref_text)
    elif provider == "minimax":
        e = _enroll_minimax(p, name, ref_text)
    elif provider == "gptsovits":
        e = _enroll_gptsovits(p, name, ref_text)
    elif provider == "custom":
        e = _enroll_custom(p, name, ref_text)
    else:
        raise ValueError(f"未知服务商：{provider}")
    # 记住原始样本：实时变声直接拿真人录音当参考，语速和音色都更准，
    # 不用再让 TTS 念一句（那样语速会被拉快 30%+）
    try:
        e["sample"] = str(p.resolve())
    except Exception:
        pass
    return e


def _prepare_prompt(p: Path, ref_text: str) -> tuple[Path, str]:
    """参考音频超过 10 秒就截短，并重新识别对应文本。

    实测（2026-12-11）：19 秒参考音频会让 CosyVoice2 约一半的合成请求
    返回残句（HTTP 200 + 0.2~0.8 秒的截断音频，正常应 3~8 秒），
    截到 9 秒后连测 6 句全部正常。hua3（12 秒）也稳定，hua2/liudehua
    （都是 19 秒）各有一次残句。CosyVoice2 的 prompt 最佳长度是 3~10 秒。

    截短后必须重新识别文本 —— ref_text 和音频必须逐字对应，否则模型
    学错对齐关系，音色会失真。
    """
    try:
        import soundfile as sf
        info = sf.info(str(p))
        if info.duration <= PROMPT_MAX_SEC + 0.5:
            return p, ref_text
        y, sr = sf.read(str(p), dtype="float32", always_2d=False)
        if getattr(y, "ndim", 1) > 1:
            y = y.mean(axis=1)
        cut = y[: int(sr * PROMPT_MAX_SEC)]
        tmp = p.with_name(f"{p.stem}_prompt{p.suffix}")
        sf.write(str(tmp), cut, sr)
        text = ""
        try:
            text = transcribe(str(tmp), "siliconflow").strip()
        except Exception:
            text = ""
        return tmp, (text or ref_text)
    except Exception:
        return p, ref_text


def _enroll_siliconflow(p: Path, name: str, ref_text: str) -> dict:
    key = _key("siliconflow")
    if not key:
        raise RuntimeError("请先在「设置」里填写硅基流动 API Key")
    model = CFG.get("clone.sf_model") or "FunAudioLLM/CosyVoice2-0.5B"
    safe = _slug(name)
    p, ref_text = _prepare_prompt(p, ref_text)
    mime = "audio/wav" if p.suffix.lower() == ".wav" else "audio/mpeg"
    files = {"file": (p.name, p.read_bytes(), mime)}
    data = {"model": model, "customName": safe, "text": ref_text or ""}
    r = requests.post(f"{_base('siliconflow')}/v1/uploads/audio/voice",
                      headers={"Authorization": f"Bearer {key}"},
                      files=files, data=data, timeout=TIMEOUT)
    if r.status_code >= 300:
        raise RuntimeError(_friendly_err(r, "上传"))
    j = r.json()
    uri = j.get("uri") or j.get("voice") or ""
    if not uri:
        raise RuntimeError(f"上传返回异常：{json.dumps(j, ensure_ascii=False)[:300]}")
    return dict(id=uri, name=name, provider="siliconflow", ref_text=ref_text,
                created=time.strftime("%Y-%m-%d %H:%M"))


def _enroll_fish(p: Path, name: str, ref_text: str) -> dict:
    key = _key("fishaudio")
    if not key:
        raise RuntimeError("请先在「设置」里填写 Fish Audio API Key")
    files = {"voices": (p.name, p.read_bytes(), "audio/mpeg")}
    data = {"title": name, "type": "tts", "train_mode": "fast",
            "visibility": "private", "text": ref_text or ""}
    r = requests.post(f"{_base('fishaudio')}/model",
                      headers={"Authorization": f"Bearer {key}"},
                      files=files, data=data, timeout=TIMEOUT)
    if r.status_code >= 300:
        raise RuntimeError(_friendly_err(r, "上传"))
    j = r.json()
    vid = j.get("_id") or j.get("id")
    if not vid:
        raise RuntimeError(f"上传返回异常：{json.dumps(j, ensure_ascii=False)[:300]}")
    return dict(id=vid, name=name, provider="fishaudio", ref_text=ref_text,
                created=time.strftime("%Y-%m-%d %H:%M"))


def _enroll_minimax(p: Path, name: str, ref_text: str) -> dict:
    key = _key("minimax")
    gid = (CFG.get("clone.minimax_group") or "").strip()
    if not key or not gid:
        raise RuntimeError("请先在「设置」里填写 MiniMax API Key 与 GroupId")
    up = requests.post(f"{_base('minimax')}/v1/files/upload",
                       headers={"Authorization": f"Bearer {key}"},
                       params={"GroupId": gid, "purpose": "voice_clone"},
                       files={"file": (p.name, p.read_bytes(), "audio/mpeg")},
                       timeout=TIMEOUT)
    if up.status_code >= 300:
        raise RuntimeError(_friendly_err(up, "文件上传"))
    uj = up.json()
    file_id = (uj.get("file") or {}).get("file_id") or uj.get("file_id")
    if not file_id:
        raise RuntimeError(f"上传返回异常：{json.dumps(uj, ensure_ascii=False)[:300]}")

    vid = "tts" + str(int(time.time()))[-9:]
    r = requests.post(f"{_base('minimax')}/v1/voice_clone",
                      headers={"Authorization": f"Bearer {key}",
                               "Content-Type": "application/json"},
                      json={"file_id": file_id, "voice_id": vid, "text": ref_text or ""},
                      timeout=TIMEOUT)
    if r.status_code >= 300:
        raise RuntimeError(f"克隆失败 HTTP {r.status_code}：{_err(r)}")
    j = r.json()
    if j.get("base_resp", {}).get("status_code") not in (0, None):
        raise RuntimeError(f"克隆失败：{j['base_resp'].get('status_msg')}")
    return dict(id=j.get("voice_id") or vid, name=name, provider="minimax",
                ref_text=ref_text, created=time.strftime("%Y-%m-%d %H:%M"))


def _enroll_gptsovits(p: Path, name: str, ref_text: str) -> dict:
    """GPT-SoVITS 无需上传，登记参考音频绝对路径即可"""
    return dict(id=str(p.resolve()), name=name, provider="gptsovits",
                ref_text=ref_text, created=time.strftime("%Y-%m-%d %H:%M"))


def _enroll_custom(p: Path, name: str, ref_text: str) -> dict:
    """自定义接口：把参考音频拷进音色库，voice 名作为标识"""
    from .config import voice_lib_dir
    dst = voice_lib_dir() / f"{int(time.time())}_{p.name}"
    dst.write_bytes(p.read_bytes())
    return dict(id=name, name=name, provider="custom", ref_text=ref_text,
                ref_audio=str(dst), created=time.strftime("%Y-%m-%d %H:%M"))


# ------------------------------------------------------------------ 合成

def synth_clone(text: str, voice_id: str, out: Path | None = None,
                speed: float | None = None) -> Path:
    entry = None
    for v in CFG.get("clone.voices", []) or []:
        if v.get("id") == voice_id:
            entry = v
            break
    if entry is None:
        raise RuntimeError("找不到该克隆音色，请重新克隆")

    provider = entry.get("provider", "siliconflow")
    out = out or new_audio_path("clone")
    out.parent.mkdir(parents=True, exist_ok=True)

    spd = max(0.5, min(2.0, float(speed))) if speed else None
    if provider == "siliconflow":
        _synth_siliconflow(text, entry, out, spd)
    elif provider == "fishaudio":
        _synth_fish(text, entry, out, spd)
    elif provider == "minimax":
        _synth_minimax(text, entry, out, spd)
    elif provider == "gptsovits":
        _synth_gptsovits(text, entry, out, spd)
    elif provider == "custom":
        _synth_custom(text, entry, out, spd)
    else:
        raise RuntimeError(f"未知服务商：{provider}")

    if not out.exists() or out.stat().st_size < 512:
        raise RuntimeError("克隆音色合成失败：未生成有效音频")
    return out


def transcribe(path: str, provider: str = "siliconflow") -> str:
    """把样本音频转成文字（ASR）。

    克隆时 ref_text 必须和音频逐字对应，否则模型学到错误的对齐关系，
    克隆出来的音色会语速失真、甚至不像。让用户手打逐字稿不现实，所以自动识别。
    """
    key = _key(provider)
    if not key:
        raise RuntimeError("缺少硅基流动 API Key")
    p = Path(path)
    if not p.exists():
        raise FileNotFoundError(f"音频不存在：{path}")
    with open(p, "rb") as f:
        r = requests.post(
            f"{_base(provider)}/v1/audio/transcriptions",
            headers={"Authorization": f"Bearer {key}"},
            files={"file": (p.name, f, "audio/wav")},
            data={"model": CFG.get("clone.asr_model")
                  or "FunAudioLLM/SenseVoiceSmall"},
            timeout=180,
        )
    if r.status_code >= 300:
        raise RuntimeError(_friendly_err(r, "识别"))
    try:
        return (r.json().get("text") or "").strip()
    except Exception:
        return ""


def _write_audio(resp: requests.Response, out: Path, provider: str) -> None:
    ct = (resp.headers.get("Content-Type") or "").lower()
    if "json" in ct:
        raise RuntimeError(f"{provider} 返回错误：{_err(resp)}")
    out.write_bytes(resp.content)


def _synth_siliconflow(text: str, e: dict, out: Path, speed: float | None = None) -> None:
    key = _key("siliconflow")
    if not key:
        raise RuntimeError("缺少硅基流动 API Key")
    speed = float(speed or CFG.get("clone.speed") or 1.0)
    payload = {
        "model": CFG.get("clone.sf_model") or "FunAudioLLM/CosyVoice2-0.5B",
        "input": text, "voice": e["id"], "response_format": "mp3",
        "speed": max(0.25, min(4.0, speed)),
    }
    r = requests.post(f"{_base('siliconflow')}/v1/audio/speech",
                      headers={"Authorization": f"Bearer {key}",
                               "Content-Type": "application/json"},
                      json=payload, timeout=TIMEOUT)
    if r.status_code >= 300:
        raise RuntimeError(_friendly_err(r, "合成"))
    _write_audio(r, out, "硅基流动")


def _synth_fish(text: str, e: dict, out: Path, speed: float | None = None) -> None:
    key = _key("fishaudio")
    if not key:
        raise RuntimeError("缺少 Fish Audio API Key")
    r = requests.post(f"{_base('fishaudio')}/v1/tts",
                      headers={"Authorization": f"Bearer {key}",
                               "Content-Type": "application/json"},
                      json={"text": text, "reference_id": e["id"],
                            "format": "mp3", "mp3_bitrate": 128,
                            "chunk_length": 200, "normalize": True,
                            "prosody": {"speed": float(speed or 1.0)}},
                      timeout=TIMEOUT)
    if r.status_code >= 300:
        raise RuntimeError(_friendly_err(r, "合成"))
    _write_audio(r, out, "Fish Audio")


def _synth_minimax(text: str, e: dict, out: Path, speed: float | None = None) -> None:
    key = _key("minimax")
    gid = (CFG.get("clone.minimax_group") or "").strip()
    if not key:
        raise RuntimeError("缺少 MiniMax API Key")
    payload = {
        "model": CFG.get("clone.mm_model") or "speech-01-turbo",
        "text": text,
        "stream": False,
        "voice_setting": {"voice_id": e["id"], "speed": float(speed or 1.0),
                          "vol": 1.0, "pitch": 0},
        "audio_setting": {"sample_rate": 32000, "bitrate": 128000,
                          "format": "mp3", "channel": 1},
    }
    r = requests.post(f"{_base('minimax')}/v1/t2a_v2",
                      headers={"Authorization": f"Bearer {key}",
                               "Content-Type": "application/json"},
                      params={"GroupId": gid}, json=payload, timeout=TIMEOUT)
    if r.status_code >= 300:
        raise RuntimeError(_friendly_err(r, "合成"))
    j = r.json()
    if j.get("base_resp", {}).get("status_code") not in (0, None):
        raise RuntimeError(f"合成失败：{j['base_resp'].get('status_msg')}")
    hexaudio = (j.get("data") or {}).get("audio") or ""
    if not hexaudio:
        raise RuntimeError("合成失败：返回中没有音频数据")
    out.write_bytes(bytes.fromhex(hexaudio))


def _synth_gptsovits(text: str, e: dict, out: Path, speed: float | None = None) -> None:
    base = _base("gptsovits")
    params = {
        "text": text,
        "text_lang": CFG.get("clone.gs_text_lang") or "zh",
        "ref_audio_path": e["id"],
        "prompt_text": e.get("ref_text") or "",
        "prompt_lang": CFG.get("clone.gs_prompt_lang") or "zh",
        "media_type": "mp3",
        "streaming_mode": "false",
        "speed_factor": float(speed or 1.0),
    }
    r = requests.get(f"{base}/tts", params=params, timeout=TIMEOUT)
    if r.status_code >= 300:
        raise RuntimeError(_friendly_err(r, "合成"))
    _write_audio(r, out, "GPT-SoVITS")


def _synth_custom(text: str, e: dict, out: Path, speed: float | None = None) -> None:
    key = _key("custom")
    headers = {"Content-Type": "application/json"}
    if key:
        headers["Authorization"] = f"Bearer {key}"
    payload = {
        "model": CFG.get("clone.custom_model") or "tts",
        "input": text,
        "voice": e["id"],
        "response_format": "mp3",
        "speed": float(speed or 1.0),
    }
    r = requests.post(f"{_base('custom')}/v1/audio/speech",
                      headers=headers, json=payload, timeout=TIMEOUT)
    if r.status_code >= 300:
        raise RuntimeError(_friendly_err(r, "合成"))
    _write_audio(r, out, "自定义接口")


# ------------------------------------------------------------------ 音色库

def list_voices() -> list[dict]:
    return CFG.get("clone.voices", []) or []


def add_voice(entry: dict) -> None:
    voices = list(CFG.get("clone.voices", []) or [])
    voices = [v for v in voices if v.get("id") != entry.get("id")]
    voices.insert(0, entry)
    CFG.set("clone.voices", voices)


def remove_voice(voice_id: str) -> None:
    voices = [v for v in (CFG.get("clone.voices", []) or []) if v.get("id") != voice_id]
    CFG.set("clone.voices", voices)
