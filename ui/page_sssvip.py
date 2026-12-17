# -*- coding: utf-8 -*-
"""SSSVIP：把「实时变声」和「实时变脸」打包成一套组合。

一个组合 = 一张源脸 + 一个源音。
点「一键开启」同时启动变声和变脸；运行中切换组合会热切换脸和音，不用停。
"""
from __future__ import annotations

import sys
from pathlib import Path

import cv2
import numpy as np
from PyQt5.QtCore import Qt
from PyQt5.QtGui import QIcon, QImage, QPixmap
from PyQt5.QtWidgets import (
    QComboBox,
    QDialog,
    QFileDialog,
    QPushButton,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QListWidget,
    QListWidgetItem,
    QMessageBox,
    QVBoxLayout,
    QWidget,
)

from core.config import CFG
import ui.widgets as W
from ui.page_face import (MODE_MAP, MODE_SAME, MODE_SINGLE, MapDialog,
                          SwapWorker)

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

CFG_KEY = "sssvip.combos"


def _load_combos() -> list:
    data = CFG.get(CFG_KEY) or []
    return [c for c in data if isinstance(c, dict) and c.get("name")]


def _save_combos(combos: list) -> None:
    CFG.set(CFG_KEY, combos)


def _face_pixmap(path: str, size: int = 48) -> QPixmap | None:
    if not path:
        return None
    p = Path(path)
    if not p.is_file():
        return None
    img = cv2.imdecode(np.fromfile(str(p), dtype=np.uint8), cv2.IMREAD_COLOR)
    if img is None:
        return None
    h, w = img.shape[:2]
    s = size / max(h, w)
    small = cv2.resize(img, (max(1, int(w * s)), max(1, int(h * s))))
    rgb = cv2.cvtColor(small, cv2.COLOR_BGR2RGB)
    hh, ww, _ = rgb.shape
    return QPixmap.fromImage(
        QImage(rgb.data, ww, hh, ww * 3, QImage.Format_RGB888).copy())


