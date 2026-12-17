# -*- coding: utf-8 -*-
"""打包函数：把源码打成 zip（含 macOS 一键构建脚本）

用法（在项目根目录）：
    python tools/make_package.py                  # 打 macOS 源码包
    python tools/make_package.py --with-data      # 连 data 一起打（含你的配置，慎用）
    python tools/make_package.py --out D:/xx.zip  # 指定输出路径

也可以在别的脚本里直接调用：
    from tools.make_package import zip_project
    zip_project("D:/仁达直播配音助手_macOS.zip")
"""
from __future__ import annotations

import os
import sys
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

# 只打这些（白名单），避免把 data / build / dist / __pycache__ 带进去
INCLUDE_FILES = [
    "main.py",
    "一键打包DMG.command",
    "build.py",
    "build_paths.py",
    "requirements.txt",
    "使用说明.md",
    "macOS打包说明.txt",
    "README.md",
]
INCLUDE_DIRS = ["core", "ui", "assets", "tools", "macos", "installer"]

# 这些扩展名一律跳过
SKIP_EXT = {".pyc", ".pyo", ".pyd", ".log", ".db", ".sqlite", ".sqlite3", ".jsonl", ".bak"}
# 这些文件名一律跳过（运行态数据）
SKIP_NAMES = {"config.json", "license.json", "license_key.txt",
              "license_private.key", "selftest.log", "crash.log",
              ".studio_state.json", "Thumbs.db", ".DS_Store"}
SKIP_DIRS = {"__pycache__", "data", "build", "dist", "dist_onefile", "build_onefile",
             "spec", "spec_onefile", "dist_keygen", "dist_setup", "dist_pkg",
             "dist_src", "输出", ".git", ".idea", ".vscode"}

EXECUTABLES = {"build_macos.sh", "build_dmg.sh", "make_package.sh",
               "一键生成DMG.command", "一键打包DMG.command"}


def _iter_files(include_data: bool = False):
    """产出 (绝对路径, zip 内相对路径)"""
    for name in INCLUDE_FILES:
        p = ROOT / name
        if p.is_file():
            yield p, name

    for d in INCLUDE_DIRS:
        base = ROOT / d
        if not base.is_dir():
            continue
        for path in sorted(base.rglob("*")):
            rel = path.relative_to(ROOT)
            if any(part in SKIP_DIRS for part in rel.parts):
                continue
            if path.is_dir():
                continue
            if path.suffix.lower() in SKIP_EXT:
                continue
            if path.name in SKIP_NAMES:
                continue
            yield path, str(rel).replace("\\", "/")

    if include_data:
        base = ROOT / "data"
        if base.is_dir():
            for path in sorted(base.rglob("*")):
                if path.is_file() and path.suffix.lower() not in SKIP_EXT:
                    yield path, str(path.relative_to(ROOT)).replace("\\", "/")


def _write(z: zipfile.ZipFile, abs_path: Path, arcname: str) -> None:
    data = abs_path.read_bytes()
    # 脚本必须是 LF 换行。CRLF 到 macOS 上会让 bash 把 \r 当成命令的一部分，
    # 报 "set: invalid option" / "syntax error near unexpected token" —— 用户踩过。
    if arcname.endswith((".sh", ".command")):
        data = data.replace(b"\r\n", b"\n")
    zi = zipfile.ZipInfo(arcname)
    zi.create_system = 3                      # unix，macOS 才认权限位
    mode = 0o755 if abs_path.name in EXECUTABLES else 0o644
    zi.external_attr = (mode << 16) | 0o600
    zi.compress_type = zipfile.ZIP_DEFLATED
    zi.date_time = time.localtime(max(abs_path.stat().st_mtime, 0))[:6]
    z.writestr(zi, data)


def zip_project(out_path: str | Path | None = None,
                include_data: bool = False,
                top_dir: str = "仁达直播配音助手") -> Path:
    """把项目打成 zip，返回 zip 路径"""
    if out_path is None:
        out_dir = ROOT / "输出"
        out_dir.mkdir(parents=True, exist_ok=True)
        out_path = out_dir / f"{top_dir}_macOS源码包_{time.strftime('%Y%m%d')}.zip"
    out = Path(out_path)
    out.parent.mkdir(parents=True, exist_ok=True)

    count = 0
    with zipfile.ZipFile(out, "w", zipfile.ZIP_DEFLATED, compresslevel=9) as z:
        for abs_path, rel in _iter_files(include_data):
            _write(z, abs_path, f"{top_dir}/{rel}")
            count += 1
        # 说明文件
        readme = (
            f"{top_dir} · macOS 源码包\n"
            f"打包时间：{time.strftime('%Y-%m-%d %H:%M:%S')}\n"
            f"文件数：{count}\n\n"
            "在 Mac 上构建（推荐）：\n"
            "  双击 macos/一键生成DMG.command\n"
            "  它会自动构建 .app 并打出 .dmg\n\n"
            "或者用终端：\n"
            "  cd 解压后的目录\n"
            "  bash macos/build_macos.sh --dmg\n\n"
            "产物：dist/仁达直播配音助手.app  和  dist/仁达直播配音助手_x.x.x.dmg\n"
            "（dmg 只能在 macOS 上生成，Windows 做不了）\n"
        )
        zi = zipfile.ZipInfo(f"{top_dir}/解压后先看我.txt")
        zi.create_system = 3
        zi.external_attr = (0o644 << 16) | 0o600
        z.writestr(zi, readme.encode("utf-8"))
        count += 1

    print(f"✅ 已生成 {out}（{count} 个文件，{out.stat().st_size/1024/1024:.1f} MB）")
    return out


def main() -> int:
    out = None
    include_data = "--with-data" in sys.argv
    for i, a in enumerate(sys.argv):
        if a == "--out" and i + 1 < len(sys.argv):
            out = sys.argv[i + 1]
    zip_project(out, include_data=include_data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
