# -*- coding: utf-8 -*-
"""原 modules/core.py 的替身。

原文件会 import PySide6 的 ui，跟配音助手的 PyQt5 冲突。
换脸后端只需要 update_status 这一个函数，所以这里给个不依赖 Qt 的桩。
"""
from __future__ import annotations

from typing import Any, Optional

# 由页面注入：接收 (文本, 模块名) 的回调
_STATUS_SINK: Optional[Any] = None


def set_status_sink(fn) -> None:
    global _STATUS_SINK
    _STATUS_SINK = fn


def update_status(text: str, module_name: Optional[str] = None) -> None:
    msg = f"[{module_name}] {text}" if module_name else str(text)
    sink = _STATUS_SINK
    if sink is not None:
        try:
            sink(msg)
            return
        except Exception:
            pass
    print(msg)


def destroy(to_quit: bool = True) -> None:
    pass
