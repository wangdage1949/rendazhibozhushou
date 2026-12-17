# -*- coding: utf-8 -*-
"""通用后台线程：把阻塞任务丢到线程里，结果用信号回主线程"""
from __future__ import annotations

import traceback
from typing import Any, Callable

from PyQt5.QtCore import QThread, pyqtSignal


def _friendly(e: Exception) -> str:
    """业务错误（RuntimeError）只给消息本身，别把 "RuntimeError:" 甩给用户看"""
    msg = str(e).strip() or "未知错误"
    if isinstance(e, RuntimeError):
        return msg
    return f"{type(e).__name__}: {msg}"


class Task(QThread):
    """用法：Task(fn, arg1, kw=1).start()"""

    ok = pyqtSignal(object)
    fail = pyqtSignal(str)
    note = pyqtSignal(str)

    def __init__(self, fn: Callable[..., Any], *args, parent=None, **kwargs):
        super().__init__(parent)
        self._fn = fn
        self._args = args
        self._kwargs = kwargs

    def run(self) -> None:
        try:
            result = self._fn(*self._args, **self._kwargs)
            self.ok.emit(result)
        except Exception as e:
            detail = _friendly(e)
            tb = traceback.format_exc()
            self.fail.emit(detail + "\n" + tb[-1200:])


class StreamTask(QThread):
    """流式任务：fn 接受 emit 回调"""

    delta = pyqtSignal(str)
    done = pyqtSignal(str)
    fail = pyqtSignal(str)

    def __init__(self, fn: Callable[..., str], parent=None):
        super().__init__(parent)
        self._fn = fn
        self._stop = False

    def stop(self) -> None:
        self._stop = True

    def should_stop(self) -> bool:
        return self._stop

    def run(self) -> None:
        try:
            out = self._fn(self.delta.emit, self.should_stop)
            self.done.emit(out or "")
        except Exception as e:
            self.fail.emit(_friendly(e))
