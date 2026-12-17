# -*- coding: utf-8 -*-
"""代理选择：给客户一份「选一下就行」的列表，不用手输地址"""
from __future__ import annotations

import socket

import requests

# (显示名, 地址)
PRESETS: list[tuple[str, str]] = [
    ("不使用代理（直连）", ""),
    ("Clash / Clash for Windows", "http://127.0.0.1:7890"),
    ("Clash Verge / Mihomo", "http://127.0.0.1:7897"),
    ("v2rayN（HTTP）", "http://127.0.0.1:10809"),
    ("v2rayN（SOCKS5）", "socks5://127.0.0.1:10808"),
    ("Shadowsocks / SSR", "socks5://127.0.0.1:1080"),
    ("Surge / Stash", "http://127.0.0.1:6152"),
    ("Quantumult X", "http://127.0.0.1:6152"),
    ("自建 HTTP 代理", "http://127.0.0.1:8888"),
]

# 常见本地代理端口，用于自动探测
_COMMON_PORTS = [7890, 7891, 7897, 10809, 10808, 1080, 6152, 8889, 8888, 8080, 20171, 33210]


def normalize(url: str) -> str:
    u = (url or "").strip()
    if not u:
        return ""
    if "://" not in u:
        u = "http://" + u
    return u


def to_requests(url: str) -> dict | None:
    u = normalize(url)
    if not u:
        return None
    return {"http": u, "https": u}


def detect_system() -> str:
    """读取 Windows 系统代理设置"""
    try:
        import winreg
        key = r"Software\Microsoft\Windows\CurrentVersion\Internet Settings"
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, key) as k:
            enabled, _ = winreg.QueryValueEx(k, "ProxyEnable")
            if not enabled:
                return ""
            server, _ = winreg.QueryValueEx(k, "ProxyServer")
        server = str(server)
        if "=" in server:           # 形如 http=127.0.0.1:7890;https=...
            parts = dict(p.split("=", 1) for p in server.split(";") if "=" in p)
            server = parts.get("https") or parts.get("http") or ""
        return normalize(server)
    except Exception:
        return ""


def scan_local_ports(timeout: float = 0.25) -> list[int]:
    """探测本机正在监听的常见代理端口"""
    alive = []
    for port in _COMMON_PORTS:
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.settimeout(timeout)
        try:
            if s.connect_ex(("127.0.0.1", port)) == 0:
                alive.append(port)
        except Exception:
            pass
        finally:
            s.close()
    return alive


def guess_best() -> str:
    """自动挑一个可用的代理：系统代理 > 本机监听端口"""
    sys_p = detect_system()
    if sys_p:
        return sys_p
    alive = scan_local_ports()
    if not alive:
        return ""
    for port in alive:
        for _name, url in PRESETS:
            if url and f":{port}" in url:
                return url
    return f"http://127.0.0.1:{alive[0]}"


def test(url: str, timeout: float = 8.0) -> tuple[bool, str]:
    """测试代理能否访问国际网络"""
    proxies = to_requests(url)
    try:
        r = requests.get("https://www.gstatic.com/generate_204",
                         proxies=proxies, timeout=timeout)
        if r.status_code in (204, 200):
            return True, "代理可用，可以访问国际模型"
        return True, f"代理可连通（HTTP {r.status_code}）"
    except Exception as e:
        # 再试一次 openai，能连上也算通
        try:
            r = requests.get("https://api.openai.com/v1/models",
                             proxies=proxies, timeout=timeout)
            return True, f"代理可连通（HTTP {r.status_code}）"
        except Exception:
            return False, f"连不上：{type(e).__name__}"


def label_of(url: str) -> str:
    u = normalize(url)
    if not u:
        return PRESETS[0][0]
    for name, pu in PRESETS:
        if normalize(pu) == u:
            return name
    return f"自定义：{u}"
