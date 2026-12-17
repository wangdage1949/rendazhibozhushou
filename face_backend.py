# -*- coding: utf-8 -*-
"""变脸工作进程（无 Qt）。

由主程序 exe 以 `--face-backend` 参数启动，专门跑 insightface/onnxruntime。
必须在完全不加载 PyQt5 的环境里运行 —— 两者同进程的 DLL 冲突会导致
import onnxruntime 时 0xC0000005 进程级崩溃（多轮实测确认）。

自己开摄像头、用 OpenCV 窗口显示，不回传帧给 GUI（避免大帧 IPC）。
GUI 主程序只负责启动/停止本进程、传参数。
"""
from __future__ import annotations

import sys
import time
import traceback
from pathlib import Path


def _base() -> Path:
    return Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) \
        else Path(__file__).resolve().parent


def _log(msg: str) -> None:
    try:
        with open(_base() / "变脸后端.log", "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")
    except Exception:
        pass


def _setup_backend(gpu: int = 0) -> None:
    """配置推理后端。与 GUI 页 _resolve_providers 保持一致。"""
    import faceswap_core.globals as G
    try:
        import onnxruntime as ort
        avail = ort.get_available_providers()
    except Exception:
        avail = []
    prov = ["CPUExecutionProvider"]
    for p in ("DmlExecutionProvider", "CUDAExecutionProvider"):
        if p in avail:
            prov = [(p, {"device_id": int(gpu)}), "CPUExecutionProvider"]
            break
    G.execution_providers = prov
    G.det_size = 640
    G.opacity = 1.0
    G.many_faces = False
    G.map_faces = False
    G.simple_map = {}
    _log(f"后端 providers={prov}")


def _pick_source(analyser, path: str) -> object | None:
    import cv2
    import numpy as np
    from faceswap_core.face_analyser import get_one_face
    if not path or not Path(path).exists():
        _log(f"源脸路径不存在: {path}")
        return None
    img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        _log("源脸图片读不出来")
        return None
    face = get_one_face(img)
    if face is None:
        _log("源脸没检测到人脸")
        return None
    return face


def run_backend() -> int:
    import cv2
    import numpy as np
    _log("=" * 40)
    _log(f"frozen={getattr(sys,'frozen',False)} python={sys.version.split()[0]} "
         f"MEIPASS={getattr(sys,'_MEIPASS',None)}")

    # 参数： --face-backend <源脸路径> <模式:single|same> <gpu> [camera]
    args = [a for a in sys.argv[1:] if a != "--face-backend"]
    source_path = args[0] if len(args) > 0 else ""
    mode = args[1] if len(args) > 1 else "single"
    try:
        gpu = int(args[2]) if len(args) > 2 else 0
    except ValueError:
        gpu = 0
    try:
        camera = int(args[3]) if len(args) > 3 else 0
    except ValueError:
        camera = 0
    many = (mode == "same")
    _log(f"参数 source={source_path} mode={mode} gpu={gpu} cam={camera}")

    # 必须先探针 onnxruntime，失败立即回报
    try:
        import onnxruntime as ort
        _log(f"onnxruntime OK {ort.__version__} {ort.get_available_providers()}")
    except Exception:
        _log("onnxruntime FAIL:\n" + traceback.format_exc())
        return 1

    _setup_backend(gpu)
    from faceswap_core.face_analyser import get_face_analyser, get_many_faces, get_one_face
    from faceswap_core.processors.frame import face_swapper as fs

    _log("正在加载人脸模型…")
    try:
        analyser = get_face_analyser()
        fs.get_face_swapper()
        _log("模型加载完成")
    except Exception:
        _log("模型加载失败:\n" + traceback.format_exc())
        return 1

    src = _pick_source(analyser, source_path)
    if src is None:
        _log("没有源脸，退出")
        return 1
    _log("源脸已设置")

    cap = cv2.VideoCapture(camera, cv2.CAP_DSHOW)
    if not cap.isOpened():
        cap = cv2.VideoCapture(camera)
    if not cap.isOpened():
        _log(f"摄像头 {camera} 打不开")
        return 1

    _log(f"开始运行（模式={'多人同脸' if many else '单人'}，窗口按 Q 退出）")
    try:
        while True:
            ok, frame = cap.read()
            if not ok:
                break
            try:
                if many:
                    faces = get_many_faces(frame)
                    out = frame
                    for tf in (faces or []):
                        out = fs.swap_face(src, tf, out)
                else:
                    tf = get_one_face(frame)
                    out = fs.swap_face(src, tf, frame) if tf is not None else frame
            except Exception:
                _log("换脸异常:\n" + traceback.format_exc())
                out = frame
            cv2.imshow("RenDa Face Swap", out)
            if (cv2.waitKey(1) & 0xFF) in (ord("q"), ord("Q"), 27):
                break
    finally:
        cap.release()
        cv2.destroyAllWindows()
        _log("已退出")
    return 0


if __name__ == "__main__":
    try:
        sys.exit(run_backend())
    except Exception:
        _log("启动失败:\n" + traceback.format_exc())
        raise