# ---------------------------------------------------------------- 组合编辑
class ComboDialog(QDialog):
    """新建 / 编辑一个组合"""

    def __init__(self, realtime_page, combo: dict | None = None,
                 parent=None, cam_index: int = 0):
        super().__init__(parent)
        self.setWindowTitle("组合设置")
        self.setMinimumWidth(560)
        self.rt = realtime_page
        self.cam_index = cam_index
        combo = combo or {}
        self._face = combo.get("face") or ""
        self._voice = combo.get("voice") or {}
        self._mode = combo.get("mode") or "single"
        self._map_frame = combo.get("map_frame") or ""
        self._map_sources = combo.get("map_sources") or []

        v = QVBoxLayout(self)
        v.setSpacing(10)

        r0 = QHBoxLayout()
        r0.addWidget(W.muted("组合名称"))
        self.ed_name = QLineEdit(combo.get("name") or "")
        self.ed_name.setPlaceholderText("例如：刘德华组合")
        r0.addWidget(self.ed_name, 1)
        v.addLayout(r0)

        r1 = QHBoxLayout()
        r1.addWidget(W.muted("源脸"))
        self.lab_face = QLabel("未选择")
        self.lab_face.setAlignment(Qt.AlignCenter)
        self.lab_face.setFixedSize(120, 120)
        self.lab_face.setStyleSheet(
            "background:#0d0f14;border:1px solid #2a2f3a;border-radius:6px;color:#5a6172;")
        r1.addWidget(self.lab_face)
        b1 = W.button("选择图片", "ghost")
        b1.clicked.connect(self._pick_face)
        r1.addWidget(b1)
        r1.addStretch(1)
        v.addLayout(r1)

        r2 = QHBoxLayout()
        r2.addWidget(W.muted("源音"))
        self.cb_voice = QComboBox()
        self._fill_voices()
        r2.addWidget(self.cb_voice, 1)
        v.addLayout(r2)

        r3 = QHBoxLayout()
        r3.addWidget(W.muted("换脸模式"))
        self.cb_mode = QComboBox()
        self.cb_mode.addItem("单人（只换最主要的那张脸）", "single")
        self.cb_mode.addItem("多人同脸（都换成同一张）", "same")
        self.cb_mode.addItem("多人变脸（各换各的）", "map")
        idx = {"single": 0, "same": 1, "map": 2}.get(self._mode, 0)
        self.cb_mode.setCurrentIndex(idx)
        self.cb_mode.currentIndexChanged.connect(self._on_mode)
        r3.addWidget(self.cb_mode, 1)
        v.addLayout(r3)

        r4 = QHBoxLayout()
        self.btn_map = W.button("分配人脸…", "ghost")
        self.btn_map.clicked.connect(self._open_map)
        r4.addWidget(self.btn_map)
        self.lab_map = QLabel("")
        r4.addWidget(self.lab_map, 1)
        v.addLayout(r4)

        tip = W.hint("源音列表和「实时变声」页一致：refs 目录里的 wav + 本地音色库。\n"
                     "多人变脸：先抓一张包含所有人的画面，再给每张脸配一张源脸。")
        v.addWidget(tip)

        btns = QHBoxLayout()
        btns.addStretch(1)
        ok = W.button("保存", "primary")
        ok.clicked.connect(self._accept)
        btns.addWidget(ok)
        c = W.button("取消", "ghost")
        c.clicked.connect(self.reject)
        btns.addWidget(c)
        v.addLayout(btns)

        self._refresh_face()
        self._on_mode()

    def _on_mode(self) -> None:
        is_map = self.cb_mode.currentData() == "map"
        self.btn_map.setVisible(is_map)
        self.lab_map.setVisible(is_map)
        if is_map:
            n = len(self._map_sources)
            self.lab_map.setText(f"已分配 {n} 人" if n else "还没分配")
        # 多人变脸时不需要单独选源脸
        self.lab_face.setEnabled(not is_map)

    def _open_map(self) -> None:
        d = MapDialog(int(self.cam_index), self)
        if d.exec_() == QDialog.Accepted:
            frame_path, sources = d.collect()
            self._map_frame = frame_path
            self._map_sources = sources
            self._on_mode()

    def _fill_voices(self) -> None:
        self.cb_voice.clear()
        cb = getattr(self.rt, "cb_ref", None)
        n = 0
        if cb is not None:
            for i in range(cb.count()):
                data = cb.itemData(i)
                if isinstance(data, dict):
                    self.cb_voice.addItem(cb.itemText(i), data)
                    n += 1
        if n == 0:
            self.cb_voice.addItem("（没有可用音色，先去「实时变声」页看看）", None)
        # 回填已选音色
        want = self._voice
        if want:
            for i in range(self.cb_voice.count()):
                d = self.cb_voice.itemData(i)
                if isinstance(d, dict) and d.get("kind") == want.get("kind") \
                        and (d.get("path") == want.get("path")
                             or d.get("id") == want.get("id")):
                    self.cb_voice.setCurrentIndex(i)
                    break

    def _pick_face(self) -> None:
        path, _f = QFileDialog.getOpenFileName(
            self, "选择一张脸", "", "图片 (*.jpg *.jpeg *.png *.bmp *.webp)")
        if path:
            self._face = path
            self._refresh_face()

    def _refresh_face(self) -> None:
        pm = _face_pixmap(self._face, 110)
        if pm is not None:
            self.lab_face.setPixmap(pm)
        else:
            self.lab_face.setPixmap(QPixmap())
            self.lab_face.setText("未选择")

    def _accept(self) -> None:
        name = self.ed_name.text().strip()
        if not name:
            QMessageBox.information(self, "缺名称", "给这个组合起个名字")
            return
        mode = self.cb_mode.currentData() or "single"
        if mode == "map":
            if not self._map_sources or not self._map_frame:
                QMessageBox.information(self, "缺分配", "多人变脸需要点「分配人脸…」")
                return
        elif not (self._face and Path(self._face).exists()):
            QMessageBox.information(self, "缺源脸", "选一张有人脸的图片")
            return
        d = self.cb_voice.currentData()
        if not isinstance(d, dict):
            QMessageBox.information(self, "缺源音", "选一个音色")
            return
        self.result_data = {"name": name, "face": self._face, "voice": d,
                            "mode": mode, "map_frame": self._map_frame,
                            "map_sources": self._map_sources}
        self.accept()


