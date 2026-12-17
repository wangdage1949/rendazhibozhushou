# -*- coding: utf-8 -*-
"""播放调度引擎

支持四种播放策略：
  once      只播一遍
  loop      无限循环
  loop_n    循环 N 遍
  interval  播完一遍后等 N 分钟再播（可无限，也可限定遍数）
另外支持「定时开播」：到指定时刻自动开始。
"""
from __future__ import annotations

import time
from datetime import datetime, timedelta
from pathlib import Path

from PyQt5.QtCore import QObject, QTimer, QUrl, pyqtSignal
from PyQt5.QtMultimedia import QMediaContent, QMediaPlayer

MODE_ONCE = "once"
MODE_LOOP = "loop"
MODE_LOOP_N = "loop_n"
MODE_INTERVAL = "interval"

MODE_LABELS = {
    MODE_ONCE: "按顺序播放 1 次",
    MODE_LOOP: "按顺序无限循环",
    MODE_LOOP_N: "按顺序循环 N 遍",
    MODE_INTERVAL: "按顺序播放，每遍间隔 N 分钟",
}

STATE_IDLE = "idle"
STATE_SCHEDULED = "scheduled"
STATE_PLAYING = "playing"
STATE_PAUSED = "paused"
STATE_WAITING = "waiting"


