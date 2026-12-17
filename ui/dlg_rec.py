# -*- coding: utf-8 -*-
"""录音弹窗：麦克风 / 电脑正在播放的声音

录完直接存进素材库。

「录音（本地）」用 soundcard 的 WASAPI 环回，直接录**当前扬声器正在播放的声音**，
不需要切系统输出、也不需要 VB-Audio 虚拟声卡。
（sounddevice 不支持 loopback，所以这个模式单独用 soundcard；没装就退回
 CABLE Output + 手动切换的老办法。）
"""
from __future__ import annotations

import threading
import time
from pathlib import Path

import numpy as np
import sounddevice as sd
import soundfile as sf
from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel,
                             QMessageBox, QProgressBar, QPushButton,
                             QVBoxLayout)

from ui.widgets import muted as _muted

SR = 48000
BLOCK = 4800          # 0.1 秒


class RecDialog(QDialog):
    """kind="mic" 录麦克风；kind="pc" 录电脑正在播放的声音"""

    recorded = pyqtSignal(str)

    def __init__(self, out_dir: Path, kind: str = "mic", parent=None):
        super().__init__(parent)
        self.out_dir = Path(out_dir)
        self.kind = kind
        self.stream = None
        self.thread: threading.Thread | None = None
        self._stop_flag = False
        self.chunks: list[np.ndarray] = []
        self.t0 = 0.0
        self.db = -120.0
        self.saved: Path | None = None
        self._use_loopback = False
        self._err: str | None = None

        title = "录音（麦克风）" if kind == "mic" else "录音（电脑播放的声音）"
        self.setWindowTitle(title)
        self.setMinimumWidth(480)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        if kind == "pc":
            tip = QLabel(
                "直接录<b>电脑正在播放的声音</b>，不用改系统设置。<br>"
                "下面选「要录哪个扬声器的输出」，播放内容、点开始即可。")
            tip.setWordWrap(True)
            root.addWidget(tip)

        row = QHBoxLayout()
        row.addWidget(_muted("设备"))
        self.cb_dev = QComboBox()
        self._fill_devices()
        row.addWidget(self.cb_dev, 1)
        root.addLayout(row)

        self.lab_time = QLabel("00:00:00")
        self.lab_time.setAlignment(Qt.AlignCenter)
        self.lab_time.setStyleSheet(
            "font-size: 34px; font-weight: 600; letter-spacing: 2px;")
        root.addWidget(self.lab_time)

        self.bar = QProgressBar()
        self.bar.setRange(-60, 0)
        self.bar.setValue(-60)
        self.bar.setTextVisible(False)
        self.bar.setFixedHeight(18)
        root.addWidget(self.bar)

        self.lab_db = QLabel("-60 dB")
        self.lab_db.setAlignment(Qt.AlignCenter)
        root.addWidget(self.lab_db)

        self.lab_hint = QLabel("建议录 10 分钟以上")
        self.lab_hint.setAlignment(Qt.AlignCenter)
        root.addWidget(self.lab_hint)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        self.btn_start = QPushButton("● 开始录音")
        self.btn_start.clicked.connect(self._start)
        self.btn_stop = QPushButton("■ 停止并保存")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self._stop)
        bottom.addWidget(self.btn_start)
        bottom.addWidget(self.btn_stop)
        root.addLayout(bottom)

        self.timer = QTimer(self)
        self.timer.setInterval(100)
        self.timer.timeout.connect(self._tick)

    # ------------------------------------------------------------ 设备
    @staticmethod
    def _is_virtual(name: str) -> bool:
        n = (name or "").lower()
        return any(k in n for k in ("cable", "virtual", "虚拟", "loopback",
                                    "stereo mix", "混音"))

    def _fill_devices(self) -> None:
        if self.kind == "pc":
            self._fill_speakers()
        else:
            self._fill_mics()

    def _fill_speakers(self) -> None:
        """本地录音：列输出设备，选哪个就录哪个的环回"""
        try:
            import soundcard as sc
            spk = sc.all_speakers()
            dflt = sc.default_speaker().name
        except Exception as e:
            self._fallback_cable(e)
            return
        best = -1
        for s in spk:
            self.cb_dev.addItem(s.name[:56], str(s.name))
            if s.name == dflt:
                best = self.cb_dev.count() - 1
        self._use_loopback = True
        if best >= 0:
            self.cb_dev.setCurrentIndex(best)

    def _fallback_cable(self, e: Exception) -> None:
        """没装 soundcard 就退回 CABLE Output 的老办法"""
        self._use_loopback = False
        self.lab_hint.setText(
            "（没装 soundcard，改用虚拟声卡：请把系统输出切到 CABLE Input）")
        try:
            devs = sd.query_devices()
            apis = sd.query_hostapis()
        except Exception:
            return
        best, best_score = -1, -1
        for i, d in enumerate(devs):
            if d.get("max_input_channels", 0) <= 0:
                continue
            name = d.get("name", f"设备{i}")
            if "cable" not in name.lower():
                continue
            api = apis[d["hostapi"]]["name"]
            self.cb_dev.addItem(f"{name[:52]}  [{api}]", i)
            score = {"Windows WASAPI": 3, "Windows WDM-KS": 2,
                     "Windows DirectSound": 1}.get(api, 0)
            if score > best_score:
                best, best_score = self.cb_dev.count() - 1, score
        if best >= 0:
            self.cb_dev.setCurrentIndex(best)

    def _fill_mics(self) -> None:
        try:
            devs = sd.query_devices()
            apis = sd.query_hostapis()
        except Exception:
            return
        best = -1
        for i, d in enumerate(devs):
            if d.get("max_input_channels", 0) <= 0:
                continue
            name = d.get("name", f"设备{i}")
            api = apis[d["hostapi"]]["name"]
            self.cb_dev.addItem(f"{name[:52]}  [{api}]", i)
        # 系统默认输入；如果它是虚拟声卡，按关键字挑真话筒
        try:
            dflt = sd.default.device[0]
            for j in range(self.cb_dev.count()):
                if self.cb_dev.itemData(j) == dflt:
                    best = j
                    break
        except Exception:
            pass
        if best < 0 or self._is_virtual(self.cb_dev.itemText(best)):
            best = -1
            for kw in ("麦克风", "microphone", "mic", "耳机", "headset"):
                for j in range(self.cb_dev.count()):
                    t = self.cb_dev.itemText(j).lower()
                    if kw in t and not self._is_virtual(t):
                        best = j
                        break
                if best >= 0:
                    break
        if best >= 0:
            self.cb_dev.setCurrentIndex(best)

    # ------------------------------------------------------------ 录音
    def _start(self) -> None:
        dev = self.cb_dev.currentData()
        if dev is None:
            QMessageBox.warning(self, "没有设备", "没找到可用的录音设备")
            return
        self.chunks = []
        self.db = -120.0
        self._stop_flag = False
        ok = (self._start_loopback(dev) if self._use_loopback
              else self._start_sd(dev))
        if not ok:
            return
        self.t0 = time.time()
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self.cb_dev.setEnabled(False)
        self.lab_hint.setText("录音中…按「停止并保存」结束")
        self.timer.start()
        # 环回录音初始化 WASAPI 要 1.5 秒以上，给足时间再判空
        QTimer.singleShot(4000, self._check_alive)

    def _start_sd(self, dev) -> bool:
        def cb(indata, frames, t, status):
            if indata is None or len(indata) == 0:
                return
            x = indata[:, 0].copy() if indata.ndim > 1 else indata.copy()
            self.chunks.append(x)
            rms = float(np.sqrt(np.mean(x ** 2)) + 1e-12)
            self.db = 20.0 * np.log10(rms + 1e-12)

        try:
            self.stream = sd.InputStream(
                device=dev, channels=1, samplerate=SR, blocksize=BLOCK,
                dtype="float32", callback=cb)
            self.stream.start()
            return True
        except Exception as e:
            self.stream = None
            QMessageBox.warning(
                self, "打不开这个设备", f"{type(e).__name__}: {e}\n\n换一个设备试试。")
            return False

    def _start_loopback(self, speaker_id: str) -> bool:
        """soundcard 环回：录指定扬声器正在播放的声音"""
        try:
            import soundcard as sc
            mic = sc.get_microphone(id=speaker_id, include_loopback=True)
        except Exception as e:
            QMessageBox.warning(
                self, "打不开这个扬声器",
                f"{type(e).__name__}: {e}\n\n换一个设备试试。")
            return False

        def run():
            # 子线程必须自己初始化 COM，否则 soundcard 报 0x800401f0
            # （CO_E_NOTINITIALIZED）——主线程被 Qt 初始化过，子线程没有
            try:
                import ctypes
                ctypes.windll.ole32.CoInitializeEx(None, 0x2)
            except Exception:
                pass
            try:
                with mic.recorder(samplerate=SR, channels=1,
                                  blocksize=BLOCK) as rec:
                    while not self._stop_flag:
                        d = rec.record(numframes=BLOCK)
                        if d is None or len(d) == 0:
                            continue
                        x = d[:, 0] if getattr(d, "ndim", 1) > 1 else d
                        self.chunks.append(
                            np.asarray(x, dtype=np.float32).copy())
                        rms = float(np.sqrt(np.mean(x ** 2)) + 1e-12)
                        self.db = 20.0 * np.log10(rms + 1e-12)
            except Exception as e:
                self._err = f"{type(e).__name__}: {e}"
                self.lab_hint.setText(f"录音中断：{type(e).__name__}")

        self.thread = threading.Thread(target=run, daemon=True)
        self.thread.start()
        return True

    def _check_alive(self) -> None:
        if self.chunks:
            return
        # 线程还活着说明只是初始化慢（环回常见），别急着判死
        if self.thread is not None and self.thread.is_alive():
            QTimer.singleShot(3000, self._check_alive)
            return
        self._stop()
        QMessageBox.warning(
            self, "这个设备没有声音进来",
            "选了设备但一帧数据都没收到，通常是：\n\n"
            "· 这个接口上没插麦克风（比如主板的麦克风口）\n"
            "· 设备被别的程序独占\n\n"
            "换下面下拉里的另一个设备再试。")

    def _tick(self) -> None:
        sec = int(time.time() - self.t0)
        self.lab_time.setText(f"{sec//3600:02d}:{sec%3600//60:02d}:{sec%60:02d}")
        d = max(-60.0, min(0.0, self.db))
        self.bar.setValue(int(d))
        self.lab_db.setText(f"{d:.0f} dB")
        if d < -45:
            self.bar.setStyleSheet("QProgressBar::chunk{background:#8a8a8a;}")
        elif d > -3:
            self.bar.setStyleSheet("QProgressBar::chunk{background:#d9534f;}")
        else:
            self.bar.setStyleSheet("QProgressBar::chunk{background:#3c9d4a;}")

    def _stop(self) -> None:
        self.timer.stop()
        self._stop_flag = True
        if self.stream is not None:
            try:
                self.stream.stop()
                self.stream.close()
            except Exception:
                pass
            self.stream = None
        if self.thread is not None:
            self.thread.join(timeout=2.0)
            self.thread = None
        self.btn_start.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self.cb_dev.setEnabled(True)

        if not self.chunks:
            self.lab_hint.setText("没有录到声音")
            return
        y = np.concatenate([c.reshape(-1) for c in self.chunks])
        sec = len(y) / SR
        if sec < 5:
            self.lab_hint.setText(f"只录了 {sec:.1f} 秒，太短了")
            return

        peak = float(np.max(np.abs(y)))
        if peak < 1e-3:
            QMessageBox.warning(
                self, "几乎没声音",
                "录到的音量太小（可能选错设备，或者当时没有声音在播放）。\n"
                "换一个设备、确认有声音在放，再试一次。")
            return
        if peak > 0.99:
            y = y * (0.95 / peak)

        self.out_dir.mkdir(parents=True, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        tag = "麦克风" if self.kind == "mic" else "电脑"
        out = self.out_dir / f"录音_{tag}_{stamp}.wav"
        sf.write(str(out), y.astype(np.float32), SR, subtype="PCM_16")
        self.saved = out
        self.lab_hint.setText(f"已保存：{out.name}（{sec/60:.1f} 分钟）")
        self.recorded.emit(str(out))
        QMessageBox.information(
            self, "录音完成",
            f"已保存到素材库：\n{out}\n\n时长 {sec/60:.1f} 分钟")

    def closeEvent(self, e) -> None:
        running = self.stream is not None or self.thread is not None
        if running:
            r = QMessageBox.question(
                self, "还在录音", "正在录音，关闭会丢掉这段。确定关闭吗？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                e.ignore()
                return
            self.timer.stop()
            self._stop_flag = True
            try:
                if self.stream is not None:
                    self.stream.stop()
                    self.stream.close()
            except Exception:
                pass
            self.stream = None
        e.accept()
