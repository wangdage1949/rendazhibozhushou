# -*- coding: utf-8 -*-
"""把源码导出一个干净目录（方便日后查阅 / 二次开发）

用法：
    python tools/export_source.py                       # → 输出/源码/
    python tools/export_source.py --out D:/源码          # 指定目录

用的是和 zip 打包同一份白名单，所以两边内容一致。
"""
from __future__ import annotations

import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from tools.make_package import EXECUTABLES, _iter_files  # noqa: E402


def export(dest: str | Path) -> Path:
    out = Path(dest)
    if out.exists():
        shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True, exist_ok=True)

    count = 0
    for abs_path, rel in _iter_files(include_data=False):
        dst = out / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(abs_path, dst)
        count += 1

    readme = out / "说明.txt"
    readme.write_text(
        "仁达直播配音助手 · Python 源码\n"
        f"文件数：{count}\n\n"
        "目录说明：\n"
        "  main.py            程序入口（--selftest 可自检）\n"
        "  core/              核心逻辑：语音合成、克隆、模型调用、播放引擎、授权、PPT\n"
        "  ui/                界面：5 个页面 + 主题 + 授权弹窗\n"
        "  installer/         Windows 安装程序\n"
        "  tools/             打包脚本（build_keygen / build_installer / make_package / export_source）\n"
        "  macos/             macOS 构建脚本（build_macos.sh / build_dmg.sh）\n"
        "  assets/            图标\n"
        "  build.py           Windows 打包入口\n"
        "  requirements.txt   依赖\n\n"
        "跑起来：pip install -r requirements.txt && python main.py\n",
        encoding="utf-8")
    count += 1
    print(f"✅ 已导出 {count} 个文件到 {out}")
    return out


def main() -> int:
    out = None
    for i, a in enumerate(sys.argv):
        if a == "--out" and i + 1 < len(sys.argv):
            out = sys.argv[i + 1]
    export(out or (ROOT / "输出" / "源码"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
