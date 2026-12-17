# -*- coding: utf-8 -*-
"""多人对话页：每个角色独立音色 / 语速 / 音量，逐句间隔播放"""
from __future__ import annotations

import shutil
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta
from pathlib import Path

from PyQt5.QtCore import Qt, QTime, pyqtSignal
from PyQt5.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog,
                             QHBoxLayout, QLabel, QMessageBox, QProgressBar,
                             QScrollArea, QSizePolicy, QSlider, QSpinBox,
                             QTimeEdit, QVBoxLayout, QWidget)

from core import player as P
from core.config import CFG
from core.dialogue import (MAX_SPEAKERS, parse_script, speaker_counts,
                           stats, to_plain, total_chars)
from core.tts import synthesize
from core.voices import base_rate
from core.worker import Task
from ui import widgets as W
from ui.page_tts import TextDropEdit
from ui.voice_util import populate as fill_voices

DIALOGUE_SAMPLE = """【A】你听说过量子计算机能破解比特币吗？
【B】听过，但这事被媒体夸大了，短期内根本不可能。
【A】为什么这么说？不是说量子计算机算得很快吗？
【B】快是快，但破解比特币用的椭圆曲线签名，需要上百万个物理量子比特。
【A】那现在最强的量子计算机有多少个？
【B】目前公开的机器也就一千个出头，中间差了三个数量级。
【A】也就是说，还得等很久？
【B】业内普遍估计，实用化至少还要十年以上，而且比特币社区已经在测试后量子签名了。
【A】所以结论是什么？
【B】短期不用恐慌，但长期必须升级，真正的风险是不行动。"""


