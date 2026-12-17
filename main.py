# -*- coding: utf-8 -*-
"""仁达直播配音助手 - 程序入口"""
from __future__ import annotations

import os
import sys
import time
import traceback
from pathlib import Path


# 必须留在模块级，否则被 GC 后 DLL 目录注册失效
_DLL_DIR_HANDLES: list = []


def _write_startup_diag() -> None:
    """打包版启动时把 onnxruntime 的导入结果写进日志。

    冻结环境下 insightface 会把 onnxruntime 的 ImportError 吞成一句话，
    看不到真因。这里单独试一次，把完整 traceback 落盘到 exe 旁边，
    用户把 启动诊断.log 发回来就能定位。
    """
    if not getattr(sys, "frozen", False):
        return
    base = Path(sys.executable).resolve().parent
    diag_path = base / "启动诊断.log"
    # 逐步落盘：进程级崩溃（0xC0000005）时 try/except 抓不到，
    # 只有每步立即写文件才能看到崩在哪一步。
    def _w(msg: str) -> None:
        try:
            with open(diag_path, "a", encoding="utf-8") as _f:
                _f.write(msg + "\n")
        except Exception:
            pass
    try:
        _w("=== 启动诊断开始 ===")
        _w(f"frozen={getattr(sys, 'frozen', False)} python={sys.version.split()[0]} "
           f"MEIPASS={getattr(sys, '_MEIPASS', None)}")
        # onefile：_MEIPASS 本来就在 sys.path，整包落盘的 onnxruntime
        # 由默认导入器直接找到 —— 零干预（独立变脸版就是这么成功的）。
        # onedir：依赖在 _internal，需补 sys.path + DLL 目录（句柄保引用）。
        if not getattr(sys, "_MEIPASS", None):
            internal = base / "_internal"
            if internal.is_dir() and str(internal) not in sys.path:
                sys.path.insert(0, str(internal))
            for _d in (internal, internal / "onnxruntime" / "capi"):
                try:
                    if _d.is_dir():
                        _DLL_DIR_HANDLES.append(os.add_dll_directory(str(_d)))
                        _w(f"add_dll_directory OK: {_d}")
                except Exception as _e:
                    _w(f"add_dll_directory 失败: {_d} {_e}")

        _w("即将 import onnxruntime ...")
        try:
            import onnxruntime as _ort
            _w(f"onnxruntime OK {_ort.__version__} "
               f"{_ort.get_available_providers()}")
        except Exception:
            _w("onnxruntime FAIL:\n" + traceback.format_exc())
        # 逐个加载 onnxruntime 的 DLL，定位到底哪个初始化失败
        try:
            import ctypes
            capi = base / "_internal" / "onnxruntime" / "capi"
            for nm in ("DirectML.dll", "onnxruntime_providers_shared.dll",
                       "onnxruntime.dll", "onnxruntime_pybind11_state.pyd"):
                fp = capi / nm
                if not fp.exists():
                    _w(f"  {nm}: 文件不存在")
                    continue
                _w(f"  即将 WinDLL: {nm}")
                try:
                    ctypes.WinDLL(str(fp))
                    _w(f"  {nm}: 加载 OK")
                except Exception as e3:
                    _w(f"  {nm}: 失败 {type(e3).__name__}: {e3}")
        except Exception:
            _w("DLL 逐个检查异常:\n" + traceback.format_exc())

        _w("即将 import insightface ...")
        try:
            import insightface as _if
            _w(f"insightface OK {_if.__version__}")
        except Exception:
            _w("insightface FAIL:\n" + traceback.format_exc())
        _w("=== 诊断完成 ===")
    except Exception:
        pass


_write_startup_diag()


def _asset(name: str) -> Path | None:
    """兼容源码运行与 PyInstaller 打包（数据在 _internal/assets）"""
    bases = []
    if getattr(sys, "_MEIPASS", None):
        bases.append(Path(sys._MEIPASS))
    bases.append(_base_dir())
    for b in bases:
        p = b / "assets" / name
        if p.exists():
            return p
    return None


def _base_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


sys.path.insert(0, str(_base_dir()))