# ---------------------------------------------------------------- 页面
class PageSSVIP(QWidget):
    """组合：一键同时开变声 + 变脸"""

    def __init__(self, realtime_page, face_page, parent=None):
        super().__init__(parent)
        self.rt = realtime_page
        self.face_page = face_page
        self.worker = None
        self._running_name = ""
        self._build()
        self._reload()

    # ------------------------------------------------------------ 界面
    def _build(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(16)

        left = QVBoxLayout()
        left.setSpacing(10)
        left.addWidget(W.label("SSSVIP", "h1"))
        left.addWidget(W.hint(
            "一个组合 = 一张源脸 + 一个源音。点「一键开启」同时启动变声和变脸；"
            "运行中换组合会热切换，不用停。"))

        self.list = QListWidget()
        self.list.setMinimumWidth(320)
        self.list.currentItemChanged.connect(self._on_select)
        self.list.itemDoubleClicked.connect(lambda _i: self._toggle())
        left.addWidget(self.list, 1)

        r = QHBoxLayout()
        b_new = W.button("新建组合", "ghost")
        b_new.clicked.connect(self._new)
        r.addWidget(b_new)
        b_edit = W.button("编辑", "ghost")
        b_edit.clicked.connect(self._edit)
        r.addWidget(b_edit)
        b_del = W.button("删除", "ghost")
        b_del.clicked.connect(self._delete)
        r.addWidget(b_del)
        r.addStretch(1)
        left.addLayout(r)

        # 显卡分配：一起开的时候变声和变脸放不同卡上，否则互相抢算力会卡
        rg = QHBoxLayout()
        rg.addWidget(W.muted("变声显卡"))
        self.cb_gpu_voice = QComboBox()
        rg.addWidget(self.cb_gpu_voice, 1)
        rg.addWidget(W.muted("变脸显卡"))
        self.cb_gpu_face = QComboBox()
        rg.addWidget(self.cb_gpu_face, 1)
        self._fill_gpus()
        left.addLayout(rg)

        r2 = QHBoxLayout()
        self.btn_run = W.button("一键开启", "primary")
        self.btn_run.clicked.connect(self._toggle)
        r2.addWidget(self.btn_run)
        self.btn_stop = W.button("停止", "ghost")
        self.btn_stop.clicked.connect(self._stop)
        self.btn_stop.setEnabled(False)
        r2.addWidget(self.btn_stop)
        r2.addStretch(1)
        left.addLayout(r2)
        root.addLayout(left, 2)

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

        self._pop = None
        self._view_hint = "选一个组合，点「一键开启」"
        self.view = QLabel(self._view_hint)
        self.view.setAlignment(Qt.AlignCenter)
        self.view.setMinimumSize(520, 380)
        self.view.setStyleSheet(
            "background:#0d0f14;border:1px solid #2a2f3a;border-radius:8px;color:#5a6172;")
        right.addWidget(self.view, 1)

        self.lab_state = QLabel("未启动")
        self.lab_state.setWordWrap(True)
        right.addWidget(self.lab_state)
        self.lab_voice = QLabel("变声：未启动")
        right.addWidget(self.lab_voice)
        self.lab_face = QLabel("变脸：未启动")
        right.addWidget(self.lab_face)
        root.addLayout(right, 3)

    # ------------------------------------------------------------ 列表
    def _reload(self) -> None:
        self.list.clear()
        for c in _load_combos():
            it = QListWidgetItem()
            pm = _face_pixmap(c.get("face") or "", 44)
            if pm is not None:
                it.setIcon(QIcon(pm))
            v = c.get("voice") or {}
            vname = v.get("name") or Path(v.get("path") or "").stem or "?"
            it.setText(f"{c['name']}\n音色：{vname}")
            it.setData(Qt.UserRole, c)
            self.list.addItem(it)
        if self.list.count():
            self.list.setCurrentRow(0)

    def _cam(self) -> int:
        v = self.face_page.cb_cam.currentData()
        return int(v) if v is not None else 0

    def _current(self) -> dict | None:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _on_select(self, cur, _prev) -> None:
        if cur is None:
            return
        c = cur.data(Qt.UserRole)
        if c and self._running_name:
            # 运行中换组合 → 热切换
            self._switch_to(c)

    def _new(self) -> None:
        d = ComboDialog(self.rt, None, self, cam_index=self._cam())
        if d.exec_() == QDialog.Accepted:
            combos = _load_combos()
            combos.append(d.result_data)
            _save_combos(combos)
            self._reload()

    def _edit(self) -> None:
        c = self._current()
        if not c:
            return
        d = ComboDialog(self.rt, c, self, cam_index=self._cam())
        if d.exec_() == QDialog.Accepted:
            combos = _load_combos()
            for i, x in enumerate(combos):
                if x.get("name") == c.get("name"):
                    combos[i] = d.result_data
                    break
            _save_combos(combos)
            self._reload()

    def _delete(self) -> None:
        c = self._current()
        if not c:
            return
        if QMessageBox.question(self, "删除", f"删除组合「{c['name']}」？") \
                != QMessageBox.StandardButton.Yes:
            return
        combos = [x for x in _load_combos() if x.get("name") != c.get("name")]
        _save_combos(combos)
        self._reload()

    # ------------------------------------------------------------ 启停
    def _resolve_voice(self, combo: dict, then) -> None:
        """把组合里的音色解析成 wav 路径（本地库音色可能要先生成）"""
        v = combo.get("voice") or {}
        if v.get("kind") == "lib":
            vid = v.get("id") or ""
            p = self.rt._lib_ref_path(vid)
            if not (p.exists() and p.stat().st_size > 4096):
                self.lab_voice.setText("变声：正在生成该音色的参考音频…")
                self.rt._ensure_lib_ref(vid, on_ready=lambda: then(str(p)))
                return
            then(str(p))
        else:
            path = v.get("path") or ""
            if not path or not Path(path).exists():
                QMessageBox.information(self, "音色文件不见了",
                                        "这个组合的音色文件找不到了，请编辑组合重新选")
                return
            then(path)

    def _toggle(self) -> None:
        if self._running_name:
            self._stop()
        else:
            self._start()

    def _fill_gpus(self) -> None:
        """列显卡；两张以上时默认把变声和变脸分开放"""
        from core.gpu import gpu_label, list_gpus
        gs = list_gpus()
        for cb in (self.cb_gpu_voice, self.cb_gpu_face):
            cb.clear()
            for g in gs:
                cb.addItem(gpu_label(g), g["index"])
            if not gs:
                cb.addItem("GPU 0", 0)
        if len(gs) >= 2:
            self.cb_gpu_voice.setCurrentIndex(0)
            self.cb_gpu_face.setCurrentIndex(1)
        elif gs:
            self.cb_gpu_voice.setCurrentIndex(0)
            self.cb_gpu_face.setCurrentIndex(0)

    def _gpu_voice(self) -> int:
        v = self.cb_gpu_voice.currentData()
        return int(v) if v is not None else 0

    def _gpu_face(self) -> int:
        v = self.cb_gpu_face.currentData()
        return int(v) if v is not None else 0

    def _start(self) -> None:
        c = self._current()
        if not c:
            QMessageBox.information(self, "先建组合", "点「新建组合」先配一套脸和音")
            return
        self._resolve_voice(c, lambda voice_path: self._do_start(c, voice_path))

    def _build_map(self, frame_path: str, sources: list) -> tuple:
        """按「参考画面 + 每张脸对应的源脸图」重建 simple_map"""
        import faceswap_core.globals as G
        from faceswap_core.face_analyser import (get_face_analyser,
                                                 get_many_faces, get_one_face)
        img = cv2.imdecode(np.fromfile(frame_path, dtype=np.uint8),
                           cv2.IMREAD_COLOR)
        if img is None:
            return False, "参考画面读不出来"
        get_face_analyser()
        faces = get_many_faces(img) or []
        n = min(len(faces), len(sources))
        if n == 0:
            return False, "参考画面里没检测到人脸"
        sf_list, em_list = [], []
        for i in range(n):
            simg = cv2.imdecode(np.fromfile(sources[i], dtype=np.uint8),
                                cv2.IMREAD_COLOR)
            if simg is None:
                continue
            sf = get_one_face(simg)
            if sf is None:
                continue
            sf_list.append(sf)
            em_list.append(faces[i].normed_embedding)
        if not sf_list:
            return False, "源脸图里没检测到人脸"
        G.simple_map = {"source_faces": sf_list, "target_embeddings": em_list}
        G.map_faces = True
        return True, f"已映射 {len(sf_list)} 人"

    def _do_start(self, combo: dict, voice_path: str) -> None:
        cam = self.face_page.cb_cam.currentData()
        if cam is None:
            QMessageBox.information(self, "没有摄像头",
                                    "先去「实时变脸」页确认能选到摄像头")
            return
        mode = combo.get("mode") or "single"
        wmode = {"same": MODE_SAME, "map": MODE_MAP}.get(mode, MODE_SINGLE)
        if mode == "map":
            self.lab_face.setText("变脸：正在重建人脸映射…")
            self.repaint()
            ok, msg = self._build_map(combo.get("map_frame") or "",
                                      combo.get("map_sources") or [])
            if not ok:
                QMessageBox.information(self, "映射失败", msg)
                self.lab_face.setText("变脸：未启动")
                return

        # 变声的卡由 rt 页的 cb_gpu 决定，先把 SSSVIP 的选择同步过去
        try:
            for i in range(self.rt.cb_gpu.count()):
                if int(self.rt.cb_gpu.itemData(i) or 0) == self._gpu_voice():
                    self.rt.cb_gpu.setCurrentIndex(i)
                    break
        except Exception:
            pass
        self.rt.start_with_ref(voice_path)
        self.lab_voice.setText("变声：启动中…")

        self.worker = SwapWorker(
            camera_index=int(cam), width=640, height=480,
            source_path=combo.get("face") or "", mode=wmode,
            mirror=self.face_page.sw_mirror.isChecked(),
            provider=self.face_page.cb_prov.currentData() or "auto",
            enhancer=self.face_page.cb_enh.currentData() or "none",
            gpu=self._gpu_face(),
        )
        self.worker.frame_ready.connect(self._on_frame)
        self.worker.status.connect(self._on_face_status)
        self.worker.start()

        self._running_name = combo["name"]
        self._cur_mode = wmode
        self.btn_run.setText("运行中")
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.lab_state.setText(f"已开启：{combo['name']}")

    def _switch_to(self, combo: dict) -> None:
        self._resolve_voice(combo, lambda voice_path: self._do_switch(combo, voice_path))

    def _do_switch(self, combo: dict, voice_path: str) -> None:
        mode = combo.get("mode") or "single"
        wmode = {"same": MODE_SAME, "map": MODE_MAP}.get(mode, MODE_SINGLE)
        if wmode != getattr(self, "_cur_mode", MODE_SINGLE):
            # 模式变了（比如单人 → 多人变脸），重建变脸线程
            self._restart_face(combo, wmode)
        elif self.worker is not None and self.worker.isRunning() and mode != "map":
            self.worker.set_source(combo["face"])
        self.rt.switch_ref(voice_path)
        self.lab_voice.setText("变声：切换中…")
        self._running_name = combo["name"]
        self.lab_state.setText(f"已切换到：{combo['name']}")

    def _restart_face(self, combo: dict, wmode: str) -> None:
        if self.worker is not None:
            self.worker.stop()
            self.worker.wait(3000)
            self.worker = None
        if wmode == MODE_MAP:
            ok, msg = self._build_map(combo.get("map_frame") or "",
                                      combo.get("map_sources") or [])
            if not ok:
                self.lab_face.setText(f"变脸：{msg}")
                return
        cam = self._cam()
        self.worker = SwapWorker(
            camera_index=cam, width=640, height=480,
            source_path=combo.get("face") or "", mode=wmode,
            mirror=self.face_page.sw_mirror.isChecked(),
            provider=self.face_page.cb_prov.currentData() or "auto",
            enhancer=self.face_page.cb_enh.currentData() or "none",
            gpu=self._gpu_face(),
        )
        self.worker.frame_ready.connect(self._on_frame)
        self.worker.status.connect(self._on_face_status)
        self.worker.start()
        self._cur_mode = wmode

    def _stop(self) -> None:
        if self.worker is not None:
            self.worker.stop()
            if not self.worker.wait(4000):
                self.worker.terminate()
                self.worker.wait(1000)
            self.worker = None
        try:
            self.rt.stop_engine()
        except Exception:
            pass
        self._running_name = ""
        self.btn_run.setText("一键开启")
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.lab_state.setText("已停止")
        self.lab_voice.setText("变声：已停止")
        self.lab_face.setText("变脸：已停止")
        self.lab_fps.setText("—")

    def shutdown(self) -> None:
        try:
            self._stop()
        except Exception:
            pass

    # ------------------------------------------------------------ 预览弹出
    def _toggle_popout(self) -> None:
        if self._pop is None:
            from ui.preview_window import PreviewWindow
            self._pop = PreviewWindow("SSSVIP · 预览", self)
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

    def _on_face_status(self, text: str) -> None:
        self.lab_face.setText(f"变脸：{text}")
        if "fps" in text:
            self.lab_fps.setText(text.split("·")[-1].strip())
