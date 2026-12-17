# -*- coding: utf-8 -*-
"""纯 Python Ed25519（RFC 8032），零第三方依赖。

为什么要自己实现
----------------
原来用 `cryptography` 库做验签，它在老 Mac 上没有预编译 wheel，pip 会退回
源码编译 —— 而编译需要 Rust 工具链和 OpenSSL 头文件，用户机器上都没有，
于是 `pip install` 直接失败，整个程序装不起来。

Ed25519 的算法本身很短（下面这些），用标准库的 hashlib 就够。纯 Python 实现
与 `cryptography`、`libsodium`、OpenSSL 的签名**字节级互通**，因为它们都遵循
同一份 RFC 8032。

性能：验签约 10~30ms（一次启动校验一次，用户感知不到）；签名约 20ms（注册机用）。

对外接口
--------
    public_from_seed(seed)          -> bytes(32)   由私钥种子推公钥
    sign(seed, msg)                 -> bytes(64)
    verify(pubkey, msg, signature)  -> bool
"""
from __future__ import annotations

import hashlib

__all__ = ["public_from_seed", "sign", "verify", "SEED_SIZE", "PUBLIC_SIZE", "SIGNATURE_SIZE"]

SEED_SIZE = 32
PUBLIC_SIZE = 32
SIGNATURE_SIZE = 64

# ---------------------------------------------------------------- 曲线参数
_P = 2 ** 255 - 19                          # 素域模数
_L = 2 ** 252 + 27742317777372353535851937790883648493   # 基点的阶
_D = -121665 * pow(121666, _P - 2, _P) % _P               # 曲线参数 d
_I = pow(2, (_P - 1) // 4, _P)                            # sqrt(-1)


def _sha512(data: bytes) -> bytes:
    return hashlib.sha512(data).digest()


def _inv(x: int) -> int:
    return pow(x, _P - 2, _P)


# ---------------------------------------------------------------- 点运算
#
# 用扩展坐标 (X, Y, Z, T)，x = X/Z, y = Y/Z, x*y = T/Z。
# 好处是整条标量乘只有最后一次求逆，比仿射坐标快一个数量级。

_IDENTITY = (0, 1, 1, 0)


def _add(P, Q):
    """点加（a = -1 的 twisted Edwards，add-2008-hwcd-3）"""
    X1, Y1, Z1, T1 = P
    X2, Y2, Z2, T2 = Q
    A = (Y1 - X1) * (Y2 - X2) % _P
    B = (Y1 + X1) * (Y2 + X2) % _P
    C = T1 * 2 * _D * T2 % _P
    D = Z1 * 2 * Z2 % _P
    E = B - A
    F = D - C
    G = D + C
    H = B + A
    return (E * F % _P, G * H % _P, F * G % _P, E * H % _P)


def _double(P):
    """倍点（dbl-2008-hwcd，a = -1）"""
    X1, Y1, Z1, _T1 = P
    A = X1 * X1 % _P
    B = Y1 * Y1 % _P
    C = 2 * Z1 * Z1 % _P
    D = -A % _P
    E = ((X1 + Y1) * (X1 + Y1) - A - B) % _P
    G = (D + B) % _P
    F = (G - C) % _P
    H = (D - B) % _P
    return (E * F % _P, G * H % _P, F * G % _P, E * H % _P)


def _scalar_mult(k: int, P):
    """k * P，二进制展开（double-and-add）"""
    Q = _IDENTITY
    for i in range(255, -1, -1):
        Q = _double(Q)
        if (k >> i) & 1:
            Q = _add(Q, P)
    return Q


def _encode(P) -> bytes:
    """点 -> 32 字节：低 255 位放 y，最高位放 x 的奇偶"""
    X, Y, Z, _T = P
    zi = _inv(Z)
    x = X * zi % _P
    y = Y * zi % _P
    return int.to_bytes(y | ((x & 1) << 255), 32, "little")


def _decode(s: bytes):
    """32 字节 -> 点；不是合法点时抛 ValueError"""
    if len(s) != 32:
        raise ValueError("点长度不对")
    n = int.from_bytes(s, "little")
    sign = (n >> 255) & 1
    y = n & ((1 << 255) - 1)
    if y >= _P:
        raise ValueError("y 越界")
    xx = (y * y - 1) * _inv(_D * y * y + 1) % _P
    x = pow(xx, (_P + 3) // 8, _P)
    if (x * x - xx) % _P != 0:
        x = x * _I % _P
    if (x * x - xx) % _P != 0:
        raise ValueError("不是曲线上的点")
    if (x & 1) != sign:
        x = _P - x
    return (x, y, 1, x * y % _P)


def _base_point():
    by = 4 * _inv(5) % _P
    # 由 y 反推 x（取偶数那个）
    xx = (by * by - 1) * _inv(_D * by * by + 1) % _P
    bx = pow(xx, (_P + 3) // 8, _P)
    if (bx * bx - xx) % _P != 0:
        bx = bx * _I % _P
    if bx & 1:
        bx = _P - bx
    return (bx, by, 1, bx * by % _P)


_BASE = _base_point()


def _clamp(h: bytes) -> int:
    """RFC 8032：私钥哈希前 32 字节的位修剪"""
    a = int.from_bytes(h[:32], "little")
    a &= (1 << 254) - 8
    a |= (1 << 254)
    return a


# ---------------------------------------------------------------- 对外接口

def public_from_seed(seed: bytes) -> bytes:
    """由 32 字节私钥种子算出 32 字节公钥"""
    if len(seed) != SEED_SIZE:
        raise ValueError("私钥种子必须是 32 字节")
    a = _clamp(_sha512(seed))
    return _encode(_scalar_mult(a, _BASE))


def sign(seed: bytes, msg: bytes) -> bytes:
    """用 32 字节种子签名，返回 64 字节签名"""
    if len(seed) != SEED_SIZE:
        raise ValueError("私钥种子必须是 32 字节")
    h = _sha512(seed)
    a = _clamp(h)
    prefix = h[32:]
    pub = _encode(_scalar_mult(a, _BASE))

    r = int.from_bytes(_sha512(prefix + msg), "little") % _L
    R = _encode(_scalar_mult(r, _BASE))
    k = int.from_bytes(_sha512(R + pub + msg), "little") % _L
    S = (r + k * a) % _L
    return R + S.to_bytes(32, "little")


def verify(pubkey: bytes, msg: bytes, signature: bytes) -> bool:
    """验签。任何异常（长度不对、点非法、S 越界）一律返回 False"""
    if len(pubkey) != PUBLIC_SIZE or len(signature) != SIGNATURE_SIZE:
        return False
    try:
        A = _decode(pubkey)
        R = _decode(signature[:32])
    except Exception:
        return False
    S = int.from_bytes(signature[32:], "little")
    if S >= _L:                       # 可延展性防护，RFC 8032 要求
        return False
    k = int.from_bytes(_sha512(signature[:32] + pubkey + msg), "little") % _L
    # 校验 S*B == R + k*A
    return _encode(_scalar_mult(S, _BASE)) == _encode(_add(R, _scalar_mult(k, A)))
