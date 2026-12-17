# -*- coding: utf-8 -*-
"""打包路径统一配置：所有产物都放进项目根下的「输出」目录"""
from __future__ import annotations

import shutil
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent

# 程序名（改这里，所有脚本跟着变）
APP = "仁达直播配音助手"

# 统一输出目录
OUT = ROOT / "输出"

# 各产物路径
DIR_PORTABLE = OUT / APP                        # 免安装版（内含 APP.exe + _internal）
FILE_ONE = OUT / f"{APP}_单文件版.exe"          # 单文件版
FILE_SETUP = OUT / f"{APP}_安装程序.exe"        # Windows 安装程序
FILE_KEYGEN = OUT / "注册机.exe"                # 注册机
DIR_SRC = OUT / "源码"                          # Python 源码目录
DIR_ZIP = OUT                                   # macOS 源码包 zip 放输出根


def ensure_out() -> Path:
    OUT.mkdir(parents=True, exist_ok=True)
    return OUT


def move_aside(p: Path) -> None:
    """删掉旧产物。

    ⚠️ 只用于单个文件。整个目录（几百个文件）的删除会被安全策略拦，
    所以目录形态的产物一律「原地覆盖」，不做挪动。
    """
    if not p.exists():
        return
    try:
        if p.is_dir():
            shutil.rmtree(p, ignore_errors=True)
        else:
            p.unlink()
    except Exception as e:
        print(f"清理 {p.name} 失败（继续）：{e}")
