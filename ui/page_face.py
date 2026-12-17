# -*- coding: utf-8 -*-
"""实时变脸页（原生实现）

后端是搬进来的 faceswap_core（insightface + inswapper），PyQt5 界面，全程本进程内跑。

三种模式：
  单人      —— 只换画面里最主要的那张脸
  多人同脸  —— 画面里所有人都换成同一张脸
  多人变脸  —— 每个人换成各自指定的脸（靠人脸特征匹配，不看位置）
"""
from __future__ import annotations

import sys
import time
import traceback
from pathlib import Path

import cv2
import numpy as np
from PyQt5.QtCore import QThread, Qt, pyqtSignal
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtWidgets import (
    QCheckBox,
    QComboBox,
    QDialog,
    QFileDialog,
    QHBoxLayout,
    QLabel,
    QMessageBox,
    QPushButton,
    QScrollArea,
    QVBoxLayout,
    QWidget,
)

from core.config import CFG
import ui.widgets as W

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    cv2.utils.logging.setLogLevel(cv2.utils.logging.LOG_LEVEL_ERROR)
except Exception:
    pass

MODE_SINGLE = "single"
MODE_SAME = "same"
MODE_MAP = "map"


def _dbg_base() -> Path:
    """日志要落在用户能找到的地方：打包后是 exe 同级，源码运行时是项目根。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _hair_dbg(msg: str) -> None:
    """发型/上衣贴片调试日志。"""
    try:
        p = _dbg_base() / "贴片调试.log"
        with open(p, "a", encoding="utf-8") as f:
            f.write(f"[{time.strftime('%H:%M:%S')}] {msg}\n")
    except Exception:
        pass


def _resolve_providers(pref: str = "auto", gpu: int = 0) -> list:
    """按用户选择返回推理后端。

    auto  → DirectML（NVIDIA/AMD/Intel 通用）→ CUDA → CPU
    dml   → 强制 DirectML
    cuda  → 强制 CUDA
    cpu   → 强制 CPU（很慢，实测 641ms/帧，仅排查用）
    """
    try:
        import onnxruntime as ort
        avail = ort.get_available_providers()
    except Exception:
        return ["CPUExecutionProvider"]
    want = {
        "dml": ["DmlExecutionProvider"],
        "cuda": ["CUDAExecutionProvider"],
        "cpu": ["CPUExecutionProvider"],
    }.get(pref)
    if want:
        picked = [p for p in want if p in avail]
        if picked:
            # 显式选了 DML/CUDA 时同样要带上 device_id，否则双卡机器
            # 会一直用 0 号卡，和实时变声抢同一张卡（一起开就卡）
            if picked[0] == "CPUExecutionProvider":
                return ["CPUExecutionProvider"]
            return [(picked[0], {"device_id": int(gpu)}),
                    "CPUExecutionProvider"]
    for p in ("DmlExecutionProvider", "CUDAExecutionProvider"):
        if p in avail:
            # 带上 device_id：双卡机器可以把变脸放到另一张卡上，
            # 不和实时变声抢同一张（否则一起开就卡）
            return [(p, {"device_id": int(gpu)}), "CPUExecutionProvider"]
    return ["CPUExecutionProvider"]


def _pick_providers(gpu: int = 0) -> list:
    return _resolve_providers("auto", gpu)



def _open_capture(index, attempts: int = 2):
    """按 DirectShow → MSMF → 默认 依次尝试，必须真读到一帧才算成功。

    只 isOpened() 不算数：MSMF 常常"打开成功但 grabFrame 失败"
    （错误码 0xC00D3704）。相机休眠时第一次尝试也常失败，
    所以整轮重试 attempts 次。
    """
    for _try in range(attempts):
        for backend, name in ((cv2.CAP_DSHOW, "DirectShow"),
                              (cv2.CAP_MSMF, "MSMF"),
                              (None, "默认")):
            cap = (cv2.VideoCapture(index, backend) if backend
                   else cv2.VideoCapture(index))
            if not cap.isOpened():
                cap.release()
                continue
            ok = False
            for _ in range(25):
                r, f = cap.read()
                if r and f is not None:
                    ok = True
                    break
                time.sleep(0.08)
            if ok:
                return cap, name
            cap.release()
        time.sleep(0.5)     # 给休眠的相机一点时间再试一轮
    return None, ""


def _bgr_to_qimage(img: np.ndarray) -> QImage:
    h, w, ch = img.shape
    return QImage(img.data, w, h, ch * w, QImage.Format_BGR888).copy()


def _thumb(img: np.ndarray, box, size: int = 84) -> QPixmap:
    """按 bbox 裁一块并缩成缩略图"""
    x1, y1, x2, y2 = [int(v) for v in box[:4]]
    pad = int(max(x2 - x1, y2 - y1) * 0.25)
    h, w = img.shape[:2]
    x1, y1 = max(0, x1 - pad), max(0, y1 - pad)
    x2, y2 = min(w, x2 + pad), min(h, y2 + pad)
    crop = img[y1:y2, x1:x2]
    if crop.size == 0:
        crop = img
    s = size / max(crop.shape[:2])
    crop = cv2.resize(crop, (max(1, int(crop.shape[1] * s)),
                             max(1, int(crop.shape[0] * s))))
    rgb = cv2.cvtColor(crop, cv2.COLOR_BGR2RGB)
    hh, ww, _ = rgb.shape
    qi = QImage(rgb.data, ww, hh, ww * 3, QImage.Format_RGB888).copy()
    return QPixmap.fromImage(qi)



# ---------------------------------------------------------------- 映射对话框
class MapDialog(QDialog):
    """多人变脸：给画面里每张脸各配一张源脸"""

    def __init__(self, cam_index: int = 0, parent=None, prefetched=None,
                 gpu: int = 0):
        super().__init__(parent)
        self.setWindowTitle("人脸分配（多人变脸）")
        self.resize(640, 580)
        self.cam_index = cam_index
        self.gpu = int(gpu)
        self._rows: list[dict] = []
        self._frame_path = ""      # 参考画面（抓帧会存成文件）
        self._prefetched = prefetched   # 运行中直接用当前画面

        v = QVBoxLayout(self)
        v.setSpacing(10)
        v.addWidget(W.hint(
            "先抓一张包含所有人的画面（或选一张合影），再给每张脸指定要换成的脸。\n"
            "运行时按人脸特征匹配，人走动、换位置都能跟住。"))

        bar = QHBoxLayout()
        self.btn_grab = W.button("从摄像头抓一帧")
        self.btn_grab.clicked.connect(self._grab)
        bar.addWidget(self.btn_grab)
        self.btn_pic = W.button("选一张照片")
        self.btn_pic.clicked.connect(self._pick_pic)
        bar.addWidget(self.btn_pic)
        bar.addStretch(1)
        v.addLayout(bar)

        self.scroll = QScrollArea()
        self.scroll.setWidgetResizable(True)
        self.inner = QWidget()
        self.inner_lay = QVBoxLayout(self.inner)
        self.inner_lay.setSpacing(8)
        self.inner_lay.addStretch(1)
        self.scroll.setWidget(self.inner)
        v.addWidget(self.scroll, 1)

        self.lab_msg = QLabel("还没抓取画面")
        self.lab_msg.setWordWrap(True)
        v.addWidget(self.lab_msg)

        btns = QHBoxLayout()
        btns.addStretch(1)
        self.btn_ok = W.button("确认", "primary")
        self.btn_ok.clicked.connect(self._accept)
        self.btn_ok.setEnabled(False)
        btns.addWidget(self.btn_ok)
        b = W.button("取消", "ghost")
        b.clicked.connect(self.reject)
        btns.addWidget(b)
        v.addLayout(btns)

    # ---- 取目标画面
    def _grab(self) -> None:
        if self._prefetched is not None:
            # 运行中：摄像头被变脸线程占着，直接用它的当前帧
            import time as _t
            d = ROOT / "assets" / "cache"
            d.mkdir(parents=True, exist_ok=True)
            fp = d / f"map_{_t.strftime('%Y%m%d_%H%M%S')}.jpg"
            cv2.imencode(".jpg", self._prefetched)[1].tofile(str(fp))
            self._frame_path = str(fp)
            self._set_frame(self._prefetched)
            return
        self.lab_msg.setText("正在打开摄像头…")
        self.repaint()
        cap = cv2.VideoCapture(int(self.cam_index), cv2.CAP_DSHOW)
        if not cap.isOpened():
            cap.release()
            cap = cv2.VideoCapture(int(self.cam_index))
        frame = None
        if cap.isOpened():
            for _ in range(5):
                ok, f = cap.read()
                if ok:
                    frame = f
        cap.release()
        if frame is None:
            self.lab_msg.setText("摄像头打不开，可以改用「选一张照片」")
            return
        # 抓的帧存成文件，组合要记住这张参考画面
        d = ROOT / "assets" / "cache"
        d.mkdir(parents=True, exist_ok=True)
        fp = d / f"map_{time.strftime('%Y%m%d_%H%M%S')}.jpg"
        cv2.imencode(".jpg", frame)[1].tofile(str(fp))
        self._frame_path = str(fp)
        self._set_frame(frame)

    def _pick_pic(self) -> None:
        path, _f = QFileDialog.getOpenFileName(
            self, "选一张包含所有人的照片", "",
            "图片 (*.jpg *.jpeg *.png *.bmp *.webp)")
        if not path:
            return
        img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            self.lab_msg.setText("图片读不出来")
            return
        self._frame_path = path
        self._set_frame(img)

    def _set_frame(self, frame: np.ndarray) -> None:
        import faceswap_core.globals as G
        G.execution_providers = _pick_providers(self.gpu)
        G.det_size = 640
        from faceswap_core.face_analyser import get_face_analyser, get_many_faces
        self.lab_msg.setText("正在检测人脸…")
        self.repaint()
        get_face_analyser()
        faces = get_many_faces(frame)
        if not faces:
            self.lab_msg.setText("画面里没检测到人脸，换个角度/光线再试")
            self.btn_ok.setEnabled(False)
            return
        self._rows = [{"face": f, "src_path": "", "src_face": None,
                       "pix": _thumb(frame, f.bbox)} for f in faces]
        self._rebuild_rows()
        self.lab_msg.setText(f"检测到 {len(faces)} 张脸，给每张指定要换成的脸")
        self.btn_ok.setEnabled(True)

    def _rebuild_rows(self) -> None:
        while self.inner_lay.count() > 1:
            item = self.inner_lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        for i, row in enumerate(self._rows):
            box = QWidget()
            h = QHBoxLayout(box)
            h.setContentsMargins(6, 6, 6, 6)
            lab_t = QLabel()
            lab_t.setPixmap(row["pix"])
            lab_t.setFixedSize(84, 84)
            lab_t.setStyleSheet("border:1px solid #2a2f3a;border-radius:6px;")
            h.addWidget(lab_t)
            h.addWidget(QLabel(f"第 {i + 1} 人"))
            h.addWidget(QLabel("→"))
            lab_s = QLabel("未指定")
            lab_s.setAlignment(Qt.AlignCenter)
            lab_s.setFixedSize(84, 84)
            lab_s.setStyleSheet(
                "border:1px dashed #2a2f3a;border-radius:6px;color:#5a6172;")
            if row["src_face"] is not None:
                img = cv2.imdecode(np.fromfile(row["src_path"], dtype=np.uint8),
                                   cv2.IMREAD_COLOR)
                if img is not None:
                    lab_s.setPixmap(_thumb(img, row["src_face"].bbox))
            h.addWidget(lab_s)
            btn = W.button("选择这张脸", "ghost")
            btn.clicked.connect(
                lambda _c=False, idx=i, lb=lab_s: self._pick_for(idx, lb))
            h.addWidget(btn)
            h.addStretch(1)
            self.inner_lay.insertWidget(self.inner_lay.count() - 1, box)

    def _pick_for(self, idx: int, lab: QLabel) -> None:
        path, _f = QFileDialog.getOpenFileName(
            self, "选择这张脸要变成的样子", "",
            "图片 (*.jpg *.jpeg *.png *.bmp *.webp)")
        if not path:
            return
        img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            self.lab_msg.setText("图片读不出来")
            return
        from faceswap_core.face_analyser import get_one_face
        sf = get_one_face(img)
        if sf is None:
            self.lab_msg.setText("这张图里没检测到人脸，换一张正面照")
            return
        self._rows[idx]["src_path"] = path
        self._rows[idx]["src_face"] = sf
        lab.setPixmap(_thumb(img, sf.bbox))
        self.lab_msg.setText("已设置，可继续给其他人指定")

    def collect(self) -> tuple:
        """返回 (参考画面路径, [源脸图路径...])，顺序与检测到的人脸一致"""
        return (self._frame_path,
                [r["src_path"] for r in self._rows if r["src_face"] is not None])

    def _accept(self) -> None:
        rows = [r for r in self._rows if r["src_face"] is not None]
        if not rows:
            QMessageBox.information(self, "还没指定", "至少要给一个人指定要换成的脸")
            return
        import faceswap_core.globals as G
        G.simple_map = {
            "source_faces": [r["src_face"] for r in rows],
            "target_embeddings": [r["face"].normed_embedding for r in rows],
        }
        G.map_faces = True
        G.many_faces = False
        self.accept()


# ---------------------------------------------------------------- 采集线程
class SwapWorker(QThread):
    frame_ready = pyqtSignal(QImage)
    status = pyqtSignal(str)

    def __init__(self, camera_index, width, height, source_path,
                 mode: str = MODE_SINGLE, mirror: bool = True,
                 provider: str = "auto", enhancer: str = "none",
                 gpu: int = 0, hair: str = "none", hair_color: str = "none",
                 outfit: str = "none", outfit_color: str = "none",
                 parent=None):
        super().__init__(parent)
        self.camera_index = camera_index
        self.width = width
        self.height = height
        self.source_path = source_path
        self.mode = mode
        self.mirror = mirror
        self.provider_pref = provider
        self.enhancer_pref = enhancer
        self.gpu = int(gpu)
        self.hair = hair
        self.hair_color = hair_color
        self.outfit = outfit
        self.outfit_color = outfit_color
        self._enh = None
        self._running = False
        self._source_face = None
        self._pending_source: str | None = None
        self.last_raw = None      # 最近一帧原始画面（分配人脸时用）

    def stop(self) -> None:
        self._running = False

    def set_source(self, path: str) -> None:
        """运行中换源脸：下一帧生效"""
        self._pending_source = path

    def set_style(self, hair: str, hair_color: str,
                  outfit: str, outfit_color: str) -> None:
        """运行中换发型/上衣：下一帧生效（下拉框不受 _set_editable 锁定）。"""
        self.hair = hair
        self.hair_color = hair_color
        self.outfit = outfit
        self.outfit_color = outfit_color

    # ------------------------------------------------------------ 主循环
    def run(self) -> None:
        self._running = True
        try:
            import faceswap_core.globals as G
            G.execution_providers = _resolve_providers(self.provider_pref, self.gpu)
            G.det_size = 640          # DirectML 下改小会崩，固定
            G.opacity = 1.0
            G.many_faces = (self.mode == MODE_SAME)
            if self.mode != MODE_MAP:
                G.map_faces = False
                G.simple_map = {}

            from faceswap_core.face_analyser import (get_face_analyser,
                                                     get_many_faces, get_one_face)
            from faceswap_core.processors.frame import face_swapper as fs
        except Exception as e:
            # insightface 把原始 ImportError 吞成了
            # "Unable to import dependency onnxruntime"，看不到真正原因。
            # 这里把异常链最后几行带上，方便定位。
            import traceback
            tb = traceback.format_exc().strip().splitlines()
            tail = " ← ".join(x.strip() for x in tb[-4:] if x.strip())
            # 单独再试一次 onnxruntime，拿到被 insightface 吞掉的真因
            real = ""
            try:
                import onnxruntime  # noqa: F401
            except Exception as e2:
                real = f"｜onnxruntime 真因: {type(e2).__name__}: {e2}"
            self.status.emit(
                f"后端导入失败：{type(e).__name__}: {e}｜{tail}{real}")
            try:
                _log = Path(__file__).resolve().parent.parent / "导入失败.log"
                _log.write_text(traceback.format_exc(), encoding="utf-8")
            except Exception:
                pass
            return

        self.status.emit("正在加载人脸检测模型…")
        try:
            get_face_analyser()
        except Exception as e:
            self.status.emit(f"人脸模型加载失败：{type(e).__name__}: {e}")
            return

        if self.mode != MODE_MAP:
            sf = self._detect(self.source_path)
            if sf is None:
                self.status.emit("源脸图片里没检测到人脸，换一张清晰的正面照")
                return
            self._source_face = sf
        else:
            if not getattr(G, "simple_map", None):
                self.status.emit("多人变脸还没分配人脸，请点「分配人脸」")
                return

        if self.enhancer_pref in ("gpen256", "gpen512"):
            self.status.emit("正在加载人脸增强模型…")
            try:
                if self.enhancer_pref == "gpen512":
                    from faceswap_core.processors.frame import face_enhancer_gpen512 as em
                else:
                    from faceswap_core.processors.frame import face_enhancer_gpen256 as em
                self._enh = em.get_enhancer()
            except Exception as e:
                self._enh = None
                self.status.emit(f"增强模型加载失败：{type(e).__name__}: {e}")

        self.status.emit("正在加载换脸模型…")
        swapper = None
        try:
            swapper = fs.get_face_swapper()
        except Exception as e:
            self.status.emit(f"换脸模型加载失败：{type(e).__name__}: {e}")
        if swapper is None and G.execution_providers[:1] != ["CPUExecutionProvider"]:
            # 显卡后端初始化失败（驱动太老/不支持 DML）→ 自动退 CPU 再试一次
            self.status.emit("显卡加速初始化失败，自动改用 CPU 重试（会很慢）…")
            G.execution_providers = ["CPUExecutionProvider"]
            try:
                fs.FACE_SWAPPER = None
                from faceswap_core.face_analyser import reset_face_analyser
                reset_face_analyser()
                get_face_analyser()
                swapper = fs.get_face_swapper()
            except Exception as e:
                self.status.emit(f"CPU 兜底也失败：{type(e).__name__}: {e}")
        if swapper is None:
            self.status.emit("换脸模型没加载成功（检查 models/inswapper_128.onnx）")
            return

        if isinstance(self.camera_index, str):
            cap = cv2.VideoCapture(self.camera_index)
            backend = "文件"
        else:
            cap, backend = _open_capture(int(self.camera_index))
        if cap is None:
            self.status.emit(
                f"摄像头 {self.camera_index} 打不开或没有画面。\n"
                "· 被别的程序占用（微信/QQ/OBS/浏览器会议）→ 关掉再试\n"
                "· 相机设备需要切到「网络摄像头 / Webcam 模式」\n"
                "· 先在 Windows 的「相机」App 里打开一次，再回来点开始（能唤醒休眠的相机）")
            return
        if backend not in ("DirectShow", "文件"):
            self.status.emit(f"注意：当前用 {backend} 后端，画面可能不稳定")
        cap.set(cv2.CAP_PROP_FRAME_WIDTH, self.width)
        cap.set(cv2.CAP_PROP_FRAME_HEIGHT, self.height)
        cap.set(cv2.CAP_PROP_BUFFERSIZE, 1)

        aw = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        ah = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        try:
            prov = fs.get_face_swapper().session.get_providers()[0]
        except Exception:
            _p0 = _resolve_providers(self.provider_pref, self.gpu)[0]
            prov = _p0[0] if isinstance(_p0, tuple) else _p0
        prov = {"DmlExecutionProvider": "DirectML",
                "CUDAExecutionProvider": "CUDA",
                "CPUExecutionProvider": "CPU（很慢）"}.get(prov, prov)
        enh_name = {"gpen256": "增强256", "gpen512": "增强512"}.get(
            self.enhancer_pref, "")
        tail = f" · {enh_name}" if enh_name and self._enh is not None else ""
        self.status.emit(f"运行中 · {aw}x{ah} · {prov}{tail}")
        _hair_dbg(f"worker启动 模式={self.mode} 分辨率={aw}x{ah} 后端={prov} "
                  f"hair={self.hair}/{self.hair_color} "
                  f"outfit={self.outfit}/{self.outfit_color}")
        n = 0
        fails = 0
        t_last = time.time()
        while self._running:
            # 运行中换源脸
            if self._pending_source:
                p, self._pending_source = self._pending_source, None
                sf = self._detect(p)
                if sf is not None:
                    self._source_face = sf
                    self.status.emit(f"已切换源脸：{Path(p).name}")
                else:
                    self.status.emit("新图里没检测到人脸，保持原来的脸")

            ok, frame = cap.read()
            if not ok or frame is None:
                fails += 1
                if fails >= 60:
                    self.status.emit(
                        "摄像头中断：连续 60 次读不到画面。\n"
                        "通常是设备被抢走或 USB 掉线，点「停止」再「开始变脸」。")
                    break
                time.sleep(0.05)
                continue
            fails = 0
            # 有些相机不接受设的分辨率（如 Osmo 固定 1920x1080），
            # 统一缩到用户选的大小，检测更快、显存更省
            fh, fw = frame.shape[:2]
            if fw > self.width or fh > self.height:
                sc = min(self.width / fw, self.height / fh)
                frame = cv2.resize(frame, (max(1, int(fw * sc)),
                                           max(1, int(fh * sc))),
                                   interpolation=cv2.INTER_AREA)
            if self.mirror:
                frame = cv2.flip(frame, 1)
            self.last_raw = frame
            try:
                faces_for_hair = None
                if self.mode == MODE_MAP:
                    out = fs.process_frame_v2(frame)
                    try:
                        faces_for_hair = get_many_faces(frame)
                    except Exception:
                        faces_for_hair = None
                elif self.mode == MODE_SAME:
                    # 多人同脸：检测到几张脸就换几张，都用同一张源脸。
                    # 不能走 process_frame_v2 —— 它靠 default_source_face()
                    # 取源脸，而那个函数读的是 source_target_map，
                    # 只有「多人变脸」模式才会填充，这里会是空 → 一张都不换。
                    faces = get_many_faces(frame)
                    if faces:
                        out = frame
                        for tf in faces:
                            out = fs.swap_face(self._source_face, tf, out)
                        faces_for_hair = faces
                    else:
                        out = frame
                else:
                    tf = get_one_face(frame)
                    if tf is not None:
                        out = fs.swap_face(self._source_face, tf, frame)
                        faces_for_hair = [tf]
                    else:
                        out = frame
                # 换脸后的人脸增强
                if self._enh is not None and faces_for_hair:
                    out = self._enh.process_frame(None, out, faces_for_hair)
                # 发型贴片（换脸之后盖上去）
                if self.hair != "none" and self.hair_color != "none" and faces_for_hair:
                    from faceswap_core.hair_styler import apply_hair
                    before = int(np.count_nonzero(np.any(out != frame, axis=2)))
                    out = apply_hair(out, faces_for_hair, self.hair, self.hair_color)
                    _hair_dbg(f"hair {self.hair}/{self.hair_color} "
                              f"faces={len(faces_for_hair) if isinstance(faces_for_hair,(list,tuple)) else 1} "
                              f"bbox={getattr(faces_for_hair[0] if isinstance(faces_for_hair,(list,tuple)) and faces_for_hair else faces_for_hair,'bbox',None)} "
                              f"beforeDiff={before} afterDiff={int(np.count_nonzero(np.any(out!=frame,axis=2)))}")
                # 上衣贴片（发型之后，按人脸 bbox 推算肩胸）
                if self.outfit != "none" and self.outfit_color != "none" and faces_for_hair:
                    from faceswap_core.outfit_styler import apply_outfit
                    out = apply_outfit(out, faces_for_hair, self.outfit, self.outfit_color)
                    _hair_dbg(f"outfit {self.outfit}/{self.outfit_color} ok")
            except Exception:
                _hair_dbg("帧异常:\n" + traceback.format_exc())
                out = frame
            self.frame_ready.emit(_bgr_to_qimage(out))
            n += 1
            if n % 15 == 0:
                now = time.time()
                fps = 15.0 / max(now - t_last, 1e-6)
                t_last = now
                self.status.emit(f"运行中 · {fps:.0f} fps")
        cap.release()
        self.status.emit("已停止")

    def _detect(self, path: str):
        from faceswap_core.face_analyser import get_one_face
        img = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_COLOR)
        if img is None:
            return None
        return get_one_face(img)


# ---------------------------------------------------------------- 页面
class PageFace(QWidget):
    """实时变脸"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.worker = None
        self._src_path = (CFG.get("face.source_path") or "").strip()
        self._build()

    # ------------------------------------------------------------ 界面
    def _build(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(16)

        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(W.label("实时变脸", "h1"))
        left.addWidget(W.hint(
            "摄像头画面 → 实时换成你选的这张脸。直播时输出选 CABLE Input，"
            "直播软件里摄像头选 CABLE Output。"))

        # ① 源脸
        g1 = W.group("① 源脸")
        v1 = QVBoxLayout(g1)
        v1.setSpacing(8)
        self.lab_src = QLabel("未选择")
        self.lab_src.setAlignment(Qt.AlignCenter)
        self.lab_src.setFixedHeight(150)
        self.lab_src.setStyleSheet(
            "background:#0d0f14;border:1px solid #2a2f3a;border-radius:6px;color:#5a6172;")
        v1.addWidget(self.lab_src)
        r1 = QHBoxLayout()
        self.btn_pick = W.button("选择图片", "ghost")
        self.btn_pick.setToolTip("运行中也能换，点一下就切，不用停")
        self.btn_pick.clicked.connect(self._pick_source)
        r1.addWidget(self.btn_pick)
        self.btn_rand = W.button("随机一张", "ghost")
        self.btn_rand.setToolTip("从 thispersondoesnotexist.com 取一张")
        self.btn_rand.clicked.connect(self._random_source)
        r1.addWidget(self.btn_rand)
        v1.addLayout(r1)
        left.addWidget(g1)

        # ② 模式与摄像头
        g2 = W.group("② 模式与摄像头")
        v2 = QVBoxLayout(g2)
        v2.setSpacing(8)
        r0 = QHBoxLayout()
        r0.addWidget(W.muted("模式"))
        self.cb_mode = QComboBox()
        self.cb_mode.addItem("单人（只换最主要的那张脸）", MODE_SINGLE)
        self.cb_mode.addItem("多人同脸（都换成同一张）", MODE_SAME)
        self.cb_mode.addItem("多人变脸（各换各的）", MODE_MAP)
        self.cb_mode.currentIndexChanged.connect(self._on_mode_changed)
        r0.addWidget(self.cb_mode, 1)
        v2.addLayout(r0)

        r0b = QHBoxLayout()
        self.btn_map = W.button("分配人脸…", "ghost")
        self.btn_map.setToolTip("指定画面里每个人分别换成哪张脸")
        self.btn_map.clicked.connect(self._open_map)
        self.btn_map.setVisible(False)
        r0b.addWidget(self.btn_map)
        self.lab_map = QLabel("")
        self.lab_map.setWordWrap(True)
        r0b.addWidget(self.lab_map, 1)
        v2.addLayout(r0b)

        r2 = QHBoxLayout()
        r2.addWidget(W.muted("设备"))
        self.cb_cam = QComboBox()
        r2.addWidget(self.cb_cam, 1)
        self.btn_test = W.button("测试", "ghost")
        self.btn_test.setToolTip("试开一下这个摄像头，看能不能出画面")
        self.btn_test.clicked.connect(self._test_camera)
        r2.addWidget(self.btn_test)
        v2.addLayout(r2)
        r3 = QHBoxLayout()
        r3.addWidget(W.muted("分辨率"))
        self.cb_res = QComboBox()
        for label, wh in (("640 x 480", (640, 480)),
                          ("960 x 540", (960, 540)),
                          ("1280 x 720", (1280, 720))):
            self.cb_res.addItem(label, wh)
        r3.addWidget(self.cb_res, 1)
        v2.addLayout(r3)
        r4 = QHBoxLayout()
        r4.addWidget(W.muted("加速方式"))
        self.cb_prov = QComboBox()
        self.cb_prov.addItem("自动（有显卡就用显卡）", "auto")
        self.cb_prov.addItem("GPU · DirectML（NVIDIA/AMD/Intel 通用）", "dml")
        self.cb_prov.addItem("GPU · CUDA（仅 NVIDIA）", "cuda")
        self.cb_prov.addItem("CPU（很慢，641ms/帧）", "cpu")
        r4.addWidget(self.cb_prov, 1)

        # 显卡选择：双卡机器可以把变脸放到另一张卡，不和实时变声抢
        r4.addWidget(W.muted("显卡"))
        self.cb_gpu = QComboBox()
        self._fill_gpus()
        r4.addWidget(self.cb_gpu, 1)
        v2.addLayout(r4)
        r5e = QHBoxLayout()
        r5e.addWidget(W.muted("人脸增强"))
        self.cb_enh = QComboBox()
        self.cb_enh.addItem("无（最快）", "none")
        self.cb_enh.addItem("GPEN-256（快，+12ms）", "gpen256")
        self.cb_enh.addItem("GPEN-512（清晰，+106ms）", "gpen512")
        self.cb_enh.setToolTip(
            "换脸后再过一道修复，五官更清晰。\n"
            "GPEN-256 每帧多 12ms（约 12fps）；GPEN-512 每帧多 106ms（约 6fps）。")
        r5e.addWidget(self.cb_enh, 1)
        v2.addLayout(r5e)
        # 发型 + 发色（换脸后贴上去，程序化生成，无需素材/模型）
        from faceswap_core.hair_styler import STYLE_LABELS, COLOR_LABELS
        from faceswap_core.outfit_styler import (
            STYLE_LABELS as OUTFIT_STYLES, COLOR_LABELS as OUTFIT_COLORS)
        r5h = QHBoxLayout()
        r5h.addWidget(W.muted("发型"))
        self.cb_hair = QComboBox()
        for label, val in STYLE_LABELS.items():
            self.cb_hair.addItem(label, val)
        self.cb_hair.setToolTip("换脸后叠加发型：短发/中发/长发。程序化贴片，正面效果最好。")
        r5h.addWidget(self.cb_hair, 1)
        r5h.addWidget(W.muted("发色"))
        self.cb_hair_color = QComboBox()
        for label, val in COLOR_LABELS.items():
            self.cb_hair_color.addItem(label, val)
        r5h.addWidget(self.cb_hair_color, 1)
        v2.addLayout(r5h)
        # 上衣 + 衣色（按人脸 bbox 推算肩胸，纯贴片）
        r5o = QHBoxLayout()
        r5o.addWidget(W.muted("上衣"))
        self.cb_outfit = QComboBox()
        for label, val in OUTFIT_STYLES.items():
            self.cb_outfit.addItem(label, val)
        self.cb_outfit.setToolTip("给上身加一件衣服：T恤/衬衫/西装。程序化贴片，正面效果最好。")
        r5o.addWidget(self.cb_outfit, 1)
        r5o.addWidget(W.muted("衣色"))
        self.cb_outfit_color = QComboBox()
        for label, val in OUTFIT_COLORS.items():
            self.cb_outfit_color.addItem(label, val)
        r5o.addWidget(self.cb_outfit_color, 1)
        v2.addLayout(r5o)
        # 运行中改发型/衣服立刻生效（不像摄像头/后端那样锁死）
        for cb in (self.cb_hair, self.cb_hair_color,
                   self.cb_outfit, self.cb_outfit_color):
            cb.currentIndexChanged.connect(self._on_style_changed)
        self.sw_mirror = QCheckBox("画面镜像（像照镜子）")
        self.sw_mirror.setChecked(True)
        v2.addWidget(self.sw_mirror)
        left.addWidget(g2)

        # ③ 控制
        g3 = W.group("③ 控制")
        v3 = QVBoxLayout(g3)
        v3.setSpacing(8)
        r5 = QHBoxLayout()
        self.btn_start = W.button("开始变脸", "primary")
        self.btn_start.clicked.connect(self._start)
        r5.addWidget(self.btn_start)
        self.btn_stop = W.button("停止", "ghost")
        self.btn_stop.clicked.connect(self._stop)
        self.btn_stop.setEnabled(False)
        r5.addWidget(self.btn_stop)
        r5.addStretch(1)
        v3.addLayout(r5)
        self.lab_state = QLabel("未启动")
        self.lab_state.setWordWrap(True)
        v3.addWidget(self.lab_state)
        left.addWidget(g3)
        left.addStretch(1)
        root.addLayout(left, 2)

        # 预览
        right = QVBoxLayout()
        right.setSpacing(8)
        head = QHBoxLayout()
        head.addWidget(W.muted("预览"))
        head.addStretch(1)
        self.lab_fps = W.label("—", "h1")
        head.addWidget(self.lab_fps)
        self.btn_pop = QPushButton("弹出窗口")
        self.btn_pop.setToolTip(
            "把预览单独弹成一个窗口，方便拖到副屏或放大看。\n"
            "窗口里按 F11 全屏，Esc 退出全屏。")
        self.btn_pop.clicked.connect(self._toggle_popout)
        head.addWidget(self.btn_pop)
        right.addLayout(head)

        self._pop = None          # 独立预览窗
        self._view_hint = "点「开始变脸」后，摄像头画面会显示在这里"
        self.view = QLabel(self._view_hint)
        self.view.setAlignment(Qt.AlignCenter)
        self.view.setMinimumSize(560, 420)
        self.view.setStyleSheet(
            "background:#0d0f14;border:1px solid #2a2f3a;border-radius:8px;color:#5a6172;")
        right.addWidget(self.view, 1)
        root.addLayout(right, 3)

        self._load_cameras()
        self._refresh_source()

    # ------------------------------------------------------------ 摄像头
    def _fill_gpus(self) -> None:
        """列显卡。只有一张或查不到时不显示，避免干扰"""
        from core.gpu import gpu_label, list_gpus
        gs = list_gpus()
        self.cb_gpu.clear()
        for g in gs:
            self.cb_gpu.addItem(gpu_label(g), g["index"])
        if len(gs) <= 1:
            self.cb_gpu.setVisible(False)
        if gs:
            self.cb_gpu.setCurrentIndex(0)

    def _gpu_index(self) -> int:
        v = self.cb_gpu.currentData()
        return int(v) if v is not None else 0

    def _load_cameras(self) -> None:
        """按名字列出全部摄像头（含 OBS 等虚拟摄像头），由用户自己选。

        不能只列"能出帧的"：真实摄像头可能暂时不出画面（没进 webcam 模式），
        而虚拟摄像头能出帧却只是 logo——自动筛会选错设备。
        """
        self.cb_cam.clear()
        names = []
        try:
            from PyQt5.QtMultimedia import QCameraInfo
            names = [c.description() for c in QCameraInfo.availableCameras()]
        except Exception:
            names = []
        if not names:
            self.cb_cam.addItem("没检测到摄像头", None)
            self.lab_state.setText("没检测到摄像头，检查 USB 连接")
            return
        for i, n in enumerate(names):
            self.cb_cam.addItem(f"{n}", i)
        self.lab_state.setText(f"检测到 {len(names)} 个摄像头，选对的那个")

    def _test_camera(self) -> None:
        idx = self.cb_cam.currentData()
        if idx is None:
            QMessageBox.information(self, "没有设备", "先选一个摄像头")
            return
        idx = int(idx)
        self.lab_state.setText(f"正在测试摄像头 {idx}…")
        self.repaint()
        cap, backend = _open_capture(idx)
        if cap is None:
            self.lab_state.setText(f"摄像头 {idx} 打不开或没有画面")
            QMessageBox.warning(
                self, "摄像头没有画面",
                "三种后端（DirectShow / MSMF / 默认）都读不到画面。\n\n"
                "常见原因：\n"
                "1. 相机设备需要切到「网络摄像头 / Webcam 模式」\n"
                "   （DJI Osmo、部分相机、摄像机都要在机身上切换）\n"
                "2. 被别的程序占用：微信 / QQ / OBS / 浏览器网页会议\n"
                "3. USB 线只能充电不能传数据，或供电不足\n"
                "4. 笔记本物理摄像头开关关了")
            return
        w = int(cap.get(cv2.CAP_PROP_FRAME_WIDTH))
        h = int(cap.get(cv2.CAP_PROP_FRAME_HEIGHT))
        cap.release()
        self.lab_state.setText(f"摄像头 {idx} 正常 · {backend} 后端 · {w}x{h}")

    def _on_style_changed(self, _i: int = 0) -> None:
        """发型/发色/上衣/衣色运行中也能改，下一帧生效。"""
        w = self.worker
        if w is not None and w.isRunning() and hasattr(w, "set_style"):
            w.set_style(self.cb_hair.currentData() or "none",
                        self.cb_hair_color.currentData() or "none",
                        self.cb_outfit.currentData() or "none",
                        self.cb_outfit_color.currentData() or "none")

    # ------------------------------------------------------------ 模式
    def _on_mode_changed(self, _i: int) -> None:
        mode = self.cb_mode.currentData()
        self.btn_map.setVisible(mode == MODE_MAP)
        if mode == MODE_MAP:
            self.lab_map.setText("先点「分配人脸…」指定谁换成谁")
        else:
            self.lab_map.setText("")

    def _open_map(self) -> None:
        cam = self.cb_cam.currentData() or 0
        running = self.worker is not None and self.worker.isRunning()
        prefetched = getattr(self.worker, "last_raw", None) if running else None
        dlg = MapDialog(int(cam), self, prefetched=prefetched,
                        gpu=self._gpu_index())
        if dlg.exec_() == QDialog.Accepted:
            import faceswap_core.globals as G
            n = len(getattr(G, "simple_map", {}).get("source_faces", []))
            self.lab_map.setText(f"已分配 {n} 个人")
            if running:
                # 线程每帧都读 globals.simple_map，改完下一帧就生效
                self.lab_state.setText(f"已更新人脸分配（{n} 人），下一帧生效")

    # ------------------------------------------------------------ 源脸
    def _refresh_source(self) -> None:
        p = self._src_path
        if p and Path(p).exists():
            img = cv2.imdecode(np.fromfile(p, dtype=np.uint8), cv2.IMREAD_COLOR)
            if img is not None:
                h, w = img.shape[:2]
                s = min(150.0 / h, 200.0 / w)
                small = cv2.resize(img, (max(1, int(w * s)), max(1, int(h * s))))
                rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
                hh, ww, _ = rgb.shape
                qi = QImage(rgb.data, ww, hh, ww * 3, QImage.Format_RGB888).copy()
                self.lab_src.setPixmap(QPixmap.fromImage(qi))
                self.btn_start.setEnabled(True)
                return
        self.lab_src.setPixmap(QPixmap())
        self.lab_src.setText("未选择")
        self.btn_start.setEnabled(False)

    def _pick_source(self) -> None:
        start = str(Path(self._src_path).parent) if self._src_path else ""
        path, _f = QFileDialog.getOpenFileName(
            self, "选择一张脸", start, "图片 (*.jpg *.jpeg *.png *.bmp *.webp)")
        if not path:
            return
        self._src_path = path
        CFG.set("face.source_path", path)
        self._refresh_source()
        # 运行中：热切换，不用停
        if self.worker is not None and self.worker.isRunning():
            if self.cb_mode.currentData() == MODE_MAP:
                self.lab_state.setText("多人变脸模式下，请点「分配人脸…」改对应关系")
            else:
                self.worker.set_source(path)

    def _random_source(self) -> None:
        try:
            import requests
            r = requests.get("https://thispersondoesnotexist.com/",
                             headers={"User-Agent": "Mozilla/5.0"}, timeout=15)
            r.raise_for_status()
            d = ROOT / "assets" / "cache"
            d.mkdir(parents=True, exist_ok=True)
            p = d / f"face_{int(time.time())}.jpg"
            p.write_bytes(r.content)
            self._src_path = str(p)
            CFG.set("face.source_path", self._src_path)
            self._refresh_source()
            if self.worker is not None and self.worker.isRunning():
                self.worker.set_source(self._src_path)
        except Exception as e:
            QMessageBox.information(self, "取图失败", f"{type(e).__name__}: {e}")

    # ------------------------------------------------------------ 启停
    def _start(self) -> None:
        if self.worker is not None and self.worker.isRunning():
            return
        mode = self.cb_mode.currentData()
        if mode != MODE_MAP and not (self._src_path and Path(self._src_path).exists()):
            QMessageBox.information(self, "先选源脸", "请先选一张有人脸的图片")
            return
        if mode == MODE_MAP:
            import faceswap_core.globals as G
            if not getattr(G, "simple_map", None):
                QMessageBox.information(self, "先分配人脸",
                                        "多人变脸需要先点「分配人脸…」指定谁换成谁")
                return
        cam = self.cb_cam.currentData()
        if cam is None:
            QMessageBox.information(self, "还在扫描", "摄像头还没扫描完，等一秒再点")
            return
        wh = self.cb_res.currentData() or (640, 480)
        self.worker = SwapWorker(
            camera_index=int(cam), width=wh[0], height=wh[1],
            source_path=self._src_path, mode=mode,
            mirror=self.sw_mirror.isChecked(),
            provider=self.cb_prov.currentData() or "auto",
            enhancer=self.cb_enh.currentData() or "none",
            gpu=self._gpu_index(),
            hair=self.cb_hair.currentData() or "none",
            hair_color=self.cb_hair_color.currentData() or "none",
            outfit=self.cb_outfit.currentData() or "none",
            outfit_color=self.cb_outfit_color.currentData() or "none",
        )
        self.worker.frame_ready.connect(self._on_frame)
        self.worker.status.connect(self._on_status)
        self.worker.start()
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self._set_editable(False)

    def _stop(self) -> None:
        if self.worker is not None:
            self.worker.stop()
            if not self.worker.wait(4000):
                self.worker.terminate()
                self.worker.wait(1000)
            self.worker = None
        self.btn_start.setEnabled(bool(self._src_path))
        self.btn_stop.setEnabled(False)
        self._set_editable(True)
        self.lab_fps.setText("—")
        self.lab_state.setText("已停止")

    def shutdown(self) -> None:
        try:
            self._stop()
        except Exception:
            pass

    def _set_editable(self, on: bool) -> None:
        # 运行中锁定会改变采集参数的控件；源脸按钮保持可用（支持热切换）
        for w in (self.cb_cam, self.cb_res, self.cb_mode,
                  self.cb_prov, self.cb_enh, self.sw_mirror):
            w.setEnabled(on)
        # 「分配人脸」运行中也允许点：多人变脸可以中途改对应关系
        self.btn_map.setEnabled(True)
        self.btn_pick.setEnabled(True)
        self.btn_rand.setEnabled(True)

    # ------------------------------------------------------------ 预览弹出
    def _toggle_popout(self) -> None:
        if self._pop is None:
            from ui.preview_window import PreviewWindow
            self._pop = PreviewWindow("实时变脸 · 预览", self)
            self._pop.finished.connect(self._on_pop_closed)
            self._pop.show()
            self.view.setText("预览已弹出到独立窗口")
            self.btn_pop.setText("收回预览")
        else:
            self._pop.close()

    def _on_pop_closed(self) -> None:
        self._pop = None
        self.view.setText(self._view_hint)
        self.btn_pop.setText("弹出窗口")

    # ------------------------------------------------------------ 回调
    def _on_frame(self, img: QImage) -> None:
        if self._pop is not None:
            self._pop.set_image(img)
            return
        pm = QPixmap.fromImage(img)
        self.view.setPixmap(pm.scaled(self.view.size(), Qt.KeepAspectRatio,
                                      Qt.SmoothTransformation))

    def _on_status(self, text: str) -> None:
        self.lab_state.setText(text)
        if "fps" in text:
            self.lab_fps.setText(text.split("·")[-1].strip())
        elif text.startswith("已停止"):
            self.lab_fps.setText("—")

    def closeEvent(self, e):
        self.shutdown()
        super().closeEvent(e)
