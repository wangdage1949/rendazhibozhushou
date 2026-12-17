# -*- coding: utf-8 -*-
r"""打「合并版」单一 exe —— 变脸已合入主程序。

用法（必须用 C:\Python312e\python.exe）：
    C:\Python312e\python.exe build_merged.py

原理（多轮实测得出的唯一可行配置）：
  PyQt5 / insightface / onnxruntime 三者不能靠 PyInstaller 静态收集：
    - 一起进模块图 → 分析子进程 DLL 冲突崩溃（SubprocessDiedError）
    - 只进 PYZ → 运行时 .pyd 初始化失败（0xC0000005）
  解法：三者全部「整包落盘 datas + 排除出模块图分析」，运行时按需从
  磁盘加载。变脸栈在 QApplication 之后也能完整 import（--selftest-face 验证）。

产物：输出\仁达直播配音助手_合并版.exe
      需与 models\（inswapper_128.onnx + buffalo_l\）一起交付客户。
"""
from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SPEC = ROOT / "spec" / "merge_final.spec"


def main() -> None:
    # 先关掉可能占用 exe 的进程，否则 PyInstaller 覆盖时 WinError 5
    for name in ("仁达直播配音助手_合并版.exe", "仁达直播配音助手.exe",
                 "合并验证.exe", "仁达变脸.exe"):
        subprocess.run(["taskkill", "/F", "/IM", name],
                       stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

    cmd = [sys.executable, "-m", "PyInstaller", "--noconfirm", "--clean",
           "--distpath", str(ROOT / "输出"),
           "--workpath", str(ROOT / "build_merge_final"),
           str(SPEC)]
    print(">>>", " ".join(cmd), flush=True)
    t0 = time.time()
    r = subprocess.run(cmd, cwd=str(ROOT))
    if r.returncode != 0:
        raise SystemExit(f"打包失败，退出码 {r.returncode}")
    exe = ROOT / "输出" / "仁达直播配音助手_合并版.exe"
    if exe.exists():
        print(f"\n✅ 合并版打包完成：{exe}  "
              f"({exe.stat().st_size/1024/1024:.0f} MB, "
              f"{(time.time()-t0)/60:.1f} 分钟)")
        print("   交付时须把 models\\ 目录与 exe 放同一级。")


if __name__ == "__main__":
    main()
