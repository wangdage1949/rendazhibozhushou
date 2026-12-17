# -*- coding: utf-8 -*-
"""实时变声页：把麦克风里的声音实时换成克隆音色。

实现方式
--------
变声引擎要 torch + CUDA（约 5GB），塞不进本程序的 exe，所以引擎跑在独立进程里
（realtime_vc\\vc_worker.py，用 Python 3.11 的独立环境），本页通过 QProcess
用 JSON 行协议跟它通信。

对用户来说就是本软件的一个页签，不用另外开程序。
"""
from __future__ import annotations

import hashlib
import json
from pathlib import Path

from PyQt5.QtCore import QProcess, QProcessEnvironment, Qt, QTimer
from PyQt5.QtWidgets import (QComboBox, QDoubleSpinBox, QFileDialog,
                             QSpinBox,
                             QSlider, QCheckBox, QPushButton,
                             QGridLayout, QHBoxLayout, QLabel, QMessageBox,
                             QVBoxLayout, QWidget)

from core.clone import list_voices, synth_clone
from core.config import CFG, app_dir, data_dir, voice_lib_dir
from core.prompts import CLONE_SAMPLE_TEXT
from core.vc import engine_dir as _engine_dir
from core.worker import Task
from ui import widgets as W

CREATE_NO_WINDOW = 0x08000000


def find_engine() -> Path | None:
    """定位 realtime_vc 目录（实现在 core.vc，这里保留原名给其它页面用）"""
    return _engine_dir()