def _selftest() -> int:
    """命令行自检：仁达直播配音助手.exe --selftest"""
    lines = []
    ok = True
    try:
        from core.config import data_dir
        lines.append(f"数据目录：{data_dir()}")
    except Exception as e:
        lines.append(f"配置模块失败：{e}")
        ok = False
        data_dir = None

    try:
        from core.voices import VOICES
        lines.append(f"内置音色：{len(VOICES)} 个")
    except Exception as e:
        lines.append(f"音色模块失败：{e}")
        ok = False

    try:
        from core import llm
        lines.append(f"模型服务商：{len(llm.PROVIDERS)} 家 / {llm.MODEL_COUNT} 个模型")
    except Exception as e:
        lines.append(f"模型模块失败：{e}")
        ok = False

    try:
        from core.tts import synth_edge
        p = synth_edge("自检通过，语音合成正常。", "xiaoxiao_warm")
        lines.append(f"语音合成：OK（{p.name}, {p.stat().st_size} 字节）")
    except Exception as e:
        lines.append(f"语音合成：失败（{type(e).__name__}: {e}）")
        ok = False

    try:
        from PyQt5.QtMultimedia import QMediaPlayer
        lines.append("多媒体播放器：可用")
    except Exception as e:
        lines.append(f"多媒体播放器：失败（{e}）")
        ok = False

    try:
        from core import license as lic
        s = lic.status()
        lines.append(f"授权密钥：{'已加载' if lic.has_key() else '缺失 license_key.txt（无法校验授权码）'}")
        lines.append(f"授权状态：{s.mode}（{s.message}）")
        lines.append(f"本机机器码：{lic.machine_code()}")
        lines.append(f"客服联系方式：{lic.CONTACT}")
    except Exception as e:
        lines.append(f"授权模块失败：{e}")
        ok = False

    try:
        from core.attachments import extract  # noqa: F401
        import docx, pypdf, openpyxl  # noqa: F401
        lines.append("附件解析：可用（docx / pdf / xlsx / pptx）")
    except Exception as e:
        lines.append(f"附件解析：失败（{e}）")
        ok = False

    try:
        from core.pptx_builder import build as build_ppt
        from core.dialogue import parse_script
        demo = {"title": "自检", "subtitle": "检查 PPT 排版",
                "slides": [{"title": "第一页", "bullets": ["要点一", "要点二"], "notes": ""}]}
        out = build_ppt(demo, Path("_selftest.pptx"))
        size = out.stat().st_size
        out.unlink(missing_ok=True)
        turns, spk = parse_script("【A】你好\n【B】你好呀")
        lines.append(f"PPT 生成：可用（{size} 字节）")
        lines.append(f"对话解析：可用（{len(turns)} 句 / 角色 {spk}）")
    except Exception as e:
        lines.append(f"PPT / 对话：失败（{e}）")
        ok = False

    text = ("\n".join(lines) + "\n" + ("结果：全部通过" if ok else "结果：存在问题"))
    try:
        if data_dir is not None:
            (data_dir() / "selftest.log").write_text(text, encoding="utf-8")
    except Exception:
        pass
    print(text)
    return 0 if ok else 1


