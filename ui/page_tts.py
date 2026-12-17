# -*- coding: utf-8 -*-
"""配音与播放页"""
from __future__ import annotations

import shutil
import time
from datetime import datetime, timedelta
from pathlib import Path

from PyQt5.QtCore import QTime, QTimer, QUrl, Qt, pyqtSignal
from PyQt5.QtMultimedia import QMediaContent, QMediaPlayer
from PyQt5.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox,
                             QFileDialog,
                             QHBoxLayout, QLabel, QMessageBox, QPlainTextEdit,
                             QProgressBar, QScrollArea, QSizePolicy, QSlider,
                             QSpinBox, QTimeEdit, QVBoxLayout, QWidget)

from core import player as P
from core import vc
from core.clone import list_voices
from core.config import CFG, audio_dir
from core.tts import (PAUSE, clean_for_tts, new_audio_path, rechunk,
                      split_natural, split_text, split_text_ex, synthesize)
from core.voices import CATEGORIES, VOICES, category_of, get_voice
from core.worker import Task
from ui import widgets as W

# 语气预设：(名称, 语速偏移%, 音调偏移Hz)
# 是在音色自带基准上叠加的微调，选完还能手动拉滑块
TONE_PRESETS = [
    ("自然", 0, 0),
    ("激情带货", 8, 6),
    ("温柔情感", -6, -3),
    ("严肃播报", -2, -5),
    ("轻松闲聊", 4, 2),
]

SAMPLE = """今天这场直播，我只讲一件事：把这件东西的价格，打到你不能拒绝。
先别急着划走，听我说完三句话，你再决定要不要。
第一，它是我用了整整三个月才敢推的款，中间退回过两次。
第二，今天这个价，是我跟厂家磨了半个月才拿到的，播完就恢复原价。
第三，前五十单我额外送一套配件，送完就没有了。
想要的扣个一，我看到人够了就上链接。"""


class TextDropEdit(QPlainTextEdit):
    """支持拖入 txt 文件与直接粘贴"""

    file_dropped = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setAcceptDrops(True)
        self.setPlaceholderText(
            "把今天要播的文字粘贴到这里，或者直接把 txt 文件拖进来…\n\n"
            "长文会自动按句子切成小段，边播边合成下一段，不用等。"
        )

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()
        else:
            super().dragEnterEvent(e)

    def dropEvent(self, e):
        for url in e.mimeData().urls():
            p = url.toLocalFile()
            if p and p.lower().endswith((".txt", ".md")):
                self.file_dropped.emit(p)
                return
        super().dropEvent(e)


