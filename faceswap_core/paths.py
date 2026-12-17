"""Shared path constants for the Deep-Live-Cam project."""

import os
import sys

if getattr(sys, "frozen", False):
    # 打包版：模型放 exe 同级 models/，客户可自行替换，不塞进 exe。
    ROOT_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
MODELS_DIR = os.path.join(ROOT_DIR, "models")
