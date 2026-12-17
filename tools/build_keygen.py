# -*- coding: utf-8 -*-
"""打包注册机：python tools/build_keygen.py → 输出/注册机.exe"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from build_paths import FILE_KEYGEN, OUT, ensure_out, move_aside  # noqa: E402


def main() -> int:
    for d in ("build_keygen", "spec_keygen"):
        p = ROOT / d
        if p.exists():
            shutil.rmtree(p, ignore_errors=True)
    ensure_out()
    move_aside(FILE_KEYGEN)

    cmd = [
        sys.executable, "-m", "PyInstaller",
        "--noconfirm", "--clean", "--onefile", "--windowed",
        "--name", "注册机",
        "--icon", str(ROOT / "assets" / "app.ico"),
        "--paths", str(ROOT),
        "--add-data", f"{ROOT / 'assets'}{os.pathsep}assets",
        # 私钥只打进注册机，绝不进主程序
        "--add-data", f"{ROOT / 'license_private.key'}{os.pathsep}.",
        "--distpath", str(OUT),
        "--workpath", "build_keygen",
        "--specpath", "spec_keygen",
        "--hidden-import", "PyQt5.QtPrintSupport",
        str(ROOT / "tools" / "keygen.py"),
    ]
    print(">>>", " ".join(cmd))
    r = subprocess.run(cmd, cwd=str(ROOT))
    exe = FILE_KEYGEN
    if r.returncode == 0 and exe.exists():
        print(f"\n✅ 注册机：{exe}  ({exe.stat().st_size/1024/1024:.1f} MB)")
        return 0
    print("\n⚠ 打包失败")
    return 1


if __name__ == "__main__":
    sys.exit(main())
