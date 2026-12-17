# -*- coding: utf-8 -*-
"""播放器页：浏览音频库，选一个文件播放，可设置循环方式"""
from __future__ import annotations

import time
from pathlib import Path

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (QApplication, QCheckBox, QComboBox, QDoubleSpinBox,
                             QHBoxLayout, QLabel, QListWidget,
                             QListWidgetItem, QMessageBox, QProgressBar,
                             QSizePolicy, QSlider, QSpinBox, QVBoxLayout,
                             QWidget)

from core import player as P
from core.config import CFG, audio_dir, unique_path
from core.merge import duration_seconds
from ui import widgets as W


class PagePlayer(QWidget):
    will_play = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.engine = P.PlaybackEngine(self)
        self._cur: Path | None = None
        self._done_ms = 0
        self._cur_idx = 0
        self._cur_dur = 0
        self._seg_total = 0
        self._est_ms: list[float] = []
        self._total_est = 0.0
        self._round_total = 0
        self._queue: list[Path] = []
        self._build()
        self._wire()
        self.refresh()

    # ------------------------------------------------------------ 界面
    def _build(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(14)

        # ---------- 左：音频库 ----------
        left = QVBoxLayout()
        left.setSpacing(8)

        head = QHBoxLayout()
        head.addWidget(W.label("音频库", "h1"))
        self.count_label = W.muted("")
        head.addWidget(self.count_label)
        self.checked_label = W.muted("")
        head.addWidget(self.checked_label)
        head.addStretch(1)
        self.btn_all = W.button("全选", "ghost", "勾选列表里全部音频")
        self.btn_none = W.button("清空勾选", "ghost")
        self.btn_refresh = W.button("刷新", "ghost")
        self.btn_open = W.button("打开目录", "ghost")
        head.addWidget(self.btn_all)
        head.addWidget(self.btn_none)
        head.addWidget(self.btn_refresh)
        head.addWidget(self.btn_open)
        left.addLayout(head)

        self.list = QListWidget()
        self.list.setAlternatingRowColors(True)
        left.addWidget(self.list, 1)

        tip = W.hint("勾选一条或多条（勾几条就按顺序播几条），也可以双击单条直接播。"
                     "右键可以重命名、打开所在文件夹、删除。")
        left.addWidget(tip)
        root.addLayout(left, 1)

        # ---------- 右：播放控制 ----------
        side = QWidget()
        side.setFixedWidth(360)
        sv = QVBoxLayout(side)
        sv.setContentsMargins(0, 0, 0, 0)
        sv.setSpacing(10)

        g1 = W.group("播放方式")
        l1 = QVBoxLayout(g1)
        l1.setSpacing(8)
        self.mode_combo = QComboBox()
        for k in (P.MODE_ONCE, P.MODE_LOOP, P.MODE_LOOP_N, P.MODE_INTERVAL):
            self.mode_combo.addItem(P.MODE_LABELS[k], k)
        l1.addWidget(self.mode_combo)

        r1 = QHBoxLayout()
        self.loop_hint = W.muted("循环遍数")
        r1.addWidget(self.loop_hint)
        self.loop_spin = QSpinBox()
        self.loop_spin.setRange(1, 9999)
        self.loop_spin.setSuffix(" 遍")
        self.loop_spin.setValue(3)
        r1.addWidget(self.loop_spin, 1)
        l1.addLayout(r1)

        r2 = QHBoxLayout()
        self.interval_hint = W.muted("间隔时间")
        r2.addWidget(self.interval_hint)
        self.interval_spin = QDoubleSpinBox()
        self.interval_spin.setRange(0.1, 1440)
        self.interval_spin.setSingleStep(0.5)
        self.interval_spin.setDecimals(1)
        self.interval_spin.setSuffix(" 分钟")
        self.interval_spin.setValue(5)
        r2.addWidget(self.interval_spin, 1)
        l1.addLayout(r2)

        l1.addWidget(W.hline())

        r3 = QHBoxLayout()
        r3.addWidget(W.muted("语速"))
        self.rate_slider = QSlider(Qt.Horizontal)
        self.rate_slider.setRange(100, 200)
        self.rate_slider.setValue(100)
        self.rate_slider.setToolTip("100 = 原速，200 = 2 倍速。实时生效，音调会跟着变")
        r3.addWidget(self.rate_slider, 1)
        self.rate_val = W.muted("100%")
        self.rate_val.setFixedWidth(58)
        r3.addWidget(self.rate_val)
        l1.addLayout(r3)

        r4 = QHBoxLayout()
        r4.addWidget(W.muted("音量"))
        self.vol_slider = QSlider(Qt.Horizontal)
        self.vol_slider.setRange(0, 100)
        self.vol_slider.setValue(92)
        self.vol_slider.setToolTip("系统限制最大 100%；想更响请调 Windows 音量")
        r4.addWidget(self.vol_slider, 1)
        self.vol_val = W.muted("92%")
        self.vol_val.setFixedWidth(46)
        r4.addWidget(self.vol_val)
        l1.addLayout(r4)

        l1.addWidget(W.hint("音调没法单独调：已生成的音频只有播放速率一个旋钮，"
                            "调语速时音调会一起变。要单独改音调，回配音页调好重新生成。"))

        rb0 = QHBoxLayout()
        rb0.addStretch(1)
        self.btn_reset = W.button("恢复默认", "ghost", "语速 100%、音量 92%")
        rb0.addWidget(self.btn_reset)
        l1.addLayout(rb0)
        sv.addWidget(g1)

        self.now_label = QLabel("还没有选择音频")
        self.now_label.setObjectName("status")
        self.now_label.setWordWrap(True)
        sv.addWidget(self.now_label)

        row = QHBoxLayout()
        row.setSpacing(6)
        self.btn_play = W.button("▶  播放", "primary")
        self.btn_play.setMinimumHeight(40)
        self.btn_pause = W.button("暂停")
        self.btn_pause.setFixedWidth(72)
        self.btn_pause.setMinimumHeight(40)
        self.btn_stop = W.button("停止", "danger")
        self.btn_stop.setFixedWidth(72)
        self.btn_stop.setMinimumHeight(40)
        row.addWidget(self.btn_play, 1)
        row.addWidget(self.btn_pause)
        row.addWidget(self.btn_stop)
        sv.addLayout(row)

        prow = QHBoxLayout()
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
        sv.addStretch(1)

        root.addWidget(side, 0)

    # ------------------------------------------------------------ 信号
    def _wire(self) -> None:
        self.btn_refresh.clicked.connect(self.refresh)
        self.list.setContextMenuPolicy(Qt.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._ctx_menu)
        self.btn_open.clicked.connect(self._open_dir)
        self.list.itemDoubleClicked.connect(lambda _i: self._play())
        self.btn_all.clicked.connect(lambda: self._check_all(True))
        self.btn_none.clicked.connect(lambda: self._check_all(False))
        self.btn_play.clicked.connect(self._play)
        self.btn_pause.clicked.connect(self._pause)
        self.btn_stop.clicked.connect(lambda: self.engine.stop())
        self.mode_combo.currentIndexChanged.connect(self._sync_mode)
        self.rate_slider.valueChanged.connect(self._on_rate)
        self.vol_slider.valueChanged.connect(self._on_vol)
        self.btn_reset.clicked.connect(self._reset)

        e = self.engine
        e.state_changed.connect(self._on_state)
        e.position_changed.connect(self._on_position)
        e.segment_changed.connect(self._on_segment)
        e.countdown.connect(self._on_countdown)
        e.round_done.connect(self._on_round)
        e.error.connect(lambda m: self.now_label.setText("⚠ " + m.split("\n")[0]))

        self.rate_slider.setValue(int(CFG.get("player.rate", 100) or 100))
        self.vol_slider.setValue(int(CFG.get("player.volume", 92) or 92))
        self.rate_val.setText(f"{self.rate_slider.value()}%")
        self.vol_val.setText(f"{self.vol_slider.value()}%")
        self.engine.set_rate(self.rate_slider.value() / 100.0)
        self.engine.set_volume(self.vol_slider.value())
        i = self.mode_combo.findData(CFG.get("play.mode", P.MODE_LOOP))
        self.mode_combo.setCurrentIndex(max(0, i))
        self.loop_spin.setValue(int(CFG.get("play.loop_total", 3) or 3))
        self.interval_spin.setValue(float(CFG.get("play.interval_min", 5) or 5))
        self._sync_mode()

    def _on_rate(self, v: int) -> None:
        rate = v / 100.0                # 100 → 1.0 倍，200 → 2.0 倍
        self.rate_val.setText(f"{v}%")
        self.rate_val.setToolTip(f"实际倍速 {rate:.2f}×")
        self.engine.set_rate(rate)
        CFG.set("player.rate", v)

    def _reset(self) -> None:
        self.rate_slider.setValue(100)
        self.vol_slider.setValue(92)

    def _on_vol(self, v: int) -> None:
        self.vol_val.setText(f"{v}%")
        self.engine.set_volume(v)
        CFG.set("player.volume", v)

    def _sync_mode(self, *_a) -> None:
        mode = self.mode_combo.currentData()
        self.loop_hint.setVisible(mode == P.MODE_LOOP_N)
        self.loop_spin.setVisible(mode == P.MODE_LOOP_N)
        self.interval_hint.setVisible(mode == P.MODE_INTERVAL)
        self.interval_spin.setVisible(mode == P.MODE_INTERVAL)
        CFG.set("play.mode", mode)

    # ------------------------------------------------------------ 列表
    def refresh(self) -> None:
        self.list.blockSignals(True)
        self.list.clear()
        files = [p for p in audio_dir().iterdir()
                 if p.suffix.lower() in (".mp3", ".wav")
                 and not p.name.startswith("_")]
        files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        self.count_label.setText(f"{len(files)} 个")
        for p in files:
            it = QListWidgetItem()
            it.setData(Qt.UserRole, str(p))
            card = QWidget()
            ch = QHBoxLayout(card)
            ch.setContentsMargins(8, 3, 10, 3)
            ch.setSpacing(8)

            # 复选框必须放在卡片里面。
            # 用 item 自带的 checkable 会被 setItemWidget 的卡片挡住，
            # 看得见但点不动（用户反馈"无法取消勾选"就是这么来的）。
            cb = QCheckBox()
            cb.setToolTip("勾选后参与「按顺序播放」")
            cb.setStyleSheet("QCheckBox::indicator { width: 16px; height: 16px; }")
            ch.addWidget(cb, 0, Qt.AlignVCenter)

            body = QWidget()
            bv = QVBoxLayout(body)
            bv.setContentsMargins(0, 0, 0, 0)
            bv.setSpacing(1)
            name = QLabel(p.stem)
            name.setObjectName("voiceName")
            name.setWordWrap(False)
            dur = duration_seconds(p)
            sub = W.hint(f"{int(dur // 60)}:{int(dur % 60):02d} · "
                         f"{p.stat().st_size // 1024} KB · "
                         f"{time.strftime('%m-%d %H:%M', time.localtime(p.stat().st_mtime))}")
            bv.addWidget(name)
            bv.addWidget(sub)
            ch.addWidget(body, 1)

            card.setFixedHeight(54)
            it.setSizeHint(card.sizeHint())
            self.list.addItem(it)
            self.list.setItemWidget(it, card)
            cb.stateChanged.connect(lambda _s: self._update_checked())
        if not files:
            it = QListWidgetItem("还没有音频，先去「配音播放」或「多人对话」生成一段")
            it.setFlags(Qt.NoItemFlags)
            it.setTextAlignment(Qt.AlignCenter)
            self.list.addItem(it)
        self.list.blockSignals(False)
        self._update_checked()

    def _ctx_menu(self, pos) -> None:
        it = self.list.itemAt(pos)
        if not it:
            return
        path = it.data(Qt.UserRole)
        if not path:
            return
        from PyQt5.QtWidgets import QMenu
        m = QMenu(self)
        a_play = m.addAction("▶  播放")
        a_rename = m.addAction("重命名…")
        a_open = m.addAction("打开所在文件夹")
        m.addSeparator()
        a_del = m.addAction("删除这个音频")
        act = m.exec_(self.list.mapToGlobal(pos))
        if act == a_play:
            self._play()
        elif act == a_rename:
            self._rename(path)
        elif act == a_open:
            import os
            os.startfile(str(Path(path).parent))
        elif act == a_del:
            self._delete(path)

    def _rename(self, path: str) -> None:
        """改文件名（右键菜单）"""
        import re
        from PyQt5.QtWidgets import QInputDialog
        p = Path(path)
        new, ok = QInputDialog.getText(self, "重命名", "新名字（不用写 .mp3）：",
                                       text=p.stem)
        if not ok:
            return
        new = re.sub(r'[\\/:*?"<>|\r\n\t]+', " ", new or "").strip(" .")
        if not new or new == p.stem:
            return
        dst = unique_path(p.parent, new, p.suffix)
        try:
            p.rename(dst)
        except Exception as e:
            QMessageBox.warning(self, "重命名失败",
                                f"{e}\n\n可能正在播放，先点停止再改")
            return
        if self._cur and self._cur.resolve() == p.resolve():
            self._cur = dst
        self.refresh()

    def _delete(self, path: str) -> None:
        p = Path(path)
        if QMessageBox.question(
                self, "确认删除",
                f"删除「{p.stem}」？\n\n文件会被直接删掉，不进回收站。") != QMessageBox.Yes:
            return
        try:
            p.unlink()
        except Exception as e:
            QMessageBox.warning(self, "删除失败", f"{e}\n\n可能正在播放，先点停止再删")
            return
        if self._cur and self._cur.resolve() == p.resolve():
            self.engine.stop(silent=True)
            self._cur = None
            self.now_label.setText("还没有选择音频")
        self.refresh()

    def _open_dir(self) -> None:
        import os
        os.startfile(str(audio_dir()))

    def _selected(self) -> Path | None:
        it = self.list.currentItem()
        if not it:
            return None
        v = it.data(Qt.UserRole)
        return Path(v) if v else None

    def _row_check(self, it) -> "QCheckBox | None":
        w = self.list.itemWidget(it)
        return w.findChild(QCheckBox) if w else None

    def _checked_files(self) -> list[Path]:
        """勾选的音频，按列表显示顺序"""
        out: list[Path] = []
        for i in range(self.list.count()):
            it = self.list.item(i)
            cb = self._row_check(it)
            if not cb or not cb.isChecked():
                continue
            v = it.data(Qt.UserRole)
            if v:
                p = Path(v)
                if p.exists():
                    out.append(p)
        return out

    def _check_all(self, on: bool) -> None:
        for i in range(self.list.count()):
            cb = self._row_check(self.list.item(i))
            if cb:
                cb.blockSignals(True)
                cb.setChecked(on)
                cb.blockSignals(False)
        self._update_checked()

    def _update_checked(self) -> None:
        n = len(self._checked_files())
        self.checked_label.setText(f"已勾选 {n} 个" if n else "")

    # ------------------------------------------------------------ 播放
    def _play(self) -> None:
        files = self._checked_files()
        if not files:
            f = self._selected()
            if not f or not f.exists():
                QMessageBox.information(
                    self, "先选音频",
                    "在左边列表里勾选一条或多条（勾几条就按顺序播几条）")
                return
            files = [f]

        self.will_play.emit()
        self._cur = files[0]
        self._queue = files
        durs = [duration_seconds(f) for f in files]
        total = sum(durs)
        if len(files) == 1:
            label = files[0].stem
        else:
            label = f"共 {len(files)} 个音频（从「{files[0].stem}」开始）"
        self.now_label.setText(f"正在播放：{label}")
        self._est_ms = [max(300.0, d * 1000) for d in durs]
        self._total_est = total * 1000
        self._done_ms = 0
        self._cur_idx = 0
        self._cur_dur = 0
        self._round_total = 0
        self.play_bar.setValue(0)
        self.play_time.setText("本遍 00:00 / 共 " + self._fmt(total * 1000))
        self.engine.start(
            files,
            mode=self.mode_combo.currentData(),
            loop_total=self.loop_spin.value(),
            interval_min=self.interval_spin.value(),
            gap_sec=0.4,
        )

    def _pause(self) -> None:
        if self.engine.state == P.STATE_PAUSED:
            self.engine.resume()
            self.btn_pause.setText("暂停")
        elif self.engine.state == P.STATE_PLAYING:
            self.engine.pause()
            self.btn_pause.setText("继续")

    @staticmethod
    def _fmt(ms: float) -> str:
        s = max(0, int(ms) // 1000)
        m, s = divmod(s, 60)
        h, m = divmod(m, 60)
        return f"{h}:{m:02d}:{s:02d}" if h else f"{m:02d}:{s:02d}"

    def _on_state(self, s: str) -> None:
        txt = {
            P.STATE_IDLE: "待机中",
            P.STATE_PLAYING: "正在播放",
            P.STATE_PAUSED: "已暂停",
            P.STATE_WAITING: "等待下一次播放…",
            P.STATE_SCHEDULED: "已定时",
        }.get(s, s)
        if self._cur:
            n = len(getattr(self, "_queue", []) or [])
            name = self._cur.stem if n <= 1 else f"共 {n} 个"
            self.now_label.setText(f"{txt}：{name}")
        if s == P.STATE_PAUSED:
            self.btn_pause.setText("继续")
        elif s in (P.STATE_PLAYING, P.STATE_WAITING):
            self.btn_pause.setText("暂停")

    def _on_segment(self, i: int, total: int) -> None:
        if i == 1:
            self._done_ms = 0
        elif i > self._cur_idx:
            self._done_ms += self._cur_dur
        self._cur_idx = i
        self._cur_dur = 0
        self._seg_total = total
        self.play_seg.setText(f"第 {i} / {total} 段")

    def _on_position(self, pos: int, dur: int) -> None:
        if dur > 0:
            self._cur_dur = dur
            if 0 < self._cur_idx <= len(self._est_ms):
                self._est_ms[self._cur_idx - 1] = dur
                self._total_est = sum(self._est_ms)
        frac = pos / dur if dur else 0
        self.play_bar.setValue(int(max(0.0, min(1.0, frac)) * 1000))
        txt = f"本遍 {self._fmt(self._done_ms + pos)}"
        if self._total_est > 0:
            txt += f" / 共 {self._fmt(self._total_est)}"
        self.play_time.setText(txt)

    def _on_round(self, n: int) -> None:
        self._round_total = self._done_ms + self._cur_dur

    def _on_countdown(self, sec: int) -> None:
        if sec < 0:
            self.cd_label.setText("")
            return
        m, s = divmod(int(sec), 60)
        self.cd_label.setText(f"距下次播放 {m:02d}:{s:02d}")