def _selftest_face() -> int:
    """Qt 初始化后 import 变脸栈，写日志。验证 GUI 内变脸是否可行。"""
    base = Path(sys.executable).resolve().parent
    log = base / "变脸自检.log"
    def _w(m: str) -> None:
        try:
            with open(log, "a", encoding="utf-8") as f:
                f.write(m + "\n")
        except Exception:
            pass
    _w(f"=== 变脸自检 {time.strftime('%H:%M:%S')} ===")
    # 与 main() 的真实启动顺序一致：onnxruntime 必须在 QApplication 之前导入。
    # 反过来（先 Qt 再 ort）会报 onnxruntime_pybind11_state DLL 初始化失败，
    # 自检会误报——之前就是这样把好环境判成坏的。
    try:
        import onnxruntime  # noqa: F401
        _w("预导入 onnxruntime OK")
    except Exception:
        _w("预导入 onnxruntime FAIL:\n" + traceback.format_exc())
    try:
        from PyQt5.QtWidgets import QApplication
        app = QApplication(sys.argv)
        _w("QApplication OK")
    except Exception:
        _w("QApplication FAIL:\n" + traceback.format_exc())
    for name, fn in (
        ("onnxruntime", lambda: __import__("onnxruntime")),
        ("onnx", lambda: __import__("onnx")),
        ("insightface.app", lambda: __import__("insightface.app", fromlist=["FaceAnalysis"])),
        ("faceswap_core.face_analyser",
         lambda: __import__("faceswap_core.face_analyser", fromlist=["get_face_analyser"])),
        ("faceswap_core.processors.frame.face_swapper",
         lambda: __import__("faceswap_core.processors.frame.face_swapper", fromlist=["swap_face"])),
        ("faceswap_core.hair_styler",
         lambda: __import__("faceswap_core.hair_styler", fromlist=["apply_hair"])),
        ("faceswap_core.outfit_styler",
         lambda: __import__("faceswap_core.outfit_styler", fromlist=["apply_outfit"])),
        ("ui.page_face",
         lambda: __import__("ui.page_face", fromlist=["PageFace"])),
    ):
        try:
            m = fn()
            _w(f"{name} OK")
        except Exception:
            _w(f"{name} FAIL:\n" + traceback.format_exc())
    # 真正跑一次发型贴片，确认三档都能在打包环境里工作
    try:
        import numpy as np
        from faceswap_core.hair_styler import apply_hair
        class _F: pass
        f = _F(); f.bbox = np.array([200, 120, 380, 340])
        frame = np.full((480, 640, 3), 180, np.uint8)
        for s in ("short", "medium", "long"):
            out = apply_hair(frame.copy(), [f], s, "brown")
            _w(f"hair {s}: 改变像素 {int(np.count_nonzero(np.any(out != frame, axis=2)))}")
    except Exception:
        _w("hair apply FAIL:\n" + traceback.format_exc())
    try:
        from faceswap_core.outfit_styler import apply_outfit
        class _F2: pass
        f2 = _F2(); f2.bbox = np.array([220, 120, 200, 240])
        frame2 = np.full((480, 640, 3), 150, np.uint8)
        for s in ("tshirt", "shirt", "suit"):
            out = apply_outfit(frame2.copy(), [f2], s, "blue")
            _w(f"outfit {s}: 改变像素 {int(np.count_nonzero(np.any(out != frame2, axis=2)))}")
    except Exception:
        _w("outfit apply FAIL:\n" + traceback.format_exc())
    # 真实复现「点开始变脸」时 _start 读取的全部控件，抓 cb_pro 这类笔误
    try:
        from ui.page_face import PageFace
        pg = PageFace()
        reads = {}
        for name in ("cb_mode", "cb_cam", "cb_res", "cb_prov", "cb_gpu",
                     "cb_enh", "cb_hair", "cb_hair_color",
                     "cb_outfit", "cb_outfit_color"):
            reads[name] = getattr(pg, name).currentData()
        _w(f"_start控件读取 OK: {reads}")
    except Exception:
        _w("_start控件读取 FAIL:\n" + traceback.format_exc())
    _w("=== 完成 ===")
    return 0