class PlaybackEngine(QObject):
    state_changed = pyqtSignal(str)
    segment_changed = pyqtSignal(int, int)     # 当前第几段(1起), 总段数
    position_changed = pyqtSignal(int, int)    # 毫秒, 总毫秒
    countdown = pyqtSignal(int)                # 距下次播放的秒数，-1 表示无
    round_done = pyqtSignal(int)               # 已完成第几遍
    log = pyqtSignal(str)
    error = pyqtSignal(str)
    all_finished = pyqtSignal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.player = QMediaPlayer(self, QMediaPlayer.StreamPlayback)
        self.player.setVolume(92)
        self.player.mediaStatusChanged.connect(self._on_status)
        self.player.positionChanged.connect(self._on_position)
        self.player.durationChanged.connect(lambda d: self.position_changed.emit(self.player.position(), d))
        try:
            self.player.error.connect(self._on_error)
        except Exception:
            pass

        self.queue: list[Path] = []
        self.idx = 0
        self.mode = MODE_LOOP
        self.loop_total = 3
        self.interval_min = 5.0
        self.gap_sec = 0.4
        self.gaps: list[float] = []      # 逐段间隔（双人对话用）
        self.volumes: list[int] = []     # 逐段音量（0~100，双人对话用）
        self.master_volume = 92
        self.rate = 1.0                  # 播放速率（1.0 = 原速）
        self._ready = False              # 当前这段是否已真正加载好
        self._seg_t0 = 0.0               # 当前这段开始时间
        self._retried = False            # 本段是否已重试过
        self.rounds_done = 0
        self._state = STATE_IDLE
        self._deadline = 0.0
        self._pending = ""
        self._manual_stop = False

        self._tick = QTimer(self)
        self._tick.setInterval(500)
        self._tick.timeout.connect(self._on_tick)

    # ------------------------------------------------------------ 状态
    @property
    def state(self) -> str:
        return self._state

    def _set_state(self, s: str) -> None:
        if s != self._state:
            self._state = s
            self.state_changed.emit(s)

    # ------------------------------------------------------------ 启动
    def start(self, files: list, mode: str = MODE_LOOP, loop_total: int = 3,
              interval_min: float = 5.0, gap_sec: float = 0.4,
              start_at: datetime | None = None,
              gaps: list | None = None,
              volumes: list | None = None) -> None:
        files = [Path(f) for f in files if Path(f).exists()]
        if not files:
            self.error.emit("没有可播放的音频")
            return

        self.stop(silent=True)
        self.queue = files
        self.mode = mode
        self.loop_total = max(1, int(loop_total))
        self.interval_min = max(0.0, float(interval_min))
        self.gap_sec = max(0.0, float(gap_sec))
        self.gaps = [max(0.0, float(g)) for g in (gaps or [])]
        self.volumes = [max(0, min(100, int(v))) for v in (volumes or [])]
        self.rounds_done = 0
        self._manual_stop = False

        if start_at and start_at > datetime.now() + timedelta(seconds=1):
            self._schedule(start_at.timestamp(), "start")
            self._set_state(STATE_SCHEDULED)
            self.log.emit(f"已定时：{start_at:%H:%M:%S} 自动开播（共 {len(files)} 段）")
        else:
            self._begin_round()

    def _schedule(self, deadline: float, pending: str) -> None:
        self._deadline = deadline
        self._pending = pending
        self._tick.start()
        self._emit_countdown()

    def _begin_round(self) -> None:
        self.idx = 0
        self.log.emit(f"开始第 {self.rounds_done + 1} 遍播放")
        self._play_current()

    # ------------------------------------------------------------ 播放
    def _play_current(self) -> None:
        if self._manual_stop:
            return
        if self.idx >= len(self.queue):
            self._round_finished()
            return
        f = self.queue[self.idx]
        vol = self.master_volume
        if self.volumes and self.idx < len(self.volumes):
            vol = int(self.master_volume * self.volumes[self.idx] / 100)
        self.player.setVolume(max(0, min(100, vol)))
        self._ready = False
        self._retried = False
        self._seg_t0 = time.time()
        self.player.setMedia(QMediaContent(QUrl.fromLocalFile(str(f.resolve()))))
        self.player.play()
        try:
            self.player.setPlaybackRate(self.rate)   # 换文件后要重设
        except Exception:
            pass
        self._set_state(STATE_PLAYING)
        self.segment_changed.emit(self.idx + 1, len(self.queue))

    def _on_status(self, status) -> None:
        # 加载完成才算「就绪」：避免上一段残留的 EndOfMedia 把这一轮的第一句顶掉
        if status in (QMediaPlayer.LoadedMedia, QMediaPlayer.BufferedMedia,
                      QMediaPlayer.BufferingMedia):
            self._ready = True
            return
        if status == QMediaPlayer.EndOfMedia:
            if self._manual_stop:
                return
            if not self._ready:
                return
            # 刚播就"结束"，说明这一句根本没放出来，重试一次
            if time.time() - self._seg_t0 < 0.5 and not self._retried:
                self._retried = True
                self.log.emit(f"第 {self.idx + 1} 句加载异常，正在重试…")
                QTimer.singleShot(150, self._replay_current)
                return
            gap = self.gap_sec
            if self.gaps and self.idx < len(self.gaps):
                gap = self.gaps[self.idx]
            self.idx += 1
            QTimer.singleShot(int(gap * 1000) + 30, self._play_current)
        elif status == QMediaPlayer.InvalidMedia:
            if self._manual_stop:
                return
            if not self._retried:
                self._retried = True
                self._ready = False
                self.log.emit(f"第 {self.idx + 1} 句打不开，重试中…")
                QTimer.singleShot(150, self._replay_current)
                return
            self.error.emit(
                f"音频无法播放：{self.queue[self.idx] if self.idx < len(self.queue) else ''}")
            self.idx += 1
            QTimer.singleShot(60, self._play_current)

    def _replay_current(self) -> None:
        if self._manual_stop or self.idx >= len(self.queue):
            return
        self._play_current()

    def _on_position(self, pos: int) -> None:
        self.position_changed.emit(pos, self.player.duration())

    def _on_error(self, *_args) -> None:
        msg = self.player.errorString() or "未知播放错误"
        self.error.emit(f"播放器错误：{msg}")

    # ------------------------------------------------------------ 一遍结束
    def _round_finished(self) -> None:
        self.rounds_done += 1
        self.round_done.emit(self.rounds_done)
        self.countdown.emit(-1)

        if self.mode == MODE_ONCE:
            self.log.emit("播放完毕")
            self._finish_all()
            return

        if self.mode == MODE_LOOP_N and self.rounds_done >= self.loop_total:
            self.log.emit(f"已完成 {self.rounds_done} 遍，停止")
            self._finish_all()
            return

        wait_sec = 0.0
        if self.mode == MODE_INTERVAL:
            wait_sec = self.interval_min * 60
            if wait_sec <= 0:
                wait_sec = 0.5

        if wait_sec > 0:
            self._set_state(STATE_WAITING)
            self._schedule(time.time() + wait_sec, "round")
            self.log.emit(f"第 {self.rounds_done} 遍结束，{self._fmt_wait(wait_sec)} 后重播")
        else:
            QTimer.singleShot(int(self.gap_sec * 1000) + 30, self._begin_round)

    def _finish_all(self) -> None:
        self._tick.stop()
        self._set_state(STATE_IDLE)
        self.countdown.emit(-1)
        self.all_finished.emit()

    # ------------------------------------------------------------ 计时
    def _on_tick(self) -> None:
        remain = int(round(self._deadline - time.time()))
        if remain <= 0:
            self._tick.stop()
            act = self._pending
            self._pending = ""
            self.countdown.emit(-1)
            if act in ("start", "round"):
                self._begin_round()
            return
        self.countdown.emit(remain)

    def _emit_countdown(self) -> None:
        self.countdown.emit(max(0, int(round(self._deadline - time.time()))))

    @staticmethod
    def _fmt_wait(sec: float) -> str:
        sec = int(sec)
        if sec >= 60:
            m, s = divmod(sec, 60)
            return f"{m} 分 {s} 秒" if s else f"{m} 分钟"
        return f"{sec} 秒"

    # ------------------------------------------------------------ 控制
    def pause(self) -> None:
        if self._state == STATE_PLAYING:
            self.player.pause()
            self._set_state(STATE_PAUSED)

    def resume(self) -> None:
        if self._state == STATE_PAUSED:
            self.player.play()
            self._set_state(STATE_PLAYING)

    def stop(self, silent: bool = False) -> None:
        self._manual_stop = True
        self._tick.stop()
        self._pending = ""
        self._deadline = 0.0
        try:
            self.player.stop()
            self.player.setMedia(QMediaContent())
        except Exception:
            pass
        self.idx = 0
        self.queue = []
        self.gaps = []
        self.volumes = []
        self.rounds_done = 0
        self.countdown.emit(-1)
        self._set_state(STATE_IDLE)
        if not silent:
            self.log.emit("已停止")

    def set_rate(self, r: float) -> None:
        """播放速率：0.5 ~ 2.0 倍"""
        self.rate = max(0.5, min(2.0, float(r)))
        try:
            self.player.setPlaybackRate(self.rate)
        except Exception:
            pass

    def set_volume(self, v: int) -> None:
        self.master_volume = max(0, min(100, int(v)))
        self.player.setVolume(self.master_volume)
