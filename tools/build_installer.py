# -*- coding: utf-8 -*-
"""打包 Windows 安装程序：python tools/build_installer.py

产物：输出/仁达直播配音助手_安装程序.exe
前置：先跑 build.py 生成 输出/仁达直播配音助手_免安装版/
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from build_paths import APP, DIR_PORTABLE, FILE_SETUP, OUT, ensure_out, move_aside  # noqa: E402

SETUP_NAME = FILE_SETUP.stem


def main() -> int:
    app_dir = DIR_PORTABLE
    if not (app_dir / f"{APP}.exe").exists():
        print(f"❌ 先运行 build.py 生成 {app_dir}")
        return 1
    ensure_out()

    for d in ("build_setup", "spec_setup"):
        p = ROOT / d
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)
    move_aside(FILE_SETUP)

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", SETUP_NAME,
        "--icon", str(ROOT / "assets" / "app.ico"),
        "--paths", str(ROOT),
        "--add-data", f"{ROOT / 'assets'}{os.pathsep}assets",
        "--add-data", f"{app_dir}{os.pathsep}_app",
        "--hidden-import", "win32com.client",
        "--hidden-import", "win32com.shell",
        "--hidden-import", "pythoncom",
        "--hidden-import", "pywintypes",
        "--exclude-module", "numpy",
        "--exclude-module", "pandas",
        "--distpath", str(OUT),
        "--workpath", "build_setup",
        "--specpath", "spec_setup",
        str(ROOT / "installer" / "setup_gui.py"),
    ]
    print(">>>", " ".join(cmd))
    r = subprocess.run(cmd, cwd=str(ROOT))
    exe = FILE_SETUP
    if r.returncode == 0 and exe.exists():
        print(f"\n✅ 安装程序：{exe}  ({exe.stat().st_size/1024/1024:.1f} MB)")
        return 0
    print("\n⚠ 打包失败")
    return 1


if __name__ == "__main__":
    sys.exit(main())