def _diag_face() -> int:
    """贴片诊断：用真实图片检测人脸 → 跑发型/上衣 → 写日志 + 结果图。

    覆盖用户真实路径里的每一环：模型加载、人脸检测、bbox 坐标、
    apply_hair/apply_outfit 是否真的改动像素。日志和结果图都写到 exe 同级。
    """
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) \
        else Path(__file__).resolve().parent
    log = base / "贴片诊断.log"
    def _w(m: str) -> None:
        try:
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"[{time.strftime('%H:%M:%S')}] {m}\n")
        except Exception:
            pass
    _w("=== 贴片诊断开始 ===")
    swap_fail = False
    try:
        import cv2
        import numpy as np
        # 找测试图：exe 同级 → assets/cache → 源码目录
        import glob
        search_dirs = [str(base), str(base / "assets" / "cache"),
                       str(base.parent / "assets" / "cache")]
        if getattr(sys, "_MEIPASS", None):
            search_dirs.insert(1, str(Path(sys._MEIPASS) / "assets" / "cache"))
        pic = None
        for d in search_dirs:
            for p in sorted(glob.glob(str(Path(d) / "*.jpg")) +
                            glob.glob(str(Path(d) / "*.png"))):
                if "诊断结果" in Path(p).name:
                    continue
                try:
                    if np.fromfile(p, dtype=np.uint8).size > 8000:
                        pic = p
                        break
                except Exception:
                    pass
            if pic:
                break
        if not pic:
            _w("没找到测试图片（放一张人脸照片到 exe 同级命名 源脸测试.jpg）")
            return 1
        _w(f"测试图: {pic}")
        img = cv2.imdecode(np.fromfile(pic, dtype=np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            _w("图片解码失败")
            return 1
        _w(f"图片尺寸: {img.shape}")

        import faceswap_core.globals as G
        prov = ("DmlExecutionProvider" if "DmlExecutionProvider"
                in __import__("onnxruntime").get_available_providers()
                else "CPUExecutionProvider")
        G.execution_providers = [(prov, {"device_id": 0}), "CPUExecutionProvider"] \
            if prov == "DmlExecutionProvider" else ["CPUExecutionProvider"]
        G.det_size = 640
        from faceswap_core.face_analyser import get_face_analyser, get_many_faces
        get_face_analyser()
        faces = get_many_faces(img)
        _w(f"检测到人脸数: {len(faces) if faces else 0}")
        if not faces:
            _w("没检测到人脸，贴片跳过（这是画面无效果的常见原因）")
            return 1
        _w(f"第1张脸 bbox(xyxy)={[round(float(v), 1) for v in faces[0].bbox]}")

        # 真实换脸推理校验：确认打包环境里 inswapper 模型能加载、swap_face 真改像素。
        # 这是「开始变脸」按钮最终走的核心路径，不能只靠 import 通过就下结论。
        swap_fail = False
        try:
            from faceswap_core.face_analyser import get_one_face
            from faceswap_core.processors.frame import face_swapper as fs
            sw_model = fs.get_face_swapper()
            _w(f"face_swapper 模型加载: {'OK' if sw_model is not None else 'FAIL'}")
            if sw_model is None:
                swap_fail = True
            src_face = None
            src_pic = None
            for d in search_dirs:
                for p in sorted(glob.glob(str(Path(d) / "*.jpg")) +
                                glob.glob(str(Path(d) / "*.png"))):
                    if p == pic or "诊断结果" in Path(p).name:
                        continue
                    try:
                        if np.fromfile(p, dtype=np.uint8).size <= 8000:
                            continue
                        im2 = cv2.imdecode(np.fromfile(p, dtype=np.uint8),
                                           cv2.IMREAD_COLOR)
                        if im2 is None:
                            continue
                        sf = get_one_face(im2)
                        if sf is not None:
                            src_face = sf
                            src_pic = p
                            break
                    except Exception:
                        pass
                if src_face is not None:
                    break
            if src_face is None:
                src_face = faces[0]
                _w("未找到第二张有脸图，改用同一张脸做 swap_face 推理校验")
            else:
                _w(f"源脸图: {src_pic}")
            base_swap = img.copy()
            out_swap = fs.swap_face(src_face, faces[0], img.copy())
            diff_swap = int(np.count_nonzero(np.any(out_swap != base_swap, axis=2)))
            _w(f"swap_face 真实推理改动像素: {diff_swap}")
            if diff_swap <= 0:
                _w("swap_face 未改动像素（换脸未生效）")
                swap_fail = True
            swap_img = base / "换脸诊断结果.png"
            cv2.imencode(".png", out_swap)[1].tofile(str(swap_img))
            _w(f"换脸结果图已保存: {swap_img}")
        except Exception:
            _w("swap_face 诊断异常:\n" + traceback.format_exc())
            swap_fail = True

        from faceswap_core.hair_styler import apply_hair
        from faceswap_core.outfit_styler import apply_outfit
        for style in ("short", "medium", "long"):
            out = apply_hair(img.copy(), faces[:1], style, "black")
            diff = int(np.count_nonzero(np.any(out != img, axis=2)))
            _w(f"发型 {style}/black 改动像素: {diff}")
        for style in ("tshirt", "shirt", "suit"):
            out = apply_outfit(img.copy(), faces[:1], style, "black")
            diff = int(np.count_nonzero(np.any(out != img, axis=2)))
            _w(f"上衣 {style}/black 改动像素: {diff}")

        result = apply_outfit(apply_hair(img.copy(), faces[:1], "long", "black"),
                              faces[:1], "tshirt", "black")
        out_img = base / "贴片诊断结果.png"
        cv2.imencode(".png", result)[1].tofile(str(out_img))
        _w(f"结果图已保存: {out_img}")
    except Exception:
        _w("诊断异常:\n" + traceback.format_exc())
        swap_fail = True
    _w("=== 完成 ===" + ("（换脸失败）" if swap_fail else "（换脸正常）"))
    return 1 if swap_fail else 0


def _diag_live() -> int:
    """实拍诊断：用真实摄像头跑 SwapWorker（= 点「开始变脸」的路径），写日志。

    需要本机有摄像头。跑约 5 秒，统计出帧数、状态、错误；出帧 >= 5 且出现
    「运行中」且无失败状态 → 返回 0。
    """
    base = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) \
        else Path(__file__).resolve().parent
    log = base / "实拍诊断.log"
    def _w(m: str) -> None:
        try:
            with open(log, "a", encoding="utf-8") as f:
                f.write(f"[{time.strftime('%H:%M:%S')}] {m}\n")
        except Exception:
            pass
    _w("=== 实拍诊断开始 ===")
    try:
        # 与 main() 顺序一致：先 ort 再 Qt，避免 DLL 冲突
        try:
            import onnxruntime  # noqa: F401
        except Exception:
            _w("预导入 onnxruntime FAIL:\n" + traceback.format_exc())
        from PyQt5.QtWidgets import QApplication
        app = QApplication.instance() or QApplication(sys.argv)
        import cv2  # noqa: F401
        import numpy as np
        import glob
        search_dirs = [str(base), str(base / "assets" / "cache"),
                       str(base.parent / "assets" / "cache")]
        if getattr(sys, "_MEIPASS", None):
            search_dirs.insert(1, str(Path(sys._MEIPASS) / "assets" / "cache"))
        src = None
        for d in search_dirs:
            for p in sorted(glob.glob(str(Path(d) / "*.jpg")) +
                            glob.glob(str(Path(d) / "*.png"))):
                if "诊断结果" in Path(p).name:
                    continue
                try:
                    if np.fromfile(p, dtype=np.uint8).size > 8000:
                        src = p
                        break
                except Exception:
                    pass
            if src:
                break
        if not src:
            _w("没找到源脸测试图")
            return 1
        _w(f"源脸图: {src}")
        from ui.page_face import SwapWorker, MODE_SINGLE
        st = {"frames": 0, "running": False, "err": []}
        w = SwapWorker(camera_index=0, width=640, height=480,
                       source_path=src, mode=MODE_SINGLE, mirror=False,
                       provider="auto", enhancer="none", gpu=0,
                       hair="none", hair_color="none",
                       outfit="none", outfit_color="none")
        def _on_frame(_img):
            st["frames"] += 1
        def _on_status(msg):
            _w(f"状态: {msg}")
            if "运行中" in msg:
                st["running"] = True
            if any(k in msg for k in ("失败", "打不开", "异常", "没加载成功", "中断")):
                st["err"].append(msg)
        w.frame_ready.connect(_on_frame)
        w.status.connect(_on_status)
        w.start()
        # 模型加载可能要好几秒，不能从 start() 起算固定定时器；
        # 以「运行中」出现为起点，跑满 6 秒或收够 15 帧即停。
        t0 = time.time()
        t_run = None
        while time.time() - t0 < 30:
            app.processEvents()
            if st["running"] and t_run is None:
                t_run = time.time()
            if st["frames"] >= 15:
                break
            if t_run is not None and time.time() - t_run > 6:
                break
            time.sleep(0.02)
        w.stop()
        t1 = time.time()
        while w.isRunning() and time.time() - t1 < 5:
            app.processEvents()
            time.sleep(0.02)
        if w.isRunning():
            w.terminate()
            w.wait(1000)
        _w(f"出帧数: {st['frames']} · 运行中: {st['running']} · 错误数: {len(st['err'])}")
        ok = st["frames"] >= 5 and st["running"] and not st["err"]
        _w("=== 完成 ===" + ("（实拍正常）" if ok else "（实拍异常）"))
        return 0 if ok else 1
    except Exception:
        _w("实拍诊断异常:\n" + traceback.format_exc())
        return 1


def _install_crash_guard() -> None:
    """界面回调里抛异常时，PyQt 默认会直接 abort（窗口一闪就没了）。
    这里接管：写 crash.log + 弹一次提示，程序继续可用。
    另外开 faulthandler，原生崩溃（0xc0000409 之类）也能留下调用栈。
    """
    _orig = sys.excepthook
    shown = {"done": False}

    # 原生崩溃兜底：Qt 内部 abort 时把 Python 栈写进日志
    try:
        import faulthandler
        from core.config import data_dir
        fh = open(data_dir() / "crash.log", "a", encoding="utf-8")
        fh.write(f"\n===== 启动 {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n")
        fh.flush()
        faulthandler.enable(file=fh, all_threads=True)
        globals()["_CRASH_FH"] = fh      # 保住引用，别让 GC 关了文件
    except Exception:
        pass

    def hook(exc_type, exc, tb):
        if issubclass(exc_type, KeyboardInterrupt):
            _orig(exc_type, exc, tb)
            return
        detail = "".join(traceback.format_exception(exc_type, exc, tb))
        try:
            from core.config import data_dir
            with open(data_dir() / "crash.log", "a", encoding="utf-8") as f:
                f.write(f"\n===== {time.strftime('%Y-%m-%d %H:%M:%S')} =====\n{detail}")
        except Exception:
            pass
        try:
            print(detail, file=sys.stderr)
        except Exception:
            pass
        if not shown["done"]:
            shown["done"] = True
            try:
                from PyQt5.QtWidgets import QMessageBox
                QMessageBox.warning(
                    None, "这个操作出错了",
                    f"{exc_type.__name__}: {exc}\n\n"
                    "程序还能继续用。详细信息已写入 data/crash.log，"
                    "可以把这个文件发给客服。")
            except Exception:
                pass

    sys.excepthook = hook


def main() -> int:
    if "--selftest" in sys.argv:
        return _selftest()

    # 变脸后端工作进程模式：同一 exe，用参数切换。
    # 必须最早分流——绝不能 import PyQt5，否则 onnxruntime 会 0xC0000005。
    if "--face-backend" in sys.argv:
        from face_backend import run_backend
        return run_backend()

    # 变脸自检：在 QApplication 初始化后 import ML 栈，验证 GUI 内变脸可行
    if "--selftest-face" in sys.argv:
        return _selftest_face()

    # 贴片诊断：用图片跑真实 SwapWorker 一帧，验证发型/上衣在打包环境生效
    if "--diag-face" in sys.argv:
        return _diag_face()

    # 实拍诊断：真实摄像头跑 SwapWorker（「开始变脸」同一条路径）
    if "--diag-live" in sys.argv:
        return _diag_live()

    _install_crash_guard()

    # onnxruntime 必须在 Qt 初始化之前导入：反过来会报
    # "DLL load failed while importing onnxruntime_pybind11_state"
    # （实测：先 QApplication 再 import ort 必失败）
    try:
        import onnxruntime  # noqa: F401
    except Exception:
        pass

    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QFont, QIcon
    from PyQt5.QtWidgets import QApplication, QMessageBox

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    QApplication.setAttribute(Qt.AA_UseHighDpiPixmaps, True)

    from core.config import APP_TITLE, CFG
    from ui import theme as ui_theme
    from ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName(APP_TITLE)
    app.setApplicationDisplayName(APP_TITLE)

    font = QFont("Microsoft YaHei UI", 9)
    app.setFont(font)
    ui_theme.apply(app, CFG.get("general.theme", "dark"))

    icon_path = _asset("app.ico")
    if icon_path:
        app.setWindowIcon(QIcon(str(icon_path)))

    # ---- 授权校验（试用 3 天，到期必须输入授权码）----
    from core import license as lic
    st = lic.status()
    if not st.ok:
        from PyQt5.QtWidgets import QDialog
        from ui.dlg_activate import ActivationDialog
        dlg = ActivationDialog(st)
        if dlg.exec_() != QDialog.Accepted:
            return 0

    try:
        from core.config import clean_cache, migrate_legacy_segments
        migrate_legacy_segments()
        clean_cache()
        win = MainWindow()
        if icon_path:
            win.setWindowIcon(QIcon(str(icon_path)))
        win.show()
        return app.exec_()
    except Exception:
        detail = traceback.format_exc()
        try:
            from core.config import data_dir
            (data_dir() / "crash.log").write_text(detail, encoding="utf-8")
        except Exception:
            pass
        QMessageBox.critical(None, "启动失败",
                             "程序启动时出错：\n\n" + detail[-1500:])
        return 1


if __name__ == "__main__":
    sys.exit(main())
