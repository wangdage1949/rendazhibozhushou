# -*- coding: utf-8 -*-
"""离线授权：机器码 + 授权码 + 3 天试用

设计说明
--------
* 机器码：由系统 MachineGuid（Mac 用 IOPlatformUUID）+ 系统盘序列号 + 计算机名
  哈希得到，重装系统才会变。
* 授权码：内含「机器码指纹 + 到期日」，用 Ed25519 私钥签名，离线校验，不需要联网。
* 授权码格式：73 字节 Base64URL，98 个字符（客户整段粘贴，不用手打）。
* 试用期：首次运行起 3 天。首运时间同时写文件与注册表，删文件也不容易重置。

安全模型：程序里只有公钥，只能验签、造不出授权码；私钥只在注册机里。
客户把安装包拆开也只能拿到公钥，所以仓库公开、源码公开都不影响授权安全。

签名算法是 core/ed25519.py 的纯 Python 实现（RFC 8032），不依赖 cryptography
库 —— 那个库在老 Mac 上没有预编译 wheel，会退回源码编译，用户机器装不上。
"""
from __future__ import annotations

import base64
import hashlib
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

from . import ed25519
from .config import APP_NAME, data_dir

TRIAL_DAYS = 3
CONTACT = "wangdage1949"
EPOCH = date(2024, 1, 1)
PERMANENT_DAYS = 0xFFFFFF          # 视作永久
PERMANENT_THRESHOLD = 36500        # 授权天数 >= 100 年即按永久处理

# ---------------------------------------------------------------- 签名密钥
#
# 用 Ed25519 非对称签名：程序里只放【公钥】，注册机那边才放【私钥】。
# 公钥只能验签、造不出授权码 —— 客户把 dmg 拆开也拿不到"生成能力"，
# 所以这个公钥可以光明正大地写在代码里，甚至公开在 GitHub 上。
#
# 私钥在 license_private.key，只在打包注册机时带进去，绝不外发。
#
# 算法实现在 core/ed25519.py（纯 Python，RFC 8032），不依赖 cryptography 库：
# 那个库在老 Mac 上没有预编译 wheel，pip 会退回源码编译（需要 Rust + OpenSSL
# 头文件），用户机器装不上，程序直接起不来。
_PUBKEY_HEX = "5d830289c78ce4d146780656e3e3e466b2ab0ebce08537ea98580d0b0e50dceb"
PRIVKEY_FILE = "license_private.key"


def _pubkey() -> bytes:
    """验签用的公钥（所有安装包都内置，32 字节）"""
    return bytes.fromhex(_PUBKEY_HEX)


def _privkey() -> bytes:
    """签名用的私钥种子（只有注册机环境才有这个文件，32 字节）

    用纯 Python 的 ed25519 实现，不依赖 cryptography 库 —— 那个库在老 Mac 上
    没有预编译 wheel，pip 会退回源码编译，需要 Rust 和 OpenSSL 头文件，
    用户机器上装不上，整个程序就起不来。
    """
    cands: list[Path] = []
    meipass = getattr(sys, "_MEIPASS", "")
    if meipass:
        cands.append(Path(meipass) / PRIVKEY_FILE)
    try:
        from .config import app_dir
        cands.append(app_dir() / PRIVKEY_FILE)
    except Exception:
        pass
    cands.append(Path(__file__).resolve().parent.parent / PRIVKEY_FILE)

    for p in cands:
        try:
            if p.is_file():
                raw = bytes.fromhex(p.read_text(encoding="utf-8").strip())
                if len(raw) == 32:
                    return raw
        except Exception:
            continue
    raise RuntimeError(
        f"缺少私钥 {PRIVKEY_FILE}，无法生成授权码。\n"
        "这个文件只在你自己电脑上，不要发给任何人。")


def has_key() -> bool:
    """公钥是否可用（永远是 true，保留给自检用）"""
    try:
        return len(_pubkey()) == 32
    except Exception:
        return False


# ---------------------------------------------------------------- 机器码

def _machine_guid() -> str:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,
                            r"SOFTWARE\Microsoft\Cryptography") as k:
            return str(winreg.QueryValueEx(k, "MachineGuid")[0])
    except Exception:
        return ""


def _volume_serial() -> str:
    try:
        import ctypes
        vol = ctypes.c_ulong(0)
        ok = ctypes.windll.kernel32.GetVolumeInformationW(
            "C:\\", None, 0, ctypes.byref(vol), None, None, None, 0)
        return str(vol.value) if ok else ""
    except Exception:
        return ""


def _mac_uuid() -> str:
    """macOS 硬件 UUID，相当于 Windows 的 MachineGuid"""
    try:
        import subprocess
        out = subprocess.check_output(
            ["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"],
            text=True, timeout=6, stderr=subprocess.DEVNULL)
        for line in out.splitlines():
            if "IOPlatformUUID" in line:
                return line.split('"')[-2]
    except Exception:
        pass
    return ""