class PageTTS(QWidget):
    synth_progress = pyqtSignal(int, int, str, int)
    will_play = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.engine = P.PlaybackEngine(self)
        self._task: Task | None = None
        self._preview_task: Task | None = None
        self._preview_player = QMediaPlayer(self, QMediaPlayer.StreamPlayback)
        self._preview_player.setVolume(92)
        self._voice_keys: list[str] = []
        self._last_files: list[Path] = []
        self._cancelled = False
        self._gen = 0
        self._fp = ""          # 上次合成的指纹（内容没变就直接重播）
        self._done_ms = 0
        self._cur_idx = 0
        self._cur_dur = 0
        self._seg_total = 0
        self._est_ms: list[float] = []
        self._total_est = 0.0
        self._round_total = 0
        self._text_timer = QTimer(self)
        self._text_timer.setSingleShot(True)
        self._text_timer.setInterval(900)
        self._text_timer.timeout.connect(self._persist_text)

        self._build()
        self._wire()
        self._load_state()

    # ------------------------------------------------------------ 界面
    def _build(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(14)

        # ============ 左：文本 ============
        left = QVBoxLayout()
        left.setSpacing(8)

        head = QHBoxLayout()
        head.addWidget(W.label("配音文本", "h1"))
        self.cnt_label = W.muted("0 字")
        head.addWidget(self.cnt_label)
        head.addStretch(1)
        self.btn_import = W.button("导入 TXT", "ghost", "从电脑里选一个文本文件")
        self.btn_sample = W.button("填入示例", "ghost")
        self.btn_clear = W.button("清空", "ghost")
        head.addWidget(self.btn_import)
        head.addWidget(self.btn_sample)
        head.addWidget(self.btn_clear)
        left.addLayout(head)

        self.editor = TextDropEdit()
        self.editor.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        left.addWidget(self.editor, 1)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        self.seg_label = W.muted("")
        bottom.addWidget(self.seg_label)
        left.addLayout(bottom)
        root.addLayout(left, 5)

        # ============ 右：控制 ============
        side = QWidget()
        side.setFixedWidth(400)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarAsNeeded)
        inner = QWidget()
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(0, 0, 6, 0)
        iv.setSpacing(10)

        # ---- 音色 ----
        g1 = W.group(f"① 选择声音（内置 {len(VOICES)} 种）")
        l1 = QVBoxLayout(g1)
        l1.setSpacing(8)
        fr = QHBoxLayout()
        fr.setSpacing(8)
        self.cat_combo = QComboBox()
        self.cat_combo.addItem("全部音色", "")
        for _c in CATEGORIES:
            self.cat_combo.addItem(_c, _c)
        self.cat_combo.addItem("我的克隆音色", "clone")
        self.cat_combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        fr.addWidget(self.cat_combo, 1)
        self.cat_count = W.hint("")
        fr.addWidget(self.cat_count)
        l1.addLayout(fr)

        self.voice_combo = QComboBox()
        self.voice_combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
        self.voice_combo.setMinimumContentsLength(10)
        self.voice_combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
        l1.addWidget(self.voice_combo)
        self.voice_desc = W.hint("")
        l1.addWidget(self.voice_desc)

        row = QHBoxLayout()
        row.addWidget(W.muted("语速"))
        self.rate_slider = QSlider(Qt.Horizontal)
        self.rate_slider.setRange(-40, 40)
        self.rate_slider.setToolTip("在音色自带语速基础上微调")
        row.addWidget(self.rate_slider, 1)
        self.rate_val = W.muted("0%")
        self.rate_val.setFixedWidth(42)
        row.addWidget(self.rate_val)
        l1.addLayout(row)

        row2 = QHBoxLayout()
        row2.addWidget(W.muted("音调"))
        self.pitch_slider = QSlider(Qt.Horizontal)
        self.pitch_slider.setRange(-30, 30)
        row2.addWidget(self.pitch_slider, 1)
        self.pitch_val = W.muted("0Hz")
        self.pitch_val.setFixedWidth(42)
        row2.addWidget(self.pitch_val)
        l1.addLayout(row2)

        row3 = QHBoxLayout()
        row3.addWidget(W.muted("音量"))
        self.vol_slider = QSlider(Qt.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setToolTip("播放时的音量大小")
        row3.addWidget(self.vol_slider, 1)
        self.vol_val = W.muted("92%")
        self.vol_val.setFixedWidth(42)
        row3.addWidget(self.vol_val)
        l1.addLayout(row3)

        row4 = QHBoxLayout()
        row4.addWidget(W.muted("停顿"))
        self.pause_slider = QSlider(Qt.Horizontal)
        self.pause_slider.setRange(40, 200)
        self.pause_slider.setValue(100)
        self.pause_slider.setToolTip("1.0 是自然停顿；调大更像人说话，调小更紧凑")
        row4.addWidget(self.pause_slider, 1)
        self.pause_val = W.muted("1.0×")
        self.pause_val.setFixedWidth(42)
        row4.addWidget(self.pause_val)
        l1.addLayout(row4)

        # 语气：一键套一组语速+音调，模拟不同的说话情绪
        row5 = QHBoxLayout()
        row5.addWidget(W.muted("语气"))
        self.tone_combo = QComboBox()
        for name, r, p in TONE_PRESETS:
            self.tone_combo.addItem(name, (r, p))
        self.tone_combo.setToolTip(
            "快速套一组语速+音调，让声音有情绪。选完还能手动拉上面的滑块微调")
        row5.addWidget(self.tone_combo, 1)
        l1.addLayout(row5)

        # 朗读方式：决定怎么切文本，直接影响自然度
        row6 = QHBoxLayout()
        row6.addWidget(W.muted("朗读"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("自然连贯（推荐）", "natural")
        self.mode_combo.addItem("精细停顿（逐句）", "precise")
        self.mode_combo.setToolTip(
            "自然连贯：整段交给引擎合成，句间语调有起伏，最像真人说话；\n"
            "精细停顿：每句单独合成，停顿严格可控，但语气偏平、有念稿感")
        row6.addWidget(self.mode_combo, 1)
        l1.addLayout(row6)

        pv = QHBoxLayout()
        pv.setSpacing(6)
        self.btn_preview = W.button("试听这个声音", "ghost")
        self.btn_reset_voice = W.button("恢复默认", "ghost",
                                        "语速/音调/音量/停顿 回到默认值")
        pv.addWidget(self.btn_preview, 1)
        pv.addWidget(self.btn_reset_voice)
        l1.addLayout(pv)
        iv.addWidget(g1)


        # ---- 控制按钮 ----
        iv.addStretch(1)
        scroll.setWidget(inner)
        sv.addWidget(scroll, 1)

        # ---------- 固定底栏：控制 + 进度，永远可见 ----------
        sv.addWidget(W.hline())

        self.btn_play = W.button("▶  生成并播放", "primary")
        self.btn_play.setMinimumHeight(42)
        self.btn_pause = W.button("暂停")
        self.btn_pause.setFixedWidth(76)
        self.btn_pause.setMinimumHeight(42)
        self.btn_stop = W.button("停止", "danger")
        self.btn_stop.setFixedWidth(76)
        self.btn_stop.setMinimumHeight(42)
        rb = QHBoxLayout()
        rb.setSpacing(6)
        rb.addWidget(self.btn_play, 1)
        rb.addWidget(self.btn_pause)
        rb.addWidget(self.btn_stop)
        sv.addLayout(rb)

        rb2 = QHBoxLayout()
        rb2.setSpacing(6)
        self.btn_export = W.button("保存音频", "ghost",
                                   "把所有分段合并成一个 mp3 保存到指定位置")
        self.btn_open_dir = W.button("打开目录", "ghost", "打开音频存放目录")
        rb2.addWidget(self.btn_export, 1)
        rb2.addWidget(self.btn_open_dir, 1)
        sv.addLayout(rb2)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        sv.addWidget(self.progress)

        self.status_label = QLabel("待机中")
        self.status_label.setObjectName("status")
        self.status_label.setWordWrap(True)
        sv.addWidget(self.status_label)

        prow = QHBoxLayout()
        prow.setSpacing(6)
        self.play_time = W.muted("本遍 00:00")
        prow.addWidget(self.play_time, 1)
        self.play_seg = W.hint("")
        self.play_seg.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        prow.addWidget(self.play_seg)
        sv.addLayout(prow)

        self.play_bar = QProgressBar()
        self.play_bar.setTextVisible(False)
        self.play_bar.setRange(0, 1000)
        self.play_bar.setValue(0)
        sv.addWidget(self.play_bar)

        self.cd_label = QLabel("")
        self.cd_label.setAlignment(Qt.AlignCenter)
        self.cd_label.setObjectName("countdown")
        sv.addWidget(self.cd_label)

        root.addWidget(side, 0)

    # ------------------------------------------------------------ 状态
    def _load_state(self) -> None:
        self.refresh_voices(select=CFG.get("tts.voice_key", "xiaoxiao_warm"))
        self.rate_slider.setValue(int(CFG.get("tts.rate", 0) or 0))
        self.pitch_slider.setValue(int(CFG.get("tts.pitch", 0) or 0))
        self.vol_slider.setValue(int(CFG.get("general.volume", 92) or 92))
        self.pause_slider.setValue(int(float(CFG.get("play.pause_factor", 1.0) or 1.0) * 100))
        self.pause_val.setText(f"{self.pause_slider.value() / 100:.1f}×")

        # 朗读方式：默认自然连贯（逐句合成是「没感情」的元凶）
        mi = self.mode_combo.findData(CFG.get("tts.mode", "natural"))
        self.mode_combo.setCurrentIndex(max(0, mi))

        if CFG.get("general.remember_text") and CFG.get("general.last_text"):
            self.editor.setPlainText(CFG.get("general.last_text"))

        self._update_voice_desc()

    def refresh_voices(self, select: str | None = None) -> None:
        cur = select or self._current_voice_key()
        cat = self.cat_combo.currentData() if hasattr(self, "cat_combo") else ""

        if cat == "clone":
            items: list[dict] = []
        elif cat:
            items = [v for v in VOICES if category_of(v) == cat]
        else:
            items = list(VOICES)

        # 明确指定了音色但不在当前分类里 → 自动切回「全部」
        if select and not select.startswith("clone:") and \
                select not in [v["key"] for v in items]:
            self.cat_combo.blockSignals(True)
            self.cat_combo.setCurrentIndex(0)
            self.cat_combo.blockSignals(False)
            items = list(VOICES)

        self.voice_combo.blockSignals(True)
        self.voice_combo.clear()
        self._voice_keys = []
        for v in items:
            self.voice_combo.addItem(f"{v['name']}（{v['gender']}·{v['locale']}）", v["key"])
            self._voice_keys.append(v["key"])

        clones = list_voices()
        if clones and cat in ("", "clone"):
            if self._voice_keys:
                self.voice_combo.insertSeparator(self.voice_combo.count())
            for c in clones:
                self.voice_combo.addItem(f"★ {c['name']}（我的克隆音色）", "clone:" + c["id"])
                self._voice_keys.append("clone:" + c["id"])

        if not self._voice_keys:
            self.voice_combo.addItem("（这个分类下还没有音色，去「声音克隆」做一个吧）", "")
        idx = 0
        for i in range(self.voice_combo.count()):
            if self.voice_combo.itemData(i) == cur:
                idx = i
                break
        self.voice_combo.setCurrentIndex(idx)
        self.voice_combo.blockSignals(False)
        if hasattr(self, "cat_count"):
            n = len(self._voice_keys)
            self.cat_count.setText(f"{n} 个")
        self._update_voice_desc()

    def select_voice(self, key: str) -> bool:
        """按 key 选中音色（克隆成功后自动调用）"""
        target = -1
        for i in range(self.voice_combo.count()):
            if self.voice_combo.itemData(i) == key:
                target = i
                break
        if target < 0:
            return False
        self.voice_combo.blockSignals(True)
        self.voice_combo.setCurrentIndex(target)
        self.voice_combo.blockSignals(False)
        self._update_voice_desc()
        CFG.set("tts.voice_key", key)
        return True

    def _current_voice_key(self) -> str:
        d = self.voice_combo.currentData()
        return d or "xiaoxiao_warm"

    def _update_voice_desc(self) -> None:
        key = self._current_voice_key()
        is_clone = key.startswith("clone:")
        self.pitch_slider.setEnabled(not is_clone)
        self.pitch_slider.setToolTip(
            "克隆音色不支持音调调节（服务商没有这个参数）" if is_clone else "微调音调高低")
        if key.startswith("clone:"):
            vid = key[6:]
            for c in list_voices():
                if c["id"] == vid:
                    self.voice_desc.setText(f"克隆音色 · {c.get('provider')} · {c.get('created', '')}")
                    return
            self.voice_desc.setText("克隆音色")
            return
        if vc.is_vc(key):
            self.voice_desc.setText(
                f"精细模型 · 自己训练的\n先用底音合成，再整段变声成这个音色")
            return
        v = get_voice(key)
        self.voice_desc.setText(f"{v['desc']}\n原始语速 {v['rate']} · 音调 {v['pitch']}")

    # ------------------------------------------------------------ 信号
    def _wire(self) -> None:
        self.editor.textChanged.connect(self._on_text_changed)
        self.editor.file_dropped.connect(self._import_file)
        self.btn_import.clicked.connect(self._pick_file)
        self.btn_clear.clicked.connect(lambda: self.editor.clear())
        self.btn_sample.clicked.connect(lambda: self.editor.setPlainText(SAMPLE))
        self.btn_open_dir.clicked.connect(self._open_dir)
        self.btn_export.clicked.connect(self._export)
        self.cat_combo.currentIndexChanged.connect(lambda _i: self.refresh_voices())
        self.voice_combo.currentIndexChanged.connect(self._on_voice_changed)
        self.rate_slider.valueChanged.connect(self._on_rate)
        self.pitch_slider.valueChanged.connect(self._on_pitch)
        self.vol_slider.valueChanged.connect(self._on_volume)
        self.pause_slider.valueChanged.connect(self._on_pause_factor)
        self.tone_combo.currentIndexChanged.connect(self._on_tone)
        self.mode_combo.currentIndexChanged.connect(
            lambda _i: CFG.set("tts.mode", self.mode_combo.currentData() or "natural"))
        self.btn_preview.clicked.connect(self._preview)
        self.btn_reset_voice.clicked.connect(self._reset_voice_params)
        self.btn_play.clicked.connect(self._on_play)
        self.btn_pause.clicked.connect(self._on_pause)
        self.btn_stop.clicked.connect(self._on_stop)
        self.synth_progress.connect(self._on_synth_progress)

        e = self.engine
        e.state_changed.connect(self._on_state)
        e.segment_changed.connect(self._on_segment)
        e.position_changed.connect(self._on_play_position)
        e.round_done.connect(self._on_play_round)
        e.countdown.connect(self._on_countdown)
        e.round_done.connect(self._on_round)
        e.error.connect(self._on_error)
        e.log.connect(self._on_log)

    # ------------------------------------------------------------ 文本
    def _on_text_changed(self) -> None:
        text = self.editor.toPlainText()
        n = len(text)
        if n <= 4000:
            segs = len(split_text(clean_for_tts(text)))
            self.cnt_label.setText(f"{n} 字 · {segs} 段")
        else:
            self.cnt_label.setText(f"{n} 字 · 长文")
        if CFG.get("general.remember_text"):
            self._text_timer.start()
        if self._fp and self._fingerprint() != self._fp:
            self.btn_play.setText("▶  生成并播放")

    def _persist_text(self) -> None:
        if CFG.get("general.remember_text"):
            CFG.set("general.last_text", self.editor.toPlainText()[:20000])

    def _pick_file(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "选择文本文件", "",
                                           "文本文件 (*.txt *.md);;所有文件 (*.*)")
        if p:
            self._import_file(p)

    def _import_file(self, path: str) -> None:
        data = None
        for enc in ("utf-8-sig", "utf-8", "gbk", "gb18030", "utf-16"):
            try:
                data = Path(path).read_text(encoding=enc)
                break
            except Exception:
                continue
        if data is None:
            QMessageBox.warning(self, "读取失败", "无法识别文件编码，请另存为 UTF-8 后重试")
            return
        self.editor.setPlainText(data)

    def _open_dir(self) -> None:
        import os
        os.startfile(str(audio_dir()))

    def _export(self) -> None:
        if not self._last_files:
            QMessageBox.information(self, "还没有音频", "请先点「生成并播放」生成音频")
            return
        from core.config import audio_dir, safe_title, unique_path
        from core.merge import merge_mp3
        # 用 AI 提示词当文件名，比一串时间戳好认
        title = safe_title(getattr(self, "_title", ""), fallback="完整音频")
        out = unique_path(audio_dir(), title)
        factor = self.pause_slider.value() / 100.0
        kinds = getattr(self, "_seg_kinds", []) or []
        gaps = [max(0.05, PAUSE.get(k, 0.6) * factor) for k in kinds]
        self.btn_export.setEnabled(False)
        self.btn_export.setText("合并中…")
        QApplication.processEvents()
        try:
            merge_mp3(self._last_files, gaps, out,
                      voice_key=self._current_voice_key())
        except Exception as e:
            self.btn_export.setEnabled(True)
            self.btn_export.setText("保存音频")
            QMessageBox.warning(self, "保存失败", str(e))
            return
        self.btn_export.setEnabled(True)
        self.btn_export.setText("保存音频")
        QMessageBox.information(
            self, "已保存",
            f"已保存到音频库：\n{out.name}\n\n"
            "去「播放器」页可以直接播放，或点「打开目录」查看。")

    # ------------------------------------------------------------ 参数
    def _on_voice_changed(self, _i: int) -> None:
        CFG.set("tts.voice_key", self._current_voice_key())
        self._update_voice_desc()

    def _on_rate(self, v: int) -> None:
        self.rate_val.setText(f"{v:+d}%")
        CFG.set("tts.rate", int(v))

    def _on_pitch(self, v: int) -> None:
        self.pitch_val.setText(f"{v:+d}Hz")
        CFG.set("tts.pitch", int(v))

    def _on_tone(self, idx: int) -> None:
        """语气预设：一键套一组语速+音调"""
        data = self.tone_combo.itemData(idx)
        if not data:
            return
        r, p = data
        self.rate_slider.setValue(int(r))
        self.pitch_slider.setValue(int(p))

    def _on_volume(self, v: int) -> None:
        self.vol_val.setText(f"{v}%")
        self.engine.set_volume(v)
        CFG.set("general.volume", int(v))

    def _reset_voice_params(self) -> None:
        self.tone_combo.setCurrentIndex(0)
        self.rate_slider.setValue(0)
        self.pitch_slider.setValue(0)
        self.vol_slider.setValue(92)
        self.pause_slider.setValue(100)

    def _on_pause_factor(self, v: int) -> None:
        self.pause_val.setText(f"{v / 100:.1f}×")
        CFG.set("play.pause_factor", v / 100.0)

    def _rate_pitch(self) -> tuple[int, int]:
        key = self._current_voice_key()
        base_r = base_p = 0
        if not key.startswith(("clone:", "vc:")):
            v = get_voice(key)
            try:
                base_r = int(str(v["rate"]).replace("%", "").replace("+", ""))
            except Exception:
                base_r = 0
            try:
                base_p = int(str(v["pitch"]).lower().replace("hz", "").replace("+", ""))
            except Exception:
                base_p = 0
        return base_r + self.rate_slider.value(), base_p + self.pitch_slider.value()

    # ------------------------------------------------------------ 试听
    def _preview(self) -> None:
        if self._preview_task and self._preview_task.isRunning():
            return
        text = clean_for_tts(self.editor.toPlainText())[:130] or "这是音色试听，喜欢的话就选它。"
        key = self._current_voice_key()
        rate, pitch = self._rate_pitch()
        self.btn_preview.setEnabled(False)
        self.btn_preview.setText("试听生成中…")

        t = Task(synthesize, text, key, rate, pitch)
        self._preview_task = t
        t.ok.connect(self._on_preview_ok)
        t.fail.connect(self._on_preview_fail)
        t.start()

    def _on_preview_ok(self, path) -> None:
        self.btn_preview.setEnabled(True)
        self.btn_preview.setText("试听这个声音")
        self._preview_player.stop()
        self._preview_player.setMedia(QMediaContent(QUrl.fromLocalFile(str(Path(path).resolve()))))
        self._preview_player.setVolume(self.vol_slider.value())
        self._preview_player.play()

    def _on_preview_fail(self, msg: str) -> None:
        self.btn_preview.setEnabled(True)
        self.btn_preview.setText("试听这个声音")
        QMessageBox.warning(self, "试听失败", msg.split("\n")[0])

    # ------------------------------------------------------------ 生成播放
    def _on_stop(self) -> None:
        """停止：合成中途也能停，停下后不再自动开播"""
        self._cancelled = True
        self.engine.stop()
        self.btn_play.setEnabled(True)
        self.btn_play.setText("▶  生成并播放")
        self.progress.setValue(0)
        self.status_label.setText("已停止")
        self.cd_label.setText("")

    def _on_play(self) -> None:
        self._cancelled = False
        self._gen = 0
        self._fp = ""          # 上次合成的指纹（内容没变就直接重播）
        self._done_ms = 0
        self._cur_idx = 0
        self._cur_dur = 0
        self._seg_total = 0
        self._est_ms: list[float] = []
        self._total_est = 0.0
        self._round_total = 0
        if self.engine.state != P.STATE_IDLE:
            self.engine.stop(silent=True)

        raw = self.editor.toPlainText().strip()
        if not raw:
            QMessageBox.information(self, "没有文字", "先把要播的文字粘贴进来吧")
            return
        self.will_play.emit()
        if (self._fp == self._fingerprint() and self._last_files
                and all(f.exists() for f in self._last_files)):
            if self.engine.state != P.STATE_IDLE:
                self.engine.stop(silent=True)
            self.status_label.setText("内容没变，直接重播")
            self._start_playback()
            return

        raw_clean = clean_for_tts(raw)
        mode = self.mode_combo.currentData() or "natural"
        is_clone = self._current_voice_key().startswith("clone:")
        if is_clone:
            # 克隆音色：合并成大块再合成，避免逐句音色跳变
            segs_ex = rechunk(split_text_ex(raw_clean), 220)
        elif mode == "natural":
            # 自然连贯：整段交给引擎，句间语调有承接，不会一句一个平调
            segs_ex = split_natural(raw_clean)
        else:
            # 精细停顿：逐句合成，停顿严格可控
            segs_ex = split_text_ex(raw_clean)
        segs = [s for s, _k in segs_ex]
        if not segs:
            QMessageBox.information(self, "没有文字", "文本里没有可朗读的内容")
            return

        self._seg_kinds = [k for _s, k in segs_ex]
        key = self._current_voice_key()
        rate, pitch = self._rate_pitch()

        self.btn_play.setEnabled(False)
        self.btn_play.setText("正在合成…")
        self.progress.setVisible(True)
        self.progress.setRange(0, len(segs))
        self.progress.setValue(0)
        self.status_label.setText(f"正在合成第 1 / {len(segs)} 段…")

        self._gen += 1
        gen = self._gen
        t = Task(self._synth_all, segs, key, rate, pitch,
                 on_progress=lambda i, n, s: self.synth_progress.emit(i, n, s, gen))
        self._task = t
        t.ok.connect(lambda files, g=gen: self._on_synth_ok(files, g))
        t.fail.connect(lambda m, g=gen: self._on_synth_fail(m, g))
        t.start()

    def _synth_all(self, segs, key, rate, pitch, on_progress=None):
        """并发合成所有分段，顺序不变；任一段失败即中断"""
        import threading
        from concurrent.futures import ThreadPoolExecutor

        total = len(segs)
        files: list = [None] * total
        done = [0]
        lock = threading.Lock()

        def work(i: int, s: str) -> None:
            files[i] = synthesize(s, key, rate, pitch)
            with lock:
                done[0] += 1
                if on_progress:
                    on_progress(done[0], total, s[:24])

        with ThreadPoolExecutor(max_workers=4) as ex:
            futures = [ex.submit(work, i, s) for i, s in enumerate(segs)]
            for f in futures:
                f.result()
        return files

    def _on_synth_progress(self, i: int, total: int, preview: str, gen: int = 0) -> None:
        if gen and gen != self._gen:
            return
        if self._cancelled:
            return
        self.progress.setRange(0, total)
        self.progress.setValue(i)
        self.status_label.setText(f"正在合成第 {i} / {total} 段：{preview}…")

    def _fingerprint(self) -> str:
        import hashlib
        raw = "|".join([
            self.editor.toPlainText().strip(),
            self._current_voice_key(),
            str(self.rate_slider.value()),
            str(self.pitch_slider.value()),
            str(self.pause_slider.value()),
        ])
        return hashlib.md5(raw.encode("utf-8")).hexdigest()

    def _on_synth_ok(self, files, gen: int = 0) -> None:
        if gen and gen != self._gen:
            return
        self.btn_play.setEnabled(True)
        self.btn_play.setText("▶  再播一遍")
        if self._cancelled:
            self.progress.setValue(0)
            self.status_label.setText("已停止")
            return
        self._last_files = [Path(f) for f in files]
        self.progress.setValue(self.progress.maximum())
        self.progress.setVisible(False)
        self._done_ms = 0
        self._cur_idx = 0
        self._cur_dur = 0
        self._round_total = 0
        self._est_ms = [max(300.0, f.stat().st_size / 6.0) for f in self._last_files]
        self._total_est = sum(self._est_ms)
        self.play_bar.setValue(0)
        self.play_time.setText("本遍 00:00 / 约 " + self._fmt_ms(self._total_est))
        self._fp = self._fingerprint()
        self._start_playback()

    def _start_playback(self) -> None:
        factor = self.pause_slider.value() / 100.0
        kinds = getattr(self, "_seg_kinds", []) or []
        gaps = [max(0.05, PAUSE.get(k, 0.6) * factor) for k in kinds]
        if gaps and len(gaps) < len(self._last_files):
            gaps += [gaps[-1]] * (len(self._last_files) - len(gaps))
        self.engine.start(
            self._last_files, mode=P.MODE_ONCE,
            gap_sec=gaps[-1] if gaps else 0.6,
            gaps=gaps,
        )

    def _on_synth_fail(self, msg: str, gen: int = 0) -> None:
        if gen and gen != self._gen:
            return
        self.btn_play.setEnabled(True)
        self.btn_play.setText("▶  生成并播放")
        self.progress.setValue(0)
        self.status_label.setText("合成失败")
        QMessageBox.critical(self, "合成失败", msg.split("\n")[0])

    # ------------------------------------------------------------ 播放器回调
    def _on_pause(self) -> None:
        if self.engine.state == P.STATE_PAUSED:
            self.engine.resume()
            self.btn_pause.setText("暂停")
        elif self.engine.state == P.STATE_PLAYING:
            self.engine.pause()
            self.btn_pause.setText("继续")

    def _on_state(self, s: str) -> None:
        txt = {
            P.STATE_IDLE: "待机中",
            P.STATE_SCHEDULED: "已定时，等待到点开播…",
            P.STATE_PLAYING: "正在播放",
            P.STATE_PAUSED: "已暂停",
            P.STATE_WAITING: "等待下一次播放…",
        }.get(s, s)
        if not txt.startswith("正在合成"):
            self.status_label.setText(txt)
        if s == P.STATE_PAUSED:
            self.btn_pause.setText("继续")
        elif s in (P.STATE_PLAYING, P.STATE_WAITING, P.STATE_SCHEDULED):
            self.btn_pause.setText("暂停")
        if s == P.STATE_IDLE:
            self.cd_label.setText("")

    def _on_segment(self, i: int, total: int) -> None:
        if i == 1:
            self._done_ms = 0
        elif i > self._cur_idx:
            self._done_ms += self._cur_dur
        self._cur_idx = i
        self._cur_dur = 0
        self._seg_total = total
        self.seg_label.setText(f"第 {i} / {total} 段")
        self.play_seg.setText(f"第 {i} / {total} 段")

    @staticmethod
    def _fmt_ms(ms: int) -> str:
        s = max(0, int(ms) // 1000)
        m, s = divmod(s, 60)
        h, m = divmod(m, 60)
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"

    def _on_play_position(self, pos: int, dur: int) -> None:
        if dur > 0:
            self._cur_dur = dur
            if 0 < self._cur_idx <= len(self._est_ms):
                self._est_ms[self._cur_idx - 1] = dur
                self._total_est = sum(self._est_ms)
        total_seg = max(1, self._seg_total)
        frac = (max(0, self._cur_idx - 1) + (pos / dur if dur else 0)) / total_seg
        self.play_bar.setValue(int(max(0.0, min(1.0, frac)) * 1000))
        cur = self._done_ms + pos
        txt = f"本遍 {self._fmt_ms(cur)}"
        if self._round_total > 0:
            txt += f" / 共 {self._fmt_ms(self._round_total)}"
        elif self._total_est > 0:
            txt += f" / 约 {self._fmt_ms(self._total_est)}"
        self.play_time.setText(txt)

    def _on_play_round(self, n: int) -> None:
        self._round_total = self._done_ms + self._cur_dur
        if self._round_total > 0:
            self.play_time.setText(
                f"本遍 {self._fmt_ms(self._round_total)} / 共 {self._fmt_ms(self._round_total)}")

    def _on_countdown(self, sec: int) -> None:
        if sec < 0:
            self.cd_label.setText("")
            return
        m, s = divmod(int(sec), 60)
        h, m = divmod(m, 60)
        txt = f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
        prefix = "距开播 " if self.engine.state == P.STATE_SCHEDULED else "距下次播放 "
        self.cd_label.setText(prefix + txt)

    def _on_round(self, n: int) -> None:
        self.status_label.setText(f"已完成第 {n} 遍播放")

    def _on_log(self, msg: str) -> None:
        if msg:
            self.status_label.setText(msg)

    def _on_error(self, msg: str) -> None:
        self.status_label.setText("⚠ " + msg.split("\n")[0])

    # ------------------------------------------------------------ 外部调用
    def set_text(self, text: str, title: str = "") -> None:
        """title 用 AI 的提示词，保存音频时直接当文件名"""
        self._title = title or ""
        self.editor.setPlainText(text)
        self.editor.setFocus()