class PageRealtime(QWidget):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.engine = find_engine()
        # 实时变声引擎：seedvc（零样本/精细训练）或 rvc（专属模型，音色更像）
        self._engine_kind = str(CFG.get("vc.engine", "seedvc") or "seedvc")
        self.proc: QProcess | None = None
        self._buf = ""
        self._ready = False
        self._running = False
        self._closing = False
        self._budget_ms = 250.0
        self._ins: list = []
        self._outs: list = []
        self._auto_switched = False
        self._last_in_db = -120.0
        self._build()
        # 换设备后问一下引擎：这两个设备能不能一起开流
        self._check_timer = QTimer(self)
        self._check_timer.setSingleShot(True)
        self._check_timer.setInterval(250)
        self._check_timer.timeout.connect(self._do_check)
        self.sp_gate.valueChanged.connect(self._on_gate_changed)
        self.cb_ref.currentIndexChanged.connect(self._on_ref_changed)
        self.cb_in.currentIndexChanged.connect(self._schedule_check)
        self.cb_out.currentIndexChanged.connect(self._schedule_check)
        self.cb_gpu.currentIndexChanged.connect(self._on_gpu_changed)
        # 只尝试启动一次：如果引擎崩了，自动重启会变成死循环，
        # 改成让用户点「重新启动引擎」自己决定。
        QTimer.singleShot(400, self._ensure_worker)

    # ------------------------------------------------------------ 界面
    def _build(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(16)

        # ---------- 左：设置 ----------
        left = QVBoxLayout()
        left.setSpacing(10)

        head = QHBoxLayout()
        head.addWidget(W.label("实时变声", "h1"))
        head.addStretch(1)
        left.addLayout(head)
        left.addWidget(W.hint("麦克风说话 → 实时换成你克隆的音色。直播时输出选 CABLE Input，"
                              "直播软件里麦克风选 CABLE Output。"))

        g1 = W.group("① 声音与设备")
        v1 = QVBoxLayout(g1)
        v1.setSpacing(8)

        r = QHBoxLayout()
        r.addWidget(W.muted("目标音色"))
        self.cb_ref = QComboBox()
        r.addWidget(self.cb_ref, 1)
        self.btn_pick = W.button("选择文件", "ghost")
        self.btn_pick.clicked.connect(self._pick_ref)
        r.addWidget(self.btn_pick)
        self.btn_dir = W.button("打开目录", "ghost")
        self.btn_dir.clicked.connect(self._open_refs)
        r.addWidget(self.btn_dir)
        v1.addLayout(r)

        r2 = QHBoxLayout()
        r2.addWidget(W.muted("音频接口"))
        self.cb_api = QComboBox()
        self.cb_api.setToolTip("麦克风和输出必须用同一个接口，否则声卡打不开")
        self.cb_api.currentIndexChanged.connect(self._refill_devices)
        r2.addWidget(self.cb_api, 1)
        v1.addLayout(r2)

        r3 = QHBoxLayout()
        r3.addWidget(W.muted("麦克风"))
        self.cb_in = QComboBox()
        r3.addWidget(self.cb_in, 1)
        v1.addLayout(r3)

        r4 = QHBoxLayout()
        r4.addWidget(W.muted("输出到"))
        self.cb_out = QComboBox()
        r4.addWidget(self.cb_out, 1)
        v1.addLayout(r4)

        self.lab_dev = W.hint("")
        v1.addWidget(self.lab_dev)
        left.addWidget(g1)

        g2 = W.group("② 参数")
        grid = QGridLayout(g2)
        grid.setHorizontalSpacing(10)
        grid.setVerticalSpacing(8)

        grid.addWidget(W.muted("模式"), 0, 0)
        self.cb_mode = QComboBox()
        self.cb_mode.addItem("实时变声（Seed-VC，延迟 0.3 秒）", "realtime")
        self.cb_mode.addItem("级联朗读（识别→克隆音色，延迟约 1.1 秒）", "cascade")
        self.cb_mode.currentIndexChanged.connect(self._on_mode_changed)
        grid.addWidget(self.cb_mode, 0, 1)

        grid.addWidget(W.muted("质量"), 0, 2)
        self.cb_steps = QComboBox()
        for n, t in [(8, "流畅（8 步）"), (10, "均衡（10 步，推荐）"),
                     (16, "高（16 步）"), (25, "最高（25 步，可能跟不上）")]:
            self.cb_steps.addItem(t, n)
        self.cb_steps.setCurrentIndex(1)
        grid.addWidget(self.cb_steps, 0, 3)

        grid.addWidget(W.muted("音色厚度"), 1, 2)
        eq_row = QHBoxLayout()
        self.sp_eq = QSlider(Qt.Horizontal)
        self.sp_eq.setRange(-12, 0)
        _eq = CFG.get("vc.eq_gain")
        # 默认 -7：实测这一档能把变声输出偏亮的高频压回目标水平
        self.sp_eq.setValue(int(_eq) if _eq is not None else -7)
        self.sp_eq.setToolTip(
            "变声输出的高频比目标音色多 6~8dB，听起来薄、尖。\n"
            "往左拉（负数）把高频压下来，声音更厚。\n默认 -7 dB，实测能把各频段误差压到 ±1 dB。")
        self.sp_eq.valueChanged.connect(self._on_eq_changed)
        self.lab_eq = W.muted(f"{self.sp_eq.value()} dB")
        self.lab_eq.setFixedWidth(48)
        eq_row.addWidget(self.sp_eq, 1)
        eq_row.addWidget(self.lab_eq)
        grid.addLayout(eq_row, 1, 3)

        grid.addWidget(W.muted("响应"), 2, 0)
        self.cb_block = QComboBox()
        for v, t in [(0.18, "0.18 秒（更快）"), (0.25, "0.25 秒（推荐）"),
                     (0.32, "0.32 秒（更稳）")]:
            self.cb_block.addItem(t, v)
        self.cb_block.setCurrentIndex(1)
        self.cb_block.currentIndexChanged.connect(self._on_block_changed)
        grid.addWidget(self.cb_block, 2, 1)

        grid.addWidget(W.muted("显卡"), 3, 0)
        self.cb_gpu = QComboBox()
        try:
            from core.gpu import gpu_label, list_gpus
            _gs = list_gpus()
            for g in _gs:
                self.cb_gpu.addItem(gpu_label(g), g["index"])
            if not _gs:
                self.cb_gpu.addItem("GPU 0", 0)
        except Exception:
            self.cb_gpu.addItem("GPU 0", 0)
        self.cb_gpu.setToolTip(
            "变声用哪张显卡。\n"
            "同时开实时变脸时，把两个放到不同显卡上，就不会互相抢算力。")
        grid.addWidget(self.cb_gpu, 3, 1)

        grid.addWidget(W.muted("输出音量"), 3, 2)
        g_row = QHBoxLayout()
        self.sp_gain = QSlider(Qt.Horizontal)
        self.sp_gain.setRange(-12, 18)
        _g = CFG.get("vc.out_gain_db")
        self.sp_gain.setValue(int(_g) if _g is not None else 2)
        self.sp_gain.setToolTip(
            "范围 -12 ~ +18dB。模型输出本身就偏响，撞限幅会出现毛刺，\n"
            "往下拉到负值也没问题。\n"
            "推太高会让峰值撞上限幅器，反而出现噪音和喘息感——\n"
            "听到沙沙声或一压一放，就是推过头了，往左拉。\n"
            "推满还嫌小就往右拉到底（+18dB），注意别削波。")
        self.sp_gain.valueChanged.connect(self._on_gain_changed)
        self.sp_gain_num = QSpinBox()
        self.sp_gain_num.setRange(-12, 18)
        self.sp_gain_num.setSuffix(" dB")
        self.sp_gain_num.setValue(self.sp_gain.value())
        self.sp_gain_num.setFixedWidth(78)
        # 滑块 → 数字框 由 _on_gain_changed 统一处理；
        # 数字框 → 滑块 单独连，避免双向触发递归
        self.sp_gain_num.valueChanged.connect(self._on_gain_num)
        self.lab_gain = self.sp_gain_num
        g_row.addWidget(self.sp_gain, 1)
        g_row.addWidget(self.sp_gain_num)
        grid.addLayout(g_row, 3, 3)

        grid.addWidget(W.muted("引擎"), 4, 0)
        self.cb_engine = QComboBox()
        self.cb_engine.addItem("Seed-VC（零样本 / 精细训练）", "seedvc")
        self.cb_engine.addItem("RVC（专属模型，音色更像）", "rvc")
        _eng_idx = self.cb_engine.findData(self._engine_kind)
        if _eng_idx >= 0:
            self.cb_engine.setCurrentIndex(_eng_idx)
        self.cb_engine.setToolTip(
            "实时变声用哪套模型：\n"
            "· Seed-VC：零样本即开即用，选任意参考音频；\n"
            "· RVC：用你训练好的专属模型（logs 里的 .pth），\n"
            "  对固定音色的相似度和自然度更高，显卡占用也更低。")
        self.cb_engine.currentIndexChanged.connect(self._on_engine_changed)
        grid.addWidget(self.cb_engine, 4, 1)

        grid.addWidget(W.muted("变调"), 4, 2)
        self.sp_pitch = QSpinBox()
        self.sp_pitch.setRange(-12, 12)
        self.sp_pitch.setSuffix(" 半音")
        self.sp_pitch.setValue(int(CFG.get("vc.rvc_pitch") or 0))
        self.sp_pitch.setToolTip(
            "仅 RVC 引擎有效：输出音高相对原声偏移（半音）。\n"
            "0 = 保持原调；男声变女声可试 +12，反之 -12。")
        self.sp_pitch.valueChanged.connect(
            lambda v: CFG.set("vc.rvc_pitch", int(v)))
        grid.addWidget(self.sp_pitch, 4, 3)

        self.ck_denoise = QCheckBox("前置降噪")
        self.ck_denoise.setChecked(bool(CFG.get("vc.denoise", True)))
        self.ck_denoise.setToolTip(
            "用 DeepFilterNet3 在送进模型前先把底噪去掉（每块约 6ms）。\n"
            "Seed-VC 走的是语义 token 重建，对底噪本身不敏感，\n"
            "但说话时的噪声会污染特征、让输出发毛。\n"
            "关掉可以对比效果——两边差别不大是正常的。")
        self.ck_denoise.toggled.connect(
            lambda v: CFG.set("vc.denoise", bool(v)))
        grid.addWidget(self.ck_denoise, 2, 2)

        self.btn_train = QPushButton("精细训练…")
        self.btn_train.setToolTip(
            "用你自己的录音训一个专属音色（Seed-VC 微调）。\n"
            "素材需要 10~15 分钟单人干净人声，低于 10 分钟训出来会糊。\n"
            "训完自动出现在音色下拉里。")
        self.btn_train.clicked.connect(self._open_train)
        grid.addWidget(self.btn_train, 2, 3)

        grid.addWidget(W.muted("静音门限"), 1, 0)
        self.sp_gate = QDoubleSpinBox()
        self.sp_gate.setRange(-70.0, -20.0)
        self.sp_gate.setSingleStep(1.0)
        self.sp_gate.setValue(-45.0)
        self.sp_gate.setSuffix(" dB")
        self.sp_gate.setToolTip(
            "麦克风音量低于这个值就输出静音，防止底噪被模型编成人声。\n"
            "环境吵就把这个值往上调（-40、-35）")
        grid.addWidget(self.sp_gate, 1, 1)

        self.btn_cal = W.button("测噪音", "ghost")
        self.btn_cal.setToolTip("安静别说话，点一下：把门限设到比当前环境噪音高 6dB")
        self.btn_cal.clicked.connect(self._calibrate_gate)
        grid.addWidget(self.btn_cal, 1, 2)
        left.addWidget(g2)

        self.lab_tip = W.hint("")
        left.addWidget(self.lab_tip)
        left.addStretch(1)
        root.addLayout(left, 3)

        # ---------- 右：状态 ----------
        right = QVBoxLayout()
        right.setSpacing(10)
        g3 = W.group("运行状态")
        v3 = QVBoxLayout(g3)
        v3.setSpacing(10)

        self.lab_in = QLabel("输入电平：—")
        self.lab_in.setToolTip(
            "说话时这个数字应跳到 -40 dB 以上；一直是「静音」说明麦克风没收到声音，"
            "检查「音频接口」选的是不是你在用的那个麦克风")
        v3.addWidget(self.lab_in)
        self.lab_state = QLabel("正在启动引擎…")
        self.lab_state.setWordWrap(True)
        v3.addWidget(self.lab_state)

        st = QGridLayout()
        st.setHorizontalSpacing(14)
        st.setVerticalSpacing(6)
        st.addWidget(W.muted("算法延迟"), 0, 0)
        self.lab_lat = W.label("—", "h1")
        st.addWidget(self.lab_lat, 0, 1)
        st.addWidget(W.muted("每块耗时"), 1, 0)
        self.lab_blk = W.label("—", "h1")
        st.addWidget(self.lab_blk, 1, 1)
        st.addWidget(W.muted("超时次数"), 2, 0)
        self.lab_over = W.label("0", "h1")
        st.addWidget(self.lab_over, 2, 1)
        v3.addLayout(st)

        self.btn_start = W.button("开始变声", "primary")
        self.btn_start.setMinimumHeight(40)
        self.btn_start.clicked.connect(self._start)
        self.btn_start.setEnabled(False)
        v3.addWidget(self.btn_start)

        self.btn_stop = W.button("停止", "ghost")
        self.btn_stop.setMinimumHeight(36)
        self.btn_stop.clicked.connect(self._stop)
        self.btn_stop.setEnabled(False)
        v3.addWidget(self.btn_stop)

        # 试听：把送出去的变声结果录下来回放
        rec_row = QHBoxLayout()
        self.btn_rec = W.button("● 开始录制", "ghost")
        self.btn_rec.setToolTip(
            "把正在送出的变声结果录下来，保存到音频库（和单人配音同一个目录），\n"
            "之后到「播放器」页就能听。录的是输出给直播软件的那一路。")
        self.btn_rec.clicked.connect(self._toggle_rec)
        self.btn_rec.setEnabled(False)
        rec_row.addWidget(self.btn_rec)
        self.btn_open_audio = W.button("打开音频目录", "ghost")
        self.btn_open_audio.clicked.connect(self._open_audio_dir)
        rec_row.addWidget(self.btn_open_audio)
        rec_row.addStretch(1)
        v3.addLayout(rec_row)

        self._rec_path = ""
        self._rec_sec = 0
        self._rec_tick = QTimer(self)
        self._rec_tick.setInterval(1000)
        self._rec_tick.timeout.connect(self._on_rec_tick)

        right.addWidget(g3)
        right.addStretch(1)
        root.addLayout(right, 2)

        if self._engine_kind == "rvc":
            self.cb_mode.setEnabled(False)
        self._update_param_enabled()

    # ------------------------------------------------------------ 引擎进程
    def _ensure_worker(self) -> None:
        if self._closing or self.proc is not None:
            return
        if self._engine_kind == "rvc":
            from core.vc import rvc_dir
            base = rvc_dir()
            worker_name = "rvc_worker.py"
            hint = ("找不到 RVC 引擎目录（rvc_applio）。\n"
                    "请把它放在本程序同级目录，或点下面按钮指定位置。")
        else:
            base = find_engine()
            worker_name = "vc_worker.py"
            hint = ("找不到变声引擎目录（realtime_vc）。\n"
                    "请把它放在本程序同级的 realtime_vc 文件夹里，或点下面按钮指定位置。")
        self.engine = base
        if base is None:
            self.lab_state.setText(hint)
            self.lab_tip.setText(
                '<a href="#" style="color:#4c9aff">指定引擎目录…</a>')
            try:
                self.lab_tip.linkActivated.disconnect()
            except Exception:
                pass
            self.lab_tip.linkActivated.connect(lambda _u: self._pick_engine())
            return

        py = base / ".venv" / "Scripts" / "python.exe"
        worker = base / worker_name

        p = QProcess(self)
        p.setProgram(str(py))
        p.setArguments(["-u", str(worker)])
        p.setWorkingDirectory(str(self.engine))
        p.setProcessChannelMode(QProcess.SeparateChannels)
        # 强制子进程用 UTF-8：Windows 默认按 GBK 编解码管道，
        # 路径里有中文（直播配音助手）就会变成乱码，导致"找不到参考音色"
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUTF8", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        p.setProcessEnvironment(env)
        try:
            p.setCreateProcessArgumentsModifier(
                lambda a: setattr(a, "flags", a.flags | CREATE_NO_WINDOW))
        except Exception:
            pass
        p.readyReadStandardOutput.connect(self._on_out)
        p.readyReadStandardError.connect(self._on_err)
        p.finished.connect(self._on_finished)
        p.errorOccurred.connect(self._on_proc_error)
        self.proc = p
        p.start()
        self.lab_state.setText(
            "正在加载模型（首次约 6 秒）…" if self._engine_kind != "rvc"
            else "正在启动 RVC 引擎…")

    def _send(self, **kw) -> None:
        """发一行 JSON 给引擎。键名用 dict 形式传，避免 'in' 这种关键字冲突。"""
        self._send_dict(kw)

    def _send_dict(self, d: dict) -> None:
        if self.proc is None or self.proc.state() != QProcess.Running:
            return
        self.proc.write((json.dumps(d, ensure_ascii=False) + "\n").encode("utf-8"))

    def _on_err(self) -> None:
        """引擎的调试输出（底层 print 都走 stderr），写进日志备查"""
        if self.proc is None:
            return
        data = bytes(self.proc.readAllStandardError()).decode("utf-8", "ignore")
        if not data.strip():
            return
        try:
            from core.config import data_dir
            p = data_dir() / "vc_engine.log"
            with open(p, "a", encoding="utf-8") as f:
                f.write(data)
        except Exception:
            pass

    def _on_out(self) -> None:
        if self.proc is None:
            return
        self._buf += bytes(self.proc.readAllStandardOutput()).decode("utf-8", "ignore")
        while "\n" in self._buf:
            line, self._buf = self._buf.split("\n", 1)
            line = line.strip()
            if not line.startswith("{"):
                continue
            try:
                ev = json.loads(line)
            except Exception:
                continue
            self._handle(ev)

    def _handle(self, ev: dict) -> None:
        e = ev.get("event")
        if e == "ready":
            self._ready = True
            self._send(cmd="devices")
            self._fill_refs(ev.get("refs") or [])
            if ev.get("device") == "cuda":
                gpu = ev.get("gpu") or "NVIDIA 显卡"
                vram = float(ev.get("vram") or 0)
                txt = f"引擎就绪 · {gpu}"
                if vram:
                    txt += f"（{vram:.0f}GB 显存）"
                self.lab_state.setText(txt)
                self.lab_tip.setText("")
                if 0 < vram < 5:
                    self.lab_tip.setText(
                        "⚠ 显存偏小（<5GB），跑实时可能爆显存，建议关掉游戏/OBS 再试")
                if ev.get("arch_ok") is False:
                    self.lab_tip.setText("⚠ " + (ev.get("arch_msg") or "显卡不被支持"))
                    self.btn_start.setEnabled(False)
                    return
                self.btn_start.setEnabled(True)
            else:
                self.lab_state.setText(
                    "引擎就绪 · 没检测到 NVIDIA 显卡（CUDA）")
                self.lab_tip.setText(
                    "实时变声必须用 NVIDIA 显卡。CPU 比实时慢 100 倍以上，开不起来。\n"
                    "这台机器可以改用「单人配音」页做离线变声（慢一点但能用）。")
                self.btn_start.setEnabled(False)

        elif e == "devices":
            self._fill_devices(ev.get("inputs") or [], ev.get("outputs") or [])

        elif e == "check":
            sr = ev.get("sample_rate")
            if sr:
                self.lab_dev.setText(f"✓ 这两个设备可以一起用（{sr} Hz）")
                self.lab_dev.setStyleSheet("color:#4caf7d;")
            elif not self._auto_switched:
                # WASAPI 要求两个设备采样率严格一致，蓝牙麦克风常常只有 16k，
                # 配 CABLE 的 48k 就失败。MME 由系统重采样，兼容性好得多，
                # 所以这里自动切一次，省得用户自己去试。
                idx = -1
                for i in range(self.cb_api.count()):
                    if "MME" in self.cb_api.itemText(i):
                        idx = i
                        break
                if idx >= 0 and "MME" not in (self.cb_api.currentText() or ""):
                    self._auto_switched = True
                    self.cb_api.setCurrentIndex(idx)
                    self.lab_dev.setText(
                        "已自动切换到 MME 接口（对蓝牙麦克风兼容更好），正在检查…")
                    self.lab_dev.setStyleSheet("color:#8b90a0;")
                    return
                self.lab_dev.setText(
                    "⚠ 这两个设备没有共同支持的采样率，开不起来。"
                    "换一个输出设备，或把上面的「音频接口」换成 MME 试试。")
                self.lab_dev.setStyleSheet("color:#e0a02a;")
            else:
                self.lab_dev.setText(
                    "⚠ 这两个设备没有共同支持的采样率，开不起来。"
                    "换一个麦克风或输出设备。")
                self.lab_dev.setStyleSheet("color:#e0a02a;")

        elif e == "started":
            self._running = True
            lat = ev.get("latency_ms", 0)
            self.lab_lat.setText(f"{lat:.0f} ms")
            self.lab_state.setText(f"正在变声 · 采样率 {ev.get('sample_rate', 48000)} Hz")
            self.btn_start.setEnabled(False)
            self.btn_stop.setEnabled(True)
            self.btn_rec.setEnabled(True)      # 引擎就绪才能录，之前一直是灰的
            # 只有实时模式有音色补偿；级联模式走 TTS，不需要
            if (self.cb_mode.currentData() or "realtime") == "realtime":
                g = int(CFG.get("vc.eq_gain") or 0)
                if g:
                    self._send_dict({"cmd": "eq", "gain": float(g)})
            self._set_editable(False)

        elif e == "status":
            ms = float(ev.get("infer_ms", 0))
            db = float(ev.get("in_db", -120.0))
            self._last_in_db = db
            g = ev.get("gate")
            if ev.get("mode") == "cascade":
                st = {"listening": "听你说…", "asr": "识别中…",
                      "tts": "合成中…", "playing": "播放中…"}.get(
                          ev.get("state", ""), ev.get("state", ""))
                txt = ev.get("text") or ""
                lat = f"　响应 {ms:.0f}ms" if ms > 0 else ""
                self.lab_state.setText(
                    f"级联 · {st}{lat}" + (f"　「{txt[:20]}」" if txt else ""))
                self.lab_in.setText(f"输入电平：{db:.0f} dB　门限 {g:.0f} dB")
                return
            noise = ev.get("noise")
            if db <= -90:
                txt = "输入电平：静音（麦克风没收到声音？）"
            else:
                txt = f"输入电平：{db:.0f} dB"
            if noise is not None:
                txt += f"　环境噪声 {noise:.0f} dB → 门限 {g:.0f} dB"
            self.lab_in.setText(txt)
            # 校准后同步门限显示（不触发回传）
            if g is not None and abs(float(g) - self.sp_gate.value()) > 0.5:
                self.sp_gate.blockSignals(True)
                self.sp_gate.setValue(float(g))
                self.sp_gate.blockSignals(False)
            steps = int(ev.get("steps", 0))
            self.lab_state.setText(
                f"正在变声 · 输入 {db:.0f} dB　门限 {self.sp_gate.value():.0f} dB"
                + (f"　{steps} 步" if steps else ""))
            self.lab_blk.setText(f"{ms:.0f} ms")
            color = ("#4c9aff" if ms < self._budget_ms * 0.8
                     else ("#e0a02a" if ms < self._budget_ms else "#e05555"))
            self.lab_blk.setStyleSheet(f"color:{color};")
            self.lab_over.setText(str(ev.get("overruns", 0)))

        elif e == "ref_switching":
            self.lab_state.setText(f"正在切换音色：{ev.get('name', '')}…")

        elif e == "rec_done":
            self._on_rec_done(ev)

        elif e == "ref_ok":
            self.lab_state.setText(f"已切换到 {ev.get('name', '')}")

        elif e == "gpu_ready":
            g = ev.get("gpu") or ""
            vram = float(ev.get("vram") or 0)
            txt = f"引擎就绪 · {g}" if g else "引擎就绪"
            if vram:
                txt += f"（{vram:.0f}GB 显存）"
            self.lab_state.setText(txt)

        elif e == "stopped":
            if self._rec_tick.isActive():
                self._rec_tick.stop()
                self._send_dict({"cmd": "record", "action": "stop"})
                self.btn_rec.setText("● 开始录制")
            self._running = False
            self.btn_rec.setEnabled(False)
            self.btn_rec.setText("录 5 秒试听")
            self.lab_state.setText("已停止")
            self.btn_start.setEnabled(self._ready)
            self.btn_stop.setEnabled(False)
            self._set_editable(True)

        elif e == "error":
            msg = ev.get("message", "")
            # 完整错误同时写日志，弹窗里的文字可能被截断、也不方便复制
            try:
                from core.config import data_dir
                with open(data_dir() / "vc_engine.log", "a", encoding="utf-8") as f:
                    f.write("\n[page] " + msg + "\n")
            except Exception:
                pass
            self.lab_state.setText("出错了：" + msg.split("\n")[0][:120])
            if self._running:
                self._running = False
                self.btn_start.setEnabled(self._ready)
                self.btn_stop.setEnabled(False)
                self._set_editable(True)
            box = QMessageBox(self)
            box.setWindowTitle("实时变声")
            box.setIcon(QMessageBox.Warning)
            box.setText(msg[:900])
            box.setInformativeText("完整错误已写入 %APPDATA%\\TTSStudio\\vc_engine.log")
            box.setTextInteractionFlags(Qt.TextSelectableByMouse)
            box.exec_()

    def _on_finished(self, code, _status) -> None:
        self._ready = False
        self._running = False
        self.proc = None
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(False)
        self._set_editable(True)
        if self._closing:
            return
        self.lab_state.setText(
            f"引擎已退出（代码 {code}）。点下面「重新启动引擎」重试。")
        self.lab_tip.setText('<a href="#" style="color:#4c9aff">重新启动引擎</a>')
        try:
            self.lab_tip.linkActivated.disconnect()
        except Exception:
            pass
        self.lab_tip.linkActivated.connect(lambda _u: self._restart_worker())

    def _restart_worker(self) -> None:
        self.lab_tip.setText("")
        self.lab_state.setText("正在重新启动引擎…")
        self._ensure_worker()

    def _on_proc_error(self, err) -> None:
        if err == QProcess.FailedToStart:
            self.lab_state.setText("引擎启动失败：找不到 Python 环境（.venv）")
            self.proc = None

    # ------------------------------------------------------------ 填充
    @staticmethod
    def _lib_ref_path(vid: str) -> Path:
        """库里音色没有样本音频，用服务商念一句固定的话生成参考，缓存在这里"""
        h = hashlib.md5(vid.encode("utf-8")).hexdigest()[:12]
        return voice_lib_dir() / "refcache" / f"{h}.wav"

    def _fill_refs(self, names: list[str]) -> None:
        cur = self.cb_ref.currentData()
        self.cb_ref.clear()
        if self._engine_kind == "rvc":
            try:
                from core.vc import list_rvc_models
                for m in list_rvc_models():
                    self.cb_ref.addItem(
                        f"◆ {m['name']}（RVC · {m.get('size_mb', 0)}MB）",
                        {"kind": "rvc", "model": m["model"],
                         "index": m.get("index", ""), "name": m["name"]})
            except Exception:
                pass
            if self.cb_ref.count() == 0:
                self.cb_ref.addItem("（没有 RVC 模型，请先训练）", None)
            if cur:
                for i in range(self.cb_ref.count()):
                    d = self.cb_ref.itemData(i)
                    if isinstance(d, dict) and d.get("kind") == "rvc" \
                            and d.get("model") == cur.get("model"):
                        self.cb_ref.setCurrentIndex(i)
                        break
            return
        # 1) refs 目录里的 wav
        base = (self.engine / "refs") if self.engine else None
        if base and base.exists():
            for p in sorted(base.glob("*.wav")):
                # 真人录音标星：之前踩过坑，refs 里混着一堆程序克隆的假参考，
                # 选错就怎么调都不像
                mark = "[真人] " if "real" in p.stem.lower() else ""
                self.cb_ref.addItem(f"{mark}{p.stem}",
                                    {"kind": "file", "path": str(p)})
        # 2) 本地音色库（声音克隆页做出来的）
        try:
            for v in list_voices():
                vid = v.get("id") or ""
                if not vid:
                    continue
                cached = self._lib_ref_path(vid).exists()
                mark = "★ " if cached else "☆ "
                self.cb_ref.addItem(f"{mark}{v.get('name','?')}（本地库）",
                                    {"kind": "lib", "id": vid,
                                     "name": v.get("name", "")})
        except Exception:
            pass
        # 3) 训练出来的精细模型（runs/*/meta.json）
        try:
            from core.vc import list_models as _list_ft
            for m in _list_ft():
                self.cb_ref.addItem(
                    f"◆ {m['name']}（精细 · {m.get('minutes', 0)} 分钟素材）",
                    {"kind": "ft", "model": m["model"],
                     "ref": m["ref"], "name": m["name"]})
        except Exception:
            pass
        if self.cb_ref.count() == 0:
            self.cb_ref.addItem("（没有可用音色）", None)

        # 默认选中带 [真人] 标记的那个（真人录音）。
        # 之前踩过坑：refs 里混着程序克隆的假参考，排在最前面，
        # 用户顺手就选了，结果怎么调都不像。
        if not cur:
            for i in range(self.cb_ref.count()):
                if self.cb_ref.itemText(i).startswith("[真人]"):
                    self.cb_ref.setCurrentIndex(i)
                    break
        if cur:
            for i in range(self.cb_ref.count()):
                d = self.cb_ref.itemData(i)
                if isinstance(d, dict) and d == cur:
                    self.cb_ref.setCurrentIndex(i)
                    break

    def _ensure_lib_ref(self, vid: str, on_ready=None) -> None:
        """库里音色第一次用，先让服务商念一段当参考音频（之后走缓存）"""
        out = self._lib_ref_path(vid)
        if out.exists() and out.stat().st_size > 4096:
            if on_ready:
                on_ready()
            return
        out.parent.mkdir(parents=True, exist_ok=True)
        self._ref_vid = vid

        # 优先用克隆时的原始录音：真人原声，语速和音色都比 TTS 合成的好，
        # 而且不会被 TTS 默认语速带快（实测快 34%）。
        sample = ""
        try:
            for v in (CFG.get("clone.voices", []) or []):
                if v.get("id") == vid:
                    sample = v.get("sample") or ""
                    break
        except Exception:
            sample = ""
        if sample and Path(sample).exists():
            self.lab_state.setText("正在用原始录音生成参考音频…")
            self.repaint()
            try:
                import librosa
                import soundfile as sf
                y, _sr = librosa.load(str(sample), sr=48000, mono=True)
                if len(y) > 48000 * 25:          # 参考太长反而拖慢推理
                    y = y[:48000 * 25]
                sf.write(str(out), y, 48000)
                self.lab_state.setText("参考音频已就绪（原始录音）")
                self._fill_refs([])
                if on_ready:
                    on_ready()
                return
            except Exception:
                pass          # 读不了就退回 TTS 生成

        self.lab_state.setText("正在为这个音色生成参考音频（只需一次）…")
        # speed=0.72：TTS 默认念得太快（实测 5.9 字/秒），对齐真人参考的 4.1 字/秒，
        # Seed-VC 会继承参考的韵律风格，参考快 → 变声输出也快
        t = Task(synth_clone, CLONE_SAMPLE_TEXT, vid, out, 0.72)
        self._ref_task = t
        t.ok.connect(lambda _p: self._on_lib_ref_ok(on_ready))
        t.fail.connect(self._on_lib_ref_fail)
        t.start()

    def _on_lib_ref_ok(self, on_ready=None) -> None:
        # synth_clone 返回的是 MP3，但文件扩展名是 .wav。
        # 转成真正的 48kHz 单声道 wav：变声模型读参考时更稳、音质更好。
        try:
            import librosa
            import soundfile as sf
            p = self._lib_ref_path(getattr(self, "_ref_vid", "") or "")
            if p.exists():
                head = p.read_bytes()[:4]
                if head[:3] == b"ID3" or head[:2] == b"\xff\xfb":
                    y, _sr = librosa.load(str(p), sr=48000, mono=True)
                    sf.write(str(p), y, 48000)
        except Exception:
            pass
        self.lab_state.setText("参考音频已就绪")
        self._fill_refs([])
        if on_ready:
            on_ready()

    def _on_lib_ref_fail(self, msg: str) -> None:
        self.lab_state.setText("生成参考音频失败")
        QMessageBox.warning(
            self, "生成参考音频失败",
            f"{msg.splitlines()[0]}\n\n"
            "这个音色需要在「声音克隆」页对应的服务商 Key 有效。"
            "也可以直接用 refs 目录里的 wav。")

    def _fill_devices(self, ins: list, outs: list) -> None:
        """按音频接口分组。PortAudio 不允许跨接口开流（PaErrorCode -9993）。"""
        self._ins = ins
        self._outs = outs
        apis: list[str] = []
        for row in list(ins) + list(outs):
            a = row[2] if len(row) > 2 else ""
            if a and a not in apis:
                apis.append(a)
        self.cb_api.blockSignals(True)
        self.cb_api.clear()
        for a in apis:
            self.cb_api.addItem(a, a)
        self.cb_api.blockSignals(False)
        # 默认 WASAPI（延迟最低、支持虚拟声卡）
        for i, a in enumerate(apis):
            if "WASAPI" in a:
                self.cb_api.setCurrentIndex(i)
                break
        self._refill_devices()

    def _refill_devices(self) -> None:
        api = self.cb_api.currentData()
        if not api:
            return
        ins = [r for r in getattr(self, "_ins", []) if (len(r) < 3 or r[2] == api)]
        outs = [r for r in getattr(self, "_outs", []) if (len(r) < 3 or r[2] == api)]

        for cb, items, want_out in ((self.cb_in, ins, False),
                                    (self.cb_out, outs, True)):
            cb.clear()
            for row in items:
                cb.addItem(row[1], row[0])
            pick = -1
            for i in range(cb.count()):
                t = cb.itemText(i)
                if want_out and "CABLE Input" in t:
                    pick = i
                    break
                if not want_out and "CABLE" not in t and "Sound Mapper" not in t:
                    pick = i
                    break
            if pick < 0 and cb.count():
                pick = 0
            if pick >= 0:
                cb.setCurrentIndex(pick)
        self._schedule_check()

    def _schedule_check(self) -> None:
        if not self._ready:
            return
        self._check_timer.start()

    def _do_check(self) -> None:
        if not self._ready:
            return
        self._send_dict({"cmd": "check",
                         "in": self.cb_in.currentData(),
                         "out": self.cb_out.currentData()})

    def _set_editable(self, on: bool) -> None:
        for w in (self.cb_api, self.cb_in, self.cb_out,
                  self.cb_steps, self.cb_block, self.sp_gate,
                  self.btn_pick, self.btn_dir, self.cb_gpu, self.cb_engine,
                  self.sp_pitch):
            w.setEnabled(on)
        # 音色下拉始终可用：运行中切换不用停
        self.cb_ref.setEnabled(True)
        if on:
            self._update_param_enabled()

    # ------------------------------------------------------------ 动作
    def _open_audio_dir(self) -> None:
        import os
        from core.config import audio_dir
        os.startfile(str(audio_dir()))

    def _toggle_rec(self) -> None:
        # 正在录 → 停止
        if self._rec_tick.isActive():
            self._stop_rec()
            return
        if not self._running:
            self.lab_state.setText("先点「开始变声」")
            return
        from core.config import audio_dir
        import time as _t
        out = audio_dir() / f"变声录制_{_t.strftime('%Y%m%d_%H%M%S')}.wav"
        self._rec_path = str(out)
        self._rec_sec = 0
        self._send_dict({"cmd": "record", "action": "start",
                         "path": self._rec_path})
        self.btn_rec.setText("■ 停止录制（0 秒）")
        self.lab_state.setText("录制中，说完点「停止录制」")
        self._rec_tick.start()

    def _on_rec_tick(self) -> None:
        self._rec_sec += 1
        self.btn_rec.setText(f"■ 停止录制（{self._rec_sec} 秒）")

    def _stop_rec(self) -> None:
        self._rec_tick.stop()
        self._send_dict({"cmd": "record", "action": "stop"})
        self.btn_rec.setText("● 开始录制")

    def _on_rec_done(self, ev: dict) -> None:
        path = ev.get("path") or ""
        secs = float(ev.get("seconds") or 0)
        peak = float(ev.get("peak") or 0)
        self.btn_rec.setText("● 开始录制")
        if not (path and Path(path).exists()) or secs < 0.2:
            self.lab_state.setText("没录到音频（引擎可能已经停了）")
            return
        name = Path(path).name
        if peak < 0.01:
            self.lab_state.setText(
                f"已保存 {name}（{secs:.1f} 秒），但几乎没有声音——"
                "检查「音频接口」的麦克风是否选对")
        else:
            self.lab_state.setText(
                f"已保存 {name}（{secs:.1f} 秒，峰值 {peak:.2f}），到「播放器」页试听")

    def _on_ref_changed(self, _idx: int) -> None:
        """运行中换音色：直接下发给引擎，不用停止"""
        if not self._running:
            return
        d = self.cb_ref.currentData()
        if not isinstance(d, dict):
            return
        if self._engine_kind == "rvc":
            model = d.get("model") or ""
            if not model or not Path(model).exists():
                return
            self._send_dict({"cmd": "ref", "model": model,
                             "index": d.get("index") or ""})
            self.lab_state.setText("正在切换 RVC 模型…")
            return
        if d.get("kind") == "lib":
            p = self._lib_ref_path(d.get("id") or "")
            if not (p.exists() and p.stat().st_size > 4096):
                # 还没生成参考音频：先转出来，好了再切
                self._ensure_lib_ref(
                    d.get("id") or "",
                    on_ready=lambda: self._on_ref_changed(-1))
                return
            path = str(p)
        else:
            path = d.get("path") or ""
            if not path or not Path(path).exists():
                return
        self._send_dict({"cmd": "ref", "path": path})
        self.lab_state.setText("正在切换音色…")

    def _on_gain_num(self, v: int) -> None:
        if self.sp_gain.value() != v:
            self.sp_gain.setValue(v)

    def _on_gain_changed(self, v: int) -> None:
        if self.sp_gain_num.value() != v:
            self.sp_gain_num.blockSignals(True)
            self.sp_gain_num.setValue(v)
            self.sp_gain_num.blockSignals(False)
        CFG.set("vc.out_gain_db", int(v))
        self._send_dict({"cmd": "vol", "db": float(v)})

    def _open_train(self) -> None:
        if not self.engine:
            QMessageBox.information(
                self, "找不到引擎目录",
                "实时变声引擎目录没设置好，无法训练。")
            return
        from ui.dlg_train import TrainDialog
        dlg = TrainDialog(self.engine, self)
        dlg.trained.connect(
            lambda n: self._after_train(n, bool(dlg.autostart)))
        dlg.exec_()

    def _after_train(self, name: str, autostart: bool) -> None:
        """训练完成：刷新音色列表；勾了「立即变声」就选上新模型并启动"""
        self._reload_refs()
        if not name:
            return
        idx = -1
        for i in range(self.cb_ref.count()):
            d = self.cb_ref.itemData(i)
            if isinstance(d, dict) and d.get("kind") == "ft" \
                    and d.get("name") == name:
                idx = i
                break
        if idx < 0:
            self.lab_state.setText(f"训练完成：{name}（没在列表里找到，请点刷新）")
            return
        self.cb_ref.setCurrentIndex(idx)
        if not autostart:
            self.lab_state.setText(f"训练完成：{name}，已选为目标音色")
            return
        self.lab_state.setText(f"训练完成：{name}，正在启动变声…")
        # 用 QTimer 挪出当前调用栈，避免在信号里直接重启进程
        QTimer.singleShot(300, self._restart_with_current)

    def _restart_with_current(self) -> None:
        """按当前选择重启动变声（训练完自动切音色用）"""
        try:
            if self.proc is not None and self.proc.state() == QProcess.Running:
                self._send_dict({"cmd": "stop"})
        except Exception:
            pass
        QTimer.singleShot(500, self._start)

    def _reload_refs(self) -> None:
        """训练完刷新音色下拉，新模型立刻能选"""
        names = []
        try:
            from core.vc import list_models
            names = [m.get("name", "") for m in list_models()]
        except Exception:
            pass
        self._fill_refs(names)
        if names:
            self.lab_state.setText(f"训练完成，音色列表已更新（{len(names)} 个精细模型）")

    def _update_param_enabled(self) -> None:
        """按当前模式/引擎启用对应参数，避免把无效参数留在可点状态。"""
        cascade = self.cb_mode.currentData() == "cascade"
        rvc = self._engine_kind == "rvc"
        for w in (self.cb_steps, self.ck_denoise, self.sp_eq):
            w.setEnabled((not cascade) and (not rvc))
        self.cb_block.setEnabled(not cascade)
        self.sp_gate.setEnabled(not cascade)
        self.sp_pitch.setEnabled(rvc and not cascade)
        self.btn_train.setEnabled((not rvc) and (not cascade))
        self.btn_cal.setEnabled(not cascade)
        self.cb_mode.setItemText(
            0, "实时变声（RVC，延迟约 0.2 秒）" if rvc
            else "实时变声（Seed-VC，延迟 0.3 秒）")

    def _on_mode_changed(self) -> None:
        self._update_param_enabled()
        cascade = self.cb_mode.currentData() == "cascade"
        if cascade:
            self.lab_state.setText(
                "级联模式：说完一句停顿 0.4 秒，约 1.1 秒后用克隆音色念出来。"
                "只能用「本地库」音色。")
        else:
            self.lab_state.setText("实时变声模式")

    def _on_engine_changed(self, _idx: int) -> None:
        kind = self.cb_engine.currentData() or "seedvc"
        if kind == self._engine_kind:
            return
        if self._running:
            QMessageBox.information(self, "正在变声", "请先点「停止」，再切换引擎。")
            self.cb_engine.blockSignals(True)
            i = self.cb_engine.findData(self._engine_kind)
            if i >= 0:
                self.cb_engine.setCurrentIndex(i)
            self.cb_engine.blockSignals(False)
            return
        self._engine_kind = kind
        CFG.set("vc.engine", kind)
        if kind == "rvc":
            # RVC 不支持级联，模式强制回到实时
            self.cb_mode.blockSignals(True)
            self.cb_mode.setCurrentIndex(0)
            self.cb_mode.blockSignals(False)
            self.cb_mode.setEnabled(False)
        else:
            self.cb_mode.setEnabled(True)
        self._update_param_enabled()
        self._switch_engine()

    def _switch_engine(self) -> None:
        """换引擎：停掉当前引擎进程，按新引擎重新拉起。"""
        self._ready = False
        self._running = False
        self.btn_start.setEnabled(False)
        self.btn_stop.setEnabled(False)
        self.btn_rec.setEnabled(False)
        self.lab_tip.setText("")
        if self.proc is not None:
            try:
                self.proc.finished.disconnect()
            except Exception:
                pass
            try:
                self._send(cmd="quit")
                if not self.proc.waitForFinished(2000):
                    self.proc.kill()
                    self.proc.waitForFinished(800)
            except Exception:
                pass
            self.proc = None
        self._buf = ""
        self.engine = None
        self.lab_state.setText("正在切换引擎…")
        self._ensure_worker()

    def _on_gpu_changed(self, _idx: int) -> None:
        """界面换了显卡：还没开始变声时让引擎把模型挪过去预热。"""
        if not self._ready or self._running:
            return
        try:
            idx = int(self.cb_gpu.currentData() or 0)
        except Exception:
            idx = 0
        self._send_dict({"cmd": "gpu", "index": idx})
        self.lab_state.setText(f"正在切换到显卡 {idx}…")

    def _on_eq_changed(self, v: int) -> None:
        self.lab_eq.setText(f"{v} dB")
        CFG.set("vc.eq_gain", int(v))
        if self._running:
            self._send_dict({"cmd": "eq", "gain": float(v)})

    def _on_block_changed(self) -> None:
        self._budget_ms = float(self.cb_block.currentData()) * 1000

    def _pick_ref(self) -> None:
        base = str(self.engine / "refs") if self.engine else ""
        f, _ = QFileDialog.getOpenFileName(self, "选择参考音色", base,
                                           "音频 (*.wav *.mp3 *.flac *.m4a)")
        if not f:
            return
        data = {"kind": "file", "path": f}
        i = self.cb_ref.findData(data)
        if i < 0:
            self.cb_ref.addItem(Path(f).stem, data)
            i = self.cb_ref.count() - 1
        self.cb_ref.setCurrentIndex(i)

    def _open_refs(self) -> None:
        import os
        if not self.engine:
            return
        d = self.engine / "refs"
        d.mkdir(exist_ok=True)
        os.startfile(str(d))

    def _pick_engine(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择引擎目录")
        if not d:
            return
        p = Path(d)
        if self._engine_kind == "rvc":
            cfg_key, worker, sub = "vc.rvc_dir", "rvc_worker.py", "rvc_applio"
        else:
            cfg_key, worker, sub = "vc.engine_dir", "vc_worker.py", "realtime_vc"
        if (p / worker).is_file():
            CFG.set(cfg_key, str(p))
            self.engine = p
            self.lab_tip.setText("")
            self._ensure_worker()
        elif (p / sub / worker).is_file():
            CFG.set(cfg_key, str(p / sub))
            self.engine = p / sub
            self.lab_tip.setText("")
            self._ensure_worker()
        else:
            QMessageBox.information(
                self, "不对",
                f"这个目录里没有 {worker}，请选 {sub} 文件夹")

    def _start(self) -> None:
        if not self._ready:
            return
        payload = {"cmd": "start",
                   "in": self.cb_in.currentData(),
                   "out": self.cb_out.currentData(),
                   "steps": int(self.cb_steps.currentData()),
                   "block": float(self.cb_block.currentData()),
                   "gate": float(self.sp_gate.value()),
                   "denoise": bool(self.ck_denoise.isChecked()),
                   "out_gain": float(self.sp_gain.value()),
                   "gpu": int(self.cb_gpu.currentData() or 0),
                   "mode": self.cb_mode.currentData() or "realtime"}
        if payload["mode"] == "cascade":
            d0 = self.cb_ref.currentData()
            if not isinstance(d0, dict) or d0.get("kind") != "lib":
                QMessageBox.information(
                    self, "级联模式需要克隆音色",
                    "级联模式要用 TTS 合成，只能选「本地库」里的克隆音色。\n"
                    "refs 目录里的真实录音是给实时变声用的。")
                return
            payload["voice"] = d0.get("id") or ""

        # RVC 引擎：目标是训练好的 .pth 模型，不需要参考音频
        if self._engine_kind == "rvc":
            d = self.cb_ref.currentData()
            if not isinstance(d, dict) or d.get("kind") != "rvc":
                QMessageBox.information(
                    self, "先选 RVC 模型",
                    "当前是 RVC 引擎，请在「目标音色」里选择一个 RVC 模型。\n"
                    "没有模型的话先训练一个，或把「引擎」切回 Seed-VC。")
                return
            model = d.get("model") or ""
            if not model or not Path(model).exists():
                QMessageBox.information(
                    self, "模型文件不见了", "这个 RVC 模型文件已不存在，请重新选择。")
                return
            payload["model"] = model
            payload["index"] = d.get("index") or ""
            payload["pitch"] = int(self.sp_pitch.value())
            payload["index_rate"] = 0.75 if d.get("index") else 0.0
            payload["protect"] = 0.33
            payload["engine"] = "rvc"
            payload.pop("steps", None)
            self._budget_ms = float(self.cb_block.currentData()) * 1000
            self._send_dict(payload)
            self.lab_state.setText("正在加载 RVC 模型（首次约 20~30 秒）…")
            return

        # SSSVIP 组合页调用：直接指定参考音频，跳过下拉校验
        if getattr(self, "_ext_ref", None):
            payload["ref"] = self._ext_ref
            self._ext_ref = None
            self._budget_ms = float(self.cb_block.currentData()) * 1000
            self._send_dict(payload)
            self.lab_state.setText("正在启动…")
            return

        d = self.cb_ref.currentData()
        if not isinstance(d, dict):
            QMessageBox.information(self, "先选音色", "请选择一个参考音色")
            return
        if d.get("kind") == "lib":
            p = self._lib_ref_path(d.get("id") or "")
            if not (p.exists() and p.stat().st_size > 4096):
                # 库里音色还没生成参考音频：先生成，好了自动接着启动
                self._ensure_lib_ref(d.get("id") or "", on_ready=self._start)
                return
            payload["ref"] = str(p)
        elif d.get("kind") == "ft":
            ref = d.get("ref") or ""
            if not ref or not Path(ref).exists():
                QMessageBox.information(
                    self, "参考音频不见了",
                    "这个精细模型缺少参考音频，请重新训练。")
                return
            payload["ref"] = ref
            payload["model"] = d.get("model") or ""
        else:
            ref = d.get("path") or ""
            if not ref or not Path(ref).exists():
                QMessageBox.information(
                    self, "音色文件不见了", "请重新选择参考音频")
                return
            payload["ref"] = ref

        self._budget_ms = float(self.cb_block.currentData()) * 1000
        self._send_dict(payload)
        self.lab_state.setText("正在启动…")

    def _calibrate_gate(self) -> None:
        """按当前环境噪音自动设门限：噪音 + 6dB"""
        if not self._running:
            QMessageBox.information(
                self, "先开始变声",
                "点「开始变声」之后，安静别说话，再点这个按钮测环境噪音。")
            return
        db = float(getattr(self, "_last_in_db", -120.0))
        if db <= -110:
            QMessageBox.information(self, "还没读到声音", "再等一秒，重新点一次。")
            return
        val = max(-70.0, min(-20.0, round(db + 6.0)))
        self.sp_gate.setValue(val)
        QMessageBox.information(
            self, "已设定",
            f"当前环境噪音 {db:.0f} dB，门限设为 {val:.0f} dB。\n"
            "如果说话时开头被吃掉，把门限往下调 2~3 dB；\n"
            "如果停下来还有杂音，往上调 2~3 dB。")

    def _on_gate_changed(self, v: float) -> None:
        if self._running:
            self._send_dict({"cmd": "gate", "value": float(v)})

    # ------------------------------------------------------------ 对外接口（SSSVIP 用）
    def start_with_ref(self, path: str) -> None:
        """用指定参考音频启动变声（不用改下拉）"""
        self._ext_ref = str(path)
        self._start()

    def switch_ref(self, path: str) -> None:
        """运行中换音色"""
        if self._running:
            self._send_dict({"cmd": "ref", "path": str(path)})
            self.lab_state.setText("正在切换音色…")

    def stop_engine(self) -> None:
        self._stop()

    def is_running(self) -> bool:
        return bool(self._running)

    def _stop(self) -> None:
        self._send(cmd="stop")

    # ------------------------------------------------------------ 退出
    def shutdown(self) -> None:
        try:
            self._closing = True
            if self.proc is not None:
                self._send(cmd="quit")
                if not self.proc.waitForFinished(3000):
                    self.proc.kill()
                    self.proc.waitForFinished(1000)
                self.proc = None
        except Exception:
            pass
