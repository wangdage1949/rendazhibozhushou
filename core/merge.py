# -*- coding: utf-8 -*-
"""音频合并：把多段 mp3 拼成一个 mp3，并在段间插入真实静音

原理
----
1. 用 edge-tts 的 volume=-100% 生成一段"完全静音"的 mp3（实测 -91dB），缓存复用
2. 所有音频都是 MPEG-2 Layer III / 24kHz / 48kbps / 单声道 → 每帧 144 字节 = 24ms
3. 按帧边界切片拼接：段1 + 静音帧 + 段2 + 静音帧 + ...
4. 纯字节操作，不需要 ffmpeg，输出仍是标准 mp3
"""
from __future__ import annotations

import asyncio
from pathlib import Path

from .config import cache_dir

_SIL_CACHE: dict[str, Path] = {}

_BR_MPEG2_L3 = [0, 8, 16, 24, 32, 40, 48, 56, 64, 80, 96, 112, 128, 144, 160, 0]
_BR_MPEG1_L3 = [0, 32, 40, 48, 56, 64, 80, 96, 112, 128, 160, 192, 224, 256, 320, 0]
# ver: 3=MPEG1, 2=MPEG2, 0=MPEG2.5
_SR = {3: [44100, 48000, 32000],
       2: [22050, 24000, 16000],
       0: [11025, 12000, 8000]}


def _parse_frame(b: bytes, i: int):
    """解析 i 处的帧头，并验证「下一帧也在该在的位置」以防假同步"""
    h = b[i:i + 4]
    if len(h) < 4:
        return None
    ver = (h[1] >> 3) & 0x03          # 3=MPEG1 2=MPEG2 0=MPEG2.5 1=保留
    layer = (h[1] >> 1) & 0x03        # 1 = Layer III
    br_i = (h[2] >> 4) & 0x0F
    sr_i = (h[2] >> 2) & 0x03
    pad = (h[2] >> 1) & 0x01
    if layer != 1 or ver == 1 or ver not in _SR:
        return None
    sr = _SR[ver][sr_i]
    if not sr:
        return None
    if ver == 3:
        br = _BR_MPEG1_L3[br_i] * 1000
        if not br:
            return None
        flen = int(144 * br / sr) + pad     # MPEG-1 Layer III
        fms = 1152 * 1000.0 / sr            # 每帧 1152 个采样
    else:
        br = _BR_MPEG2_L3[br_i] * 1000
        if not br:
            return None
        flen = int(72 * br / sr) + pad      # MPEG-2/2.5 Layer III
        fms = 576 * 1000.0 / sr             # 每帧 576 个采样
    # 下一帧必须也是同步字，否则是 ID3/数据里碰巧出现的假同步
    j = i + flen
    if j + 1 < len(b) and not (b[j] == 0xFF and (b[j + 1] & 0xE0) == 0xE0):
        return None
    return i, flen, fms


def _frame_info(b: bytes) -> tuple[int, int, float]:
    """返回 (首帧偏移, 帧长字节, 每帧毫秒)

    两件必须做对的事：
      1. 先跳过 ID3v2 标签 —— 标签里的文字经常出现 0xFF 0xE? 的假同步，
         不跳过就会解析出一堆垃圾帧头
      2. 同时支持 MPEG-1 和 MPEG-2/2.5：
         edge-tts 是 MPEG-2 / 24kHz / 48kbps（576 采样/帧），
         克隆音色（硅基流动等）是 MPEG-1 / 44.1kHz / 128kbps（1152 采样/帧）
    """
    start = 0
    if len(b) > 10 and b[:3] == b"ID3":
        size = (((b[6] & 0x7F) << 21) | ((b[7] & 0x7F) << 14)
                | ((b[8] & 0x7F) << 7) | (b[9] & 0x7F))
        start = 10 + size
        if b[5] & 0x10:          # footer present
            start += 10

    i = max(0, start)
    while i < len(b) - 4:
        if b[i] == 0xFF and (b[i + 1] & 0xE0) == 0xE0:
            info = _parse_frame(b, i)
            if info:
                return info
        i += 1
    return 0, 0, 0.0


def _silence_clip(voice_key: str = "zh-CN-XiaoxiaoNeural") -> Path:
    """生成/复用一段约 6 秒的完全静音 mp3"""
    cached = _SIL_CACHE.get(voice_key)
    if cached and cached.exists():
        return cached

    out = cache_dir() / "_silence.mp3"
    if out.exists() and out.stat().st_size > 20000:
        _SIL_CACHE[voice_key] = out
        return out

    import edge_tts
    text = "这是一段用来生成静音的占位文字，长度大约六秒左右，可以随意替换。"

    async def _run():
        comm = edge_tts.Communicate(text, voice_key, volume="-100%")
        await comm.save(str(out))

    asyncio.run(_run())
    _SIL_CACHE[voice_key] = out
    return out


def _silence_bytes(seconds: float, frame_len: int, frame_ms: float,
                   voice_key: str) -> bytes:
    if seconds <= 0 or frame_len <= 0 or frame_ms <= 0:
        return b""
    need = max(1, int(round(seconds * 1000 / frame_ms)))
    clip = _silence_clip(voice_key).read_bytes()
    off, flen, _fms = _frame_info(clip)
    if flen <= 0:
        return b""
    avail = (len(clip) - off) // flen
    if avail <= 0:
        return b""
    take = min(need, avail)
    return clip[off:off + take * flen]


def merge_mp3(files: list[Path], gaps: list[float], out: Path,
              voice_key: str | None = None) -> Path:
    """把多段 mp3 合成一个 mp3，段间按 gaps 插入静音"""
    files = [Path(f) for f in files if Path(f).exists()]
    if not files:
        raise ValueError("没有可合并的音频")

    out = Path(out)
    out.parent.mkdir(parents=True, exist_ok=True)

    off, frame_len, frame_ms = _frame_info(files[0].read_bytes())
    if frame_len <= 0:
        with open(out, "wb") as w:
            for f in files:
                w.write(Path(f).read_bytes())
        return out

    vk = voice_key or "zh-CN-XiaoxiaoNeural"
    if vk.startswith("clone:"):
        vk = "zh-CN-XiaoxiaoNeural"     # 静音只要格式一致，用内置音色即可

    with open(out, "wb") as w:
        for i, f in enumerate(files):
            b = Path(f).read_bytes()
            o, fl, _ms = _frame_info(b)
            w.write(b[o:] if fl > 0 else b)
            if i < len(gaps) and gaps[i] and gaps[i] > 0.05:
                w.write(_silence_bytes(float(gaps[i]), frame_len, frame_ms, vk))
    return out


def duration_seconds(path: Path) -> float:
    """按帧数估算时长"""
    try:
        b = Path(path).read_bytes()
        off, fl, fms = _frame_info(b)
        if fl <= 0:
            return len(b) / 6000.0
        return ((len(b) - off) // fl) * fms / 1000.0
    except Exception:
        return 0.0