def _mac_serial() -> str:
    """macOS 序列号，UUID 拿不到时兜底"""
    try:
        import subprocess
        out = subprocess.check_output(
            ["system_profiler", "SPHardwareDataType"],
            text=True, timeout=10, stderr=subprocess.DEVNULL)
        for line in out.splitlines():
            if "Serial Number" in line:
                return line.split(":", 1)[-1].strip()
    except Exception:
        pass
    return ""


def _linux_machine_id() -> str:
    for p in ("/etc/machine-id", "/var/lib/dbus/machine-id"):
        try:
            s = Path(p).read_text(encoding="utf-8").strip()
            if s:
                return s
        except Exception:
            pass
    return ""


def machine_code() -> str:
    """形如 A1B2-C3D4-E5F6-7890

    Windows 和 macOS 取各自的硬件标识。之前只认 Windows 注册表，
    在 Mac 上几项全是空字符串 —— 结果所有 Mac 算出来是同一个机器码，
    一个授权码能激活所有 Mac，等于没做机器绑定。
    """
    if sys.platform == "darwin":
        raw = "|".join([
            _mac_uuid(),
            _mac_serial(),
            os.environ.get("HOSTNAME", "") or os.uname().nodename,
            APP_NAME,
        ])
    elif sys.platform.startswith("win"):
        raw = "|".join([
            _machine_guid() or os.environ.get("PROCESSOR_IDENTIFIER", ""),
            _volume_serial(),
            os.environ.get("COMPUTERNAME", ""),
            APP_NAME,
        ])
    else:
        raw = "|".join([_linux_machine_id(), os.uname().nodename, APP_NAME])
    h = hashlib.sha256(raw.encode("utf-8", "ignore")).hexdigest().upper()
    return "-".join(h[i:i + 4] for i in range(0, 16, 4))


def _hwid5() -> bytes:
    h = machine_code().replace("-", "")
    return bytes.fromhex(h[:10])


# ---------------------------------------------------------------- 编解码

def _b64e(data: bytes) -> str:
    """Base64URL，不带填充。比 Base32 短三成，客户粘贴更省事"""
    return base64.urlsafe_b64encode(data).decode().rstrip("=")


def _b64d(code: str) -> bytes:
    s = "".join(c for c in (code or "") if c.isalnum() or c in "-_")
    s += "=" * ((4 - len(s) % 4) % 4)
    return base64.urlsafe_b64decode(s)


def make_code(hwid_text: str, days: int) -> str:
    """注册机用：根据客户机器码与授权天数（从今天算起）生成授权码

    用私钥签名。私钥只在本机 license_private.key 里，程序端没有。
    """
    priv = _privkey()
    h = "".join(c for c in hwid_text.upper() if c.isalnum())
    if len(h) < 10:
        raise ValueError("机器码格式不对，应为 16 位（形如 A1B2-C3D4-E5F6-7890）")
    hwid5 = bytes.fromhex(h[:10])
    days = max(1, int(days))
    if days >= PERMANENT_THRESHOLD:
        total = PERMANENT_DAYS
    else:
        total = (date.today() - EPOCH).days + days
    total = max(1, min(PERMANENT_DAYS, total))
    payload = b"\x01" + hwid5 + total.to_bytes(3, "big")
    sig = ed25519.sign(priv, payload)        # Ed25519，64 字节
    return _b64e(payload + sig)              # 73 字节 -> 98 个字符


def parse_code(code: str) -> dict:
    """解析并校验签名，不校验机器与日期

    只用公钥验签 —— 程序里没有私钥，所以客户就算把程序拆开，
    也造不出能通过校验的授权码。
    """
    code = (code or "").strip()
    # 老版 24 位 Base32（HMAC 签名）已停用，给一句人话，别让客户猜
    n_alnum = sum(1 for ch in code if ch.isalnum())
    if n_alnum <= 40:
        raise ValueError(
            "这是旧版授权码（24 位那种），已经停用。\n"
            f"请把机器码发给 {CONTACT} 索取新版授权码（98 个字符，整段粘贴）。")
    try:
        raw = _b64d(code)
    except Exception:
        raise ValueError("授权码里有无法识别的字符，请重新完整复制一次")
    if len(raw) != 73:
        raise ValueError(
            f"授权码不完整（解出 {len(raw)} 字节，应为 73）。"
            "复制时可能漏了头尾，请整段重新复制")
    payload, sig = raw[:9], raw[9:]

    if not ed25519.verify(_pubkey(), payload, sig):
        raise ValueError("授权码无效（签名校验失败），请确认没有改动过任何一个字符")

    if payload[0] != 1:
        raise ValueError("授权码版本不支持")
    days = int.from_bytes(payload[6:9], "big")
    return {
        "hwid5": payload[1:6],
        "days": days,
        "expire": (EPOCH + timedelta(days=days)) if days < PERMANENT_DAYS else None,
    }