class PageDialogue(QWidget):
    synth_progress = pyqtSignal(int, int, str, int)
    will_play = pyqtSignal()
    ask_ai = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.engine = P.PlaybackEngine(self)
        self.turns: list[dict] = []
        self.speakers: list[str] = []
        self._extra: list[str] = []      # 手动添加的角色（脚本里没有也能配）
        self._rows: dict[str, QComboBox] = {}
        self._task: Task | None = None
        self._files: list[Path] = []
        self._play_segs: list[dict] = []   # 本次实际合成的段（可能合并了同角色连句）
        self._volumes: list[int] = []
        self._done_ms = 0        # 本遍已播完的时长
        self._cur_idx = 0        # 当前第几句
        self._cur_dur = 0        # 当前句总时长
        self._seg_total = 0      # 本遍共几句
        self._round_total = 0    # 上一遍总时长（知道后显示 已播/总长）
        self._est_ms: list[float] = []   # 每句时长估算（毫秒）
        self._total_est = 0.0            # 整遍时长估算
        self._cancelled = False          # 用户点了停止
        self._gen = 0                    # 合成任务代号，旧任务的结果一律丢弃
        self._fp = ""                    # 上次合成的指纹
        self._preview_only = False       # 本次是"试听前 5 句"
        self._build()
        self._wire()
        self._parse(quiet=True)

    # ------------------------------------------------------------ 界面
    def _build(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(14)

        # ---------------- 左：脚本 ----------------
        left = QVBoxLayout()
        left.setSpacing(8)

        head = QHBoxLayout()
        head.addWidget(W.label("对话脚本", "h1"))
        self.stat_label = QLabel("")
        self.stat_label.setObjectName("chip")
        self.speaker_label = QLabel("")
        self.speaker_label.setObjectName("chip")
        head.addWidget(self.stat_label)
        head.addWidget(self.speaker_label)
        head.addStretch(1)
        self.btn_import = W.button("导入 TXT", "ghost")
        self.btn_sample = W.button("填入示例", "ghost")
        self.btn_clear = W.button("清空", "ghost")
        head.addWidget(self.btn_import)
        head.addWidget(self.btn_sample)
        head.addWidget(self.btn_clear)
        left.addLayout(head)

        self.editor = TextDropEdit()
        self.editor.setPlaceholderText(
            "按这个格式写，一行一句：\n"
            "【A】你听说过量子计算机能破解比特币吗？\n"
            "【B】听过，但被媒体夸大了。\n\n"
            "也可以直接点右上角「让 AI 写一段」，会自动按格式生成。")
        left.addWidget(self.editor, 1)

        tip = W.hint(
            "格式说明：行首用【A】【B】标角色（也认 A：/甲： 这种写法），支持 A~H 共 8 个角色。"
            "同一个人连续说多句时，程序会自动缩短停顿；换人时才用你设的间隔。")
        left.addWidget(tip)

        bottom = QHBoxLayout()
        self.btn_parse = W.button("重新解析", "ghost")
        self.btn_ai = W.button("让 AI 写一段对话", "ghost")
        bottom.addWidget(self.btn_parse)
        bottom.addWidget(self.btn_ai)
        bottom.addStretch(1)
        left.addLayout(bottom)
        root.addLayout(left, 5)

        # ---------------- 右：控制 ----------------
        side = QWidget()
        side.setFixedWidth(400)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(10)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        inner = QWidget()
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(0, 0, 6, 0)
        iv.setSpacing(10)

        # 角色声音
        g1 = W.group("① 角色与声音（最多 8 个）")
        l1 = QVBoxLayout(g1)
        l1.setSpacing(8)
        self.role_box = QVBoxLayout()
        self.role_box.setSpacing(6)
        l1.addLayout(self.role_box)
        self.role_hint = W.hint("解析出角色后，这里会出现声音选择；也可以手动加角色")
        l1.addWidget(self.role_hint)

        ar = QHBoxLayout()
        self.btn_add_role = W.button("＋ 添加角色", "ghost", "给对话里再加一个人")
        self.btn_add_role.clicked.connect(self._add_role)
        ar.addWidget(self.btn_add_role)
        self.btn_preview5 = W.button("▶ 试听前 5 句", "ghost",
                                     "只合成并播放前 5 句，方便边听边调语速和音量")
        self.btn_preview5.clicked.connect(self._preview_5)
        ar.addWidget(self.btn_preview5)
        ar.addStretch(1)
        self.btn_reset_roles = W.button("恢复默认", "ghost",
                                        "所有角色的语速归 0%、音量归 100%")
        ar.addWidget(self.btn_reset_roles)
        l1.addLayout(ar)
        iv.addWidget(g1)

        # 间隔
        g2 = W.group("② 对话节奏")
        l2 = QVBoxLayout(g2)
        l2.setSpacing(8)

        rm = QHBoxLayout()
        rm.addWidget(W.muted("朗读"))
        self.mode_combo = QComboBox()
        self.mode_combo.addItem("自然连贯（推荐）", "natural")
        self.mode_combo.addItem("精细停顿（逐句）", "precise")
        self.mode_combo.setToolTip(
            "自然连贯：同一个人连着说的几句会合成一段，语调有承接，最像真人对话；\n"
            "精细停顿：一句一个音频，停顿严格可控，但语气偏平（克隆音色也容易句间跳变）")
        rm.addWidget(self.mode_combo, 1)
        l2.addLayout(rm)

        r = QHBoxLayout()
        r.addWidget(W.muted("句间停顿"))
        self.gap_spin = QDoubleSpinBox()
        self.gap_spin.setRange(0.0, 15.0)
        self.gap_spin.setSingleStep(0.1)
        self.gap_spin.setDecimals(1)
        self.gap_spin.setSuffix(" 秒")
        self.gap_spin.setValue(1.5)
        self.gap_spin.setToolTip("上一句说完后，等多久下一句开口")
        r.addWidget(self.gap_spin, 1)
        l2.addLayout(r)
        l2.addWidget(W.hint("默认 1.5 秒，像真人对话的呼吸节奏；访谈类可以调到 0.6~1 秒。"
                            "总音量是整体大小，每个角色还能单独再调。"))

        r2 = QHBoxLayout()
        r2.addWidget(W.muted("总音量"))
        self.vol_slider = QSlider(Qt.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(int(CFG.get("general.volume", 92) or 92))
        r2.addWidget(self.vol_slider, 1)
        self.vol_val = W.muted(f"{self.vol_slider.value()}%")
        self.vol_val.setFixedWidth(42)
        r2.addWidget(self.vol_val)
        self.btn_reset_gap = W.button("恢复默认", "ghost",
                                      "句间停顿 1.5 秒、总音量 92%")
        r2.addWidget(self.btn_reset_gap)
        l2.addLayout(r2)
        iv.addWidget(g2)

        iv.addStretch(1)
        scroll.setWidget(inner)
        sv.addWidget(scroll, 1)

        # ---------- 固定底栏：控制 + 进度（不随滚动，始终可见）----------
        sv.addWidget(W.hline())

        self.btn_play = W.button("▶  生成并播放", "primary")
        self.btn_play.setMinimumHeight(42)
        rb = QHBoxLayout()
        rb.setSpacing(6)
        rb.addWidget(self.btn_play, 1)
        self.btn_pause = W.button("暂停")
        self.btn_pause.setFixedWidth(76)
        self.btn_pause.setMinimumHeight(42)
        self.btn_stop = W.button("停止", "danger")
        self.btn_stop.setFixedWidth(76)
        self.btn_stop.setMinimumHeight(42)
        rb.addWidget(self.btn_pause)
        rb.addWidget(self.btn_stop)
        sv.addLayout(rb)

        rb2 = QHBoxLayout()
        rb2.setSpacing(6)
        self.btn_export = W.button("保存音频", "ghost",
                                   "把整段对话合并成一个 mp3 保存")
        self.btn_open_dir = W.button("打开目录", "ghost", "打开音频存放目录")
        rb2.addWidget(self.btn_export, 1)
        rb2.addWidget(self.btn_open_dir, 1)
        sv.addLayout(rb2)

        self.progress = QProgressBar()
        self.progress.setTextVisible(False)
        self.progress.setRange(0, 1)
        sv.addWidget(self.progress)

        self.status_label = QLabel("待机中")
        self.status_label.setObjectName("status")
        self.status_label.setWordWrap(True)
        sv.addWidget(self.status_label)

        # 本遍播放进度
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

    # ------------------------------------------------------------ 信号
    def _wire(self) -> None:
        self.editor.textChanged.connect(lambda: self._parse(quiet=True))
        self.btn_parse.clicked.connect(lambda: self._parse(quiet=False))
        self.btn_import.clicked.connect(self._pick_file)
        self.btn_sample.clicked.connect(lambda: self.editor.setPlainText(DIALOGUE_SAMPLE))
        self.btn_clear.clicked.connect(self.editor.clear)
        self.btn_ai.clicked.connect(self.ask_ai.emit)
        self.btn_export.clicked.connect(self._export_audio)
        self.btn_open_dir.clicked.connect(self._open_audio_dir)
        self.vol_slider.valueChanged.connect(self._on_volume)
        self.gap_spin.valueChanged.connect(lambda v: CFG.set("dialogue.gap", float(v)))
        self.mode_combo.currentIndexChanged.connect(
            lambda _i: CFG.set("dialogue.mode", self.mode_combo.currentData() or "natural"))
        self.btn_reset_gap.clicked.connect(self._reset_rhythm)
        self.btn_reset_roles.clicked.connect(self._reset_roles)
        self.btn_play.clicked.connect(self._on_play)
        self.btn_pause.clicked.connect(self._on_pause)
        self.btn_stop.clicked.connect(self._on_stop)
        self.synth_progress.connect(self._on_progress)

        e = self.engine
        e.state_changed.connect(self._on_state)
        e.segment_changed.connect(self._on_segment)
        e.position_changed.connect(self._on_position)
        e.countdown.connect(self._on_countdown)
        e.round_done.connect(self._on_round)
        e.error.connect(lambda m: self.status_label.setText("⚠ " + m.split("\n")[0]))

        self.gap_spin.setValue(float(CFG.get("dialogue.gap", 1.5) or 1.5))
        mi = self.mode_combo.findData(CFG.get("dialogue.mode", "natural"))
        self.mode_combo.setCurrentIndex(max(0, mi))

    def _reset_roles(self) -> None:
        for sp, row in self._rows.items():
            row["rate"].setValue(0)
            row["vol"].setValue(100)
            self._save_role(sp)

    def _reset_rhythm(self) -> None:
        self.gap_spin.setValue(1.5)
        self.vol_slider.setValue(92)

    def _on_volume(self, v: int) -> None:
        self.vol_val.setText(f"{v}%")
        self.engine.set_volume(v)
        CFG.set("general.volume", int(v))

    # ------------------------------------------------------------ 解析
    def _pick_file(self) -> None:
        p, _ = QFileDialog.getOpenFileName(self, "选择脚本", "",
                                           "文本文件 (*.txt *.md);;所有文件 (*.*)")
        if not p:
            return
        for enc in ("utf-8-sig", "utf-8", "gbk", "gb18030"):
            try:
                self.editor.setPlainText(Path(p).read_text(encoding=enc))
                return
            except Exception:
                continue
        QMessageBox.warning(self, "读取失败", "无法识别文件编码")

    def _parse(self, quiet: bool = True) -> None:
        text = self.editor.toPlainText()
        turns, speakers = parse_script(text)
        merged = list(speakers)
        for name in self._extra:
            if name not in merged:
                merged.append(name)
        changed = merged != self.speakers
        self.turns = turns
        self.speakers = merged
        if turns:
            self.stat_label.setText(stats(turns))
            self.speaker_label.setText(
                "  ".join(f"{k} {v}" for k, v in speaker_counts(turns).items()))
            self.stat_label.setVisible(True)
            self.speaker_label.setVisible(True)
        else:
            self.stat_label.setText("还没有内容")
            self.speaker_label.setVisible(False)
        if changed:
            self._rebuild_roles()
        if not quiet and turns:
            QMessageBox.information(self, "解析完成", stats(turns))

    def _role_conf(self, sp: str, i: int) -> dict:
        roles = CFG.get("dialogue.roles", {}) or {}
        conf = roles.get(sp) or {}
        old = (CFG.get("dialogue.voices", {}) or {}).get(sp)
        defaults = ["xiaoxiao_warm", "yunxi_sunny", "yunyang_pro", "xiaoyi_lively",
                    "yunjian_hot", "ava_ml"]
        return {
            "voice": conf.get("voice") or old or defaults[i % len(defaults)],
            "rate": int(conf.get("rate", 0)),
            "vol": int(conf.get("vol", 100)),
        }

    def _rebuild_roles(self) -> None:
        # 清空旧卡片：先脱离父窗口再删，否则残留控件会用默认几何继续绘制
        while self.role_box.count():
            item = self.role_box.takeAt(0)
            w = item.widget()
            if w is not None:
                w.setParent(None)
                w.hide()
                w.deleteLater()
        self._rows.clear()

        if not self.speakers:
            self.role_hint.setVisible(True)
            return
        self.role_hint.setVisible(False)

        for i, sp in enumerate(self.speakers):
            conf = self._role_conf(sp, i)

            card = QWidget()
            card.setObjectName("roleCard")
            cv = QVBoxLayout(card)
            cv.setContentsMargins(10, 8, 10, 9)
            cv.setSpacing(5)

            # 第一行：角色名 + 音色
            r1 = QHBoxLayout()
            r1.setSpacing(8)
            tag = QLabel(f"角色 {sp}")
            tag.setObjectName("roleTag")
            tag.setFixedWidth(46)
            r1.addWidget(tag)
            combo = QComboBox()
            combo.setSizeAdjustPolicy(QComboBox.AdjustToMinimumContentsLengthWithIcon)
            combo.setMinimumContentsLength(8)
            combo.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            fill_voices(combo, conf["voice"])
            r1.addWidget(combo, 1)
            if sp in self._extra:
                b_del = W.button("×", "tiny", "移除这个角色")
                b_del.setFixedWidth(26)
                b_del.clicked.connect(lambda _c=False, s=sp: self._remove_role(s))
                r1.addWidget(b_del)
            cv.addLayout(r1)

            # 第二行：语速
            r2 = QHBoxLayout()
            r2.setSpacing(7)
            lb_r = W.hint("语速")
            lb_r.setFixedWidth(28)
            lb_r.setWordWrap(False)
            r2.addWidget(lb_r)
            rate = QSlider(Qt.Horizontal)
            rate.setRange(-40, 40)
            rate.setValue(conf["rate"])
            rate.setToolTip("在这个角色的音色基础上加快 / 放慢")
            r2.addWidget(rate, 1)
            rate_val = W.hint(f"{conf['rate']:+d}%")
            rate_val.setFixedWidth(40)
            rate_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            r2.addWidget(rate_val)
            cv.addLayout(r2)

            # 第三行：音量
            r3 = QHBoxLayout()
            r3.setSpacing(7)
            lb_v = W.hint("音量")
            lb_v.setFixedWidth(28)
            lb_v.setWordWrap(False)
            r3.addWidget(lb_v)
            vol = QSlider(Qt.Horizontal)
            vol.setRange(0, 100)
            vol.setValue(conf["vol"])
            vol.setToolTip("相对总音量；想让 A 比 B 小声，就把这里调低")
            r3.addWidget(vol, 1)
            vol_val = W.hint(f"{conf['vol']}%")
            vol_val.setFixedWidth(40)
            vol_val.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            r3.addWidget(vol_val)
            cv.addLayout(r3)

            self.role_box.addWidget(card)
            self._rows[sp] = {"voice": combo, "rate": rate, "vol": vol,
                              "rate_val": rate_val, "vol_val": vol_val}

            combo.currentIndexChanged.connect(lambda _i, s=sp: self._save_role(s))
            rate.valueChanged.connect(lambda v, s=sp: self._on_rate_changed(s, v))
            vol.valueChanged.connect(lambda v, s=sp: self._on_vol_changed(s, v))

    def _add_role(self) -> None:
        if len(self.speakers) >= MAX_SPEAKERS:
            QMessageBox.information(self, "角色已满", f"最多 {MAX_SPEAKERS} 个角色")
            return
        used = set(self.speakers) | set(self._extra)
        for name in "CDEFGHIJ":
            if name not in used:
                self._extra.append(name)
                self._parse(quiet=True)
                return

    def _remove_role(self, name: str) -> None:
        if name in self._extra:
            self._extra.remove(name)
            self._parse(quiet=True)

    def _on_rate_changed(self, sp: str, v: int) -> None:
        row = self._rows.get(sp)
        if row:
            row["rate_val"].setText(f"{v:+d}%")
        self._save_role(sp)

    def _on_vol_changed(self, sp: str, v: int) -> None:
        row = self._rows.get(sp)
        if row:
            row["vol_val"].setText(f"{v}%")
        self._save_role(sp)

    def _save_role(self, speaker: str) -> None:
        row = self._rows.get(speaker)
        if not row:
            return
        roles = dict(CFG.get("dialogue.roles", {}) or {})
        roles[speaker] = {
            "voice": row["voice"].currentData(),
            "rate": row["rate"].value(),
            "vol": row["vol"].value(),
        }
        CFG.set("dialogue.roles", roles)

    def refresh_voices(self) -> None:
        """克隆音色变化后刷新每个角色的下拉框"""
        for _sp, row in self._rows.items():
            combo = row["voice"]
            fill_voices(combo, combo.currentData())

    # ------------------------------------------------------------ 播放
    def _open_audio_dir(self) -> None:
        import os
        from core.config import audio_dir
        os.startfile(str(audio_dir()))

    def _export_audio(self) -> None:
        """把整段对话合并成一个 mp3，直接存进音频库"""
        if not self._files:
            QMessageBox.information(self, "还没有音频", "先点「生成并播放」生成音频")
            return
        from core.config import audio_dir, safe_title, unique_path
        from core.merge import merge_mp3
        # 用 AI 提示词当文件名，比一串时间戳好认
        title = safe_title(getattr(self, "_title", ""), fallback="完整对话")
        out = unique_path(audio_dir(), title)
        gaps = self._gaps_for(getattr(self, "_play_segs", []))
        self.btn_export.setEnabled(False)
        self.btn_export.setText("合并中…")
        QApplication.processEvents()
        try:
            merge_mp3(self._files, gaps, out)
            out.with_suffix(".txt").write_text(
                to_plain(self.turns), encoding="utf-8")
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

    def _on_stop(self) -> None:
        """停止：合成中途也能停，停下后不会再自动开播"""
        self._cancelled = True
        self.engine.stop()
        self.btn_play.setEnabled(True)
        self.btn_play.setText("▶  生成并播放")
        self.progress.setValue(0)
        self.status_label.setText("已停止")
        self.cd_label.setText("")

    def _segments_for(self, turns: list[dict]) -> list[dict]:
        """把逐句 turn 合并成「合成段」。

        自然模式下，同一个人连着说的几句并成一段交给引擎 —— 句间语调才能承接，
        换人才切，切点用你设的句间停顿。逐句合成是「念稿感」和「克隆音色句间跳变」
        的根源，这里一并解决。
        """
        mode = self.mode_combo.currentData() or "natural"
        if mode == "precise":
            return [{"speaker": t["speaker"], "text": t["text"]} for t in turns]
        segs: list[dict] = []
        for t in turns:
            # 单段别太长：克隆音色的接口有文本长度上限，超了会直接报错
            if (segs and segs[-1]["speaker"] == t["speaker"]
                    and len(segs[-1]["text"]) + len(t["text"]) + 1 <= 600):
                segs[-1]["text"] += "\n" + t["text"]
            else:
                segs.append({"speaker": t["speaker"], "text": t["text"]})
        return segs

    def _plan_for(self, segs: list[dict]) -> list[tuple]:
        plan = []
        for sg in segs:
            row = self._rows.get(sg["speaker"]) or {}
            combo = row.get("voice")
            key = (combo.currentData() if combo else None) or "xiaoxiao_warm"
            rate = row["rate"].value() if row.get("rate") else 0
            vol = row["vol"].value() if row.get("vol") else 100
            plan.append((sg["text"], key, rate, vol))
        return plan

    def _gaps_for(self, segs: list[dict]) -> list[float]:
        """段与段之间一定换了角色，统一用设定的间隔"""
        gap = float(self.gap_spin.value())
        return [gap] * len(segs)

    def _start_synth(self, plan: list, on_ok) -> None:
        """发起一次合成；用代号区分新旧任务，旧任务回来也不会影响界面"""
        self._gen += 1
        gen = self._gen
        task = Task(self._synth_all, plan,
                    on_progress=lambda i, n, s: self.synth_progress.emit(i, n, s, gen))
        self._task = task
        task.ok.connect(lambda files, g=gen: on_ok(files, g))
        task.fail.connect(lambda m, g=gen: self._on_synth_fail(m, g))
        task.start()

    def _preview_5(self) -> None:
        """试听前 5 段：只合成这几段，播完就停"""
        self._parse(quiet=True)
        if not self.turns:
            QMessageBox.information(self, "没有内容", "先把对话脚本粘进来")
            return
        self.will_play.emit()
        self.engine.stop(silent=True)
        self._cancelled = False
        self._preview_only = True
        self._preview_segs = self._segments_for(self.turns)[:5]
        self._play_segs = self._preview_segs

        plan = self._plan_for(self._preview_segs)
        self._volumes = [v for (_t, _k, _r, v) in plan]
        self.btn_preview5.setEnabled(False)
        self.btn_preview5.setText("试听准备中…")
        self.btn_play.setEnabled(False)
        self.progress.setVisible(True)
        self.progress.setRange(0, len(plan))
        self.progress.setValue(0)
        self.status_label.setText(f"正在合成试听片段（{len(plan)} 段）…")
        self._start_synth(plan, self._on_preview_ok)

    def _on_preview_ok(self, files, gen: int = 0) -> None:
        if gen and gen != self._gen:
            return
        self.btn_preview5.setEnabled(True)
        self.btn_preview5.setText("▶ 试听前 5 句")
        self.btn_play.setEnabled(True)
        if self._cancelled:
            self.progress.setValue(0)
            self.status_label.setText("已停止")
            return
        self._files = [Path(f) for f in files]
        self._est_ms = [max(300.0, f.stat().st_size / 6.0) for f in self._files]
        self._total_est = sum(self._est_ms)
        self.progress.setValue(self.progress.maximum())
        self.progress.setVisible(False)
        segs = getattr(self, "_preview_segs", [])
        self.engine.start(
            self._files,
            mode=P.MODE_ONCE,
            gap_sec=float(self.gap_spin.value()),
            gaps=self._gaps_for(segs),
            volumes=self._volumes or [100] * len(self._files),
        )

    def _on_play(self) -> None:
        if self.engine.state != P.STATE_IDLE:
            self.engine.stop(silent=True)
        self._parse(quiet=True)
        if not self.turns:
            QMessageBox.information(self, "没有内容", "先把对话脚本粘进来")
            return
        self._cancelled = False
        self._preview_only = False
        self.will_play.emit()

        if (getattr(self, "_fp", "") == self._fingerprint() and self._files
                and all(f.exists() for f in self._files)):
            if self.engine.state != P.STATE_IDLE:
                self.engine.stop(silent=True)
            self.status_label.setText("内容没变，直接重播")
            self._start_playback()
            return

        segs = self._segments_for(self.turns)
        self._play_segs = segs
        plan = self._plan_for(segs)
        self._volumes = [v for (_t, _k, _r, v) in plan]
        self._round_total = 0
        self._reset_progress()

        self.btn_play.setEnabled(False)
        self.btn_play.setText("正在合成…")
        self.progress.setVisible(True)
        self.progress.setRange(0, len(plan))
        self.progress.setValue(0)
        self.status_label.setText(f"正在合成第 1 / {len(plan)} 段…")

        self._start_synth(plan, self._on_synth_ok)

    def _synth_all(self, plan, on_progress=None):
        total = len(plan)
        files: list = [None] * total
        done = [0]
        lock = threading.Lock()

        def work(i: int, text: str, key: str, rate: int) -> None:
            if key.startswith("clone:"):
                files[i] = synthesize(text, key, speed=1.0 + rate / 100.0)
            else:
                files[i] = synthesize(text, key, rate=base_rate(key) + rate)
            with lock:
                done[0] += 1
                if on_progress:
                    on_progress(done[0], total, text[:20])

        with ThreadPoolExecutor(max_workers=4) as ex:
            futs = [ex.submit(work, i, t, k, r) for i, (t, k, r, _v) in enumerate(plan)]
            for f in futs:
                f.result()

        return files

    def _on_progress(self, i: int, total: int, preview: str, gen: int = 0) -> None:
        if gen and gen != self._gen:
            return
        if self._cancelled:
            return
        self.progress.setRange(0, total)
        self.progress.setValue(i)
        self.status_label.setText(f"正在合成第 {i} / {total} 句：{preview}…")

    def _on_synth_ok(self, files, gen: int = 0) -> None:
        if gen and gen != self._gen:
            return
        self.btn_play.setEnabled(True)
        self.btn_play.setText("▶  生成并播放")
        if self._cancelled:
            # 合成期间用户点了停止，直接丢弃，不要偷偷开播
            self.progress.setValue(0)
            self.status_label.setText("已停止")
            return
        self._files = [Path(f) for f in files]
        self.progress.setValue(self.progress.maximum())
        self.progress.setVisible(False)
        # 估算总时长：edge-tts 是 48kbps mp3，约 6000 字节/秒
        self._est_ms = [max(300.0, f.stat().st_size / 6.0) for f in self._files]
        self._total_est = sum(self._est_ms)
        self._fp = self._fingerprint()
        self.btn_play.setText("▶  再播一遍")
        self._start_playback()

    def _fingerprint(self) -> str:
        import hashlib
        parts = [str(self.gap_spin.value()), self.mode_combo.currentData() or ""]
        for tt in self.turns:
            parts.append(f"{tt['speaker']}:{tt['text']}")
        for sp, row in self._rows.items():
            parts.append(f"{sp}|{row['voice'].currentData()}|"
                         f"{row['rate'].value()}|{row['vol'].value()}")
        return hashlib.md5("|".join(parts).encode("utf-8")).hexdigest()

    def _start_playback(self) -> None:
        gap = float(self.gap_spin.value())
        gaps = self._gaps_for(getattr(self, "_play_segs", []))
        gaps += [gap] * (len(self._files) - len(gaps))
        self.engine.start(
            self._files,
            mode=P.MODE_ONCE,
            gap_sec=gap,
            gaps=gaps,
            volumes=getattr(self, "_volumes", []) or [100] * len(self._files),
        )

    def _on_synth_fail(self, msg: str, gen: int = 0) -> None:
        if gen and gen != self._gen:
            return
        self.btn_play.setEnabled(True)
        self.btn_play.setText("▶  生成并播放")
        self.progress.setValue(0)
        self.status_label.setText("合成失败")
        QMessageBox.critical(self, "合成失败", msg.split("\n")[0])

    # ------------------------------------------------------------ 播放回调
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
            P.STATE_PLAYING: "正在播放对话",
            P.STATE_PAUSED: "已暂停",
            P.STATE_WAITING: "等待下一次播放…",
        }.get(s, s)
        if not self.status_label.text().startswith("正在合成"):
            self.status_label.setText(txt)
        if s == P.STATE_PAUSED:
            self.btn_pause.setText("继续")
        elif s in (P.STATE_PLAYING, P.STATE_WAITING, P.STATE_SCHEDULED):
            self.btn_pause.setText("暂停")
        if s == P.STATE_IDLE:
            self.cd_label.setText("")
            # 播完保留最终进度，方便看总时长；下次开播时再清零

    def _on_segment(self, i: int, total: int) -> None:
        if i == 1:
            self._done_ms = 0
        elif i > self._cur_idx:
            self._done_ms += self._cur_dur
        self._cur_idx = i
        self._cur_dur = 0
        self._seg_total = total
        segs = getattr(self, "_play_segs", [])
        if 0 < i <= len(segs):
            sp = segs[i - 1]["speaker"]
            self.status_label.setText(f"第 {i} / {total} 段 · 角色 {sp} 正在说")
        else:
            self.status_label.setText(f"第 {i} / {total} 段")
        self.play_seg.setText(f"第 {i} / {total} 段")

    @staticmethod
    def _fmt_ms(ms: int) -> str:
        s = max(0, int(ms) // 1000)
        m, s = divmod(s, 60)
        h, m = divmod(m, 60)
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"

    def _on_position(self, pos: int, dur: int) -> None:
        if dur > 0:
            self._cur_dur = dur
        total_seg = max(1, self._seg_total)
        frac = (max(0, self._cur_idx - 1) + (pos / dur if dur else 0)) / total_seg
        self.play_bar.setValue(int(max(0.0, min(1.0, frac)) * 1000))
        # 用实测时长修正估算
        if 0 < self._cur_idx <= len(self._est_ms) and dur > 0:
            self._est_ms[self._cur_idx - 1] = dur
            self._total_est = sum(self._est_ms)
        cur = self._done_ms + pos
        txt = f"本遍 {self._fmt_ms(cur)}"
        if self._round_total > 0:
            txt += f" / 共 {self._fmt_ms(self._round_total)}"
        elif self._total_est > 0:
            txt += f" / 约 {self._fmt_ms(self._total_est)}"
        self.play_time.setText(txt)

    def _on_round(self, n: int) -> None:
        self._round_total = self._done_ms + self._cur_dur
        self.status_label.setText(f"已完成第 {n} 遍播放")
        if self._round_total > 0:
            self.play_time.setText(
                f"本遍 {self._fmt_ms(self._round_total)} / 共 {self._fmt_ms(self._round_total)}")

    def _reset_progress(self) -> None:
        self._done_ms = 0
        self._cur_idx = 0
        self._cur_dur = 0
        self._seg_total = 0
        self.play_bar.setValue(0)
        self.play_time.setText("本遍 00:00")
        self.play_seg.setText("")

    def _on_countdown(self, sec: int) -> None:
        if sec < 0:
            self.cd_label.setText("")
            return
        m, s = divmod(int(sec), 60)
        h, m = divmod(m, 60)
        txt = f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"
        prefix = "距开播 " if self.engine.state == P.STATE_SCHEDULED else "距下次播放 "
        self.cd_label.setText(prefix + txt)

    # ------------------------------------------------------------ 外部
    def set_script(self, text: str, title: str = "") -> None:
        """title 用 AI 的提示词，保存音频时直接当文件名"""
        self._title = title or ""
        self.editor.setPlainText(text)
        self._parse(quiet=True)     # 从 AI 页跳过来不弹「解析完成」，直接能播