# ---------------------------------------------------------------- 本地状态

def _state_file() -> Path:
    return data_dir() / "license.json"


_REG_PATH = r"Software\TTSStudio"


def _reg_get(name: str) -> str:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_PATH) as k:
            return str(winreg.QueryValueEx(k, name)[0])
    except Exception:
        return ""


def _reg_set(name: str, value: str) -> None:
    try:
        import winreg
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, _REG_PATH) as k:
            winreg.SetValueEx(k, name, 0, winreg.REG_SZ, value)
    except Exception:
        pass


def _reg_del(name: str) -> None:
    try:
        import winreg
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, _REG_PATH, 0,
                            winreg.KEY_SET_VALUE) as k:
            winreg.DeleteValue(k, name)
    except Exception:
        pass


def _load() -> dict:
    st = {}
    p = _state_file()
    if p.exists():
        try:
            st = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            st = {}
    reg_first = _reg_get("first_run")
    if reg_first and not st.get("first_run"):
        st["first_run"] = reg_first
    reg_code = _reg_get("code")
    if reg_code and not st.get("code"):
        st["code"] = reg_code
    return st


def _save(st: dict) -> None:
    try:
        _state_file().write_text(json.dumps(st, ensure_ascii=False, indent=2),
                                 encoding="utf-8")
    except Exception:
        pass
    if st.get("first_run"):
        _reg_set("first_run", str(st["first_run"]))
    if st.get("code"):
        _reg_set("code", str(st["code"]))


def _today() -> date:
    return date.today()


def _ensure_first_run(st: dict) -> dict:
    if not st.get("first_run"):
        st["first_run"] = _today().isoformat()
        st["last_seen"] = st["first_run"]
        _save(st)
    return st


# ---------------------------------------------------------------- 对外状态

class Status:
    def __init__(self, ok: bool, mode: str, message: str,
                 expire: date | None = None, days_left: int = 0):
        self.ok = ok
        self.mode = mode            # trial / licensed / expired
        self.message = message
        self.expire = expire
        self.days_left = days_left

    def __repr__(self) -> str:
        return f"<Status {self.mode} ok={self.ok} {self.message}>"


def status() -> Status:
    st = _ensure_first_run(_load())

    # 时钟回拨检测
    last_seen = st.get("last_seen")
    if last_seen:
        try:
            if _today() < date.fromisoformat(last_seen) - timedelta(days=1):
                return Status(False, "expired", "检测到系统时间被回拨，请校准系统时间后重试")
        except Exception:
            pass
    st["last_seen"] = _today().isoformat()
    _save(st)

    # 1) 已激活（无效/异机的码直接忽略，回落到试用）
    code = (st.get("code") or "").strip()
    code_note = ""
    if code:
        try:
            info = parse_code(code)
            if info["hwid5"] != _hwid5():
                code_note = "当前授权码与本机不匹配"
            elif info["expire"] is None:
                return Status(True, "licensed", "已永久授权", None, 99999)
            else:
                left = (info["expire"] - _today()).days
                if left >= 0:
                    return Status(True, "licensed",
                                  f"已授权，剩余 {left} 天（到期 {info['expire']}）",
                                  info["expire"], left)
                code_note = f"授权已于 {info['expire']} 到期"
        except Exception as e:
            code_note = f"授权码无效：{e}"

    # 2) 试用
    try:
        first = date.fromisoformat(st["first_run"])
    except Exception:
        first = _today()
    used = (_today() - first).days
    left = TRIAL_DAYS - used
    if left > 0:
        msg = f"试用中，剩余 {left} 天（共 {TRIAL_DAYS} 天）"
        if code_note:
            msg = f"{code_note}；{msg}"
        return Status(True, "trial", msg, None, left)
    msg = f"试用已结束（{TRIAL_DAYS} 天），请输入授权码继续使用"
    if code_note:
        msg = f"{code_note}。{msg}"
    return Status(False, "expired", msg, None, 0)


def activate(code: str) -> tuple[bool, str]:
    code = (code or "").strip()
    if not code:
        return False, "请先输入授权码"
    try:
        info = parse_code(code)
    except Exception as e:
        return False, str(e)
    if info["hwid5"] != _hwid5():
        return False, "该授权码不是本机的，请核对机器码"
    st = _ensure_first_run(_load())
    st["code"] = code
    _save(st)
    s = status()
    return s.ok, s.message


def deactivate() -> None:
    st = _load()
    st.pop("code", None)
    _save(st)
    _reg_del("code")


def contact() -> str:
    return CONTACT
