# -*- coding: utf-8 -*-
"""声音克隆页：录一段自己的声音 → 上传 → 之后就能用自己的声音配音"""
from __future__ import annotations

import time
import webbrowser
from pathlib import Path

import wave

import numpy as np
from PyQt5.QtCore import QThread, QTimer, QUrl, Qt, pyqtSignal
from PyQt5.QtMultimedia import QMediaContent, QMediaPlayer
from PyQt5.QtWidgets import (QComboBox, QFileDialog, QHBoxLayout, QLabel,
                             QLineEdit, QListWidget, QListWidgetItem,
                             QMessageBox, QPlainTextEdit, QScrollArea,
                             QVBoxLayout, QWidget)

from core.clone import (PROVIDERS, PROVIDER_MAP, add_voice, enroll,
                        list_voices, remove_voice, synth_clone, transcribe)
from core.config import CFG, voice_lib_dir
from core.prompts import CLONE_SAMPLE_TEXT, CLONE_SAMPLE_TIP
from core.worker import Task
from ui import widgets as W



def _trim_silence(audio, sr: int, thresh: float = 0.012, margin: float = 0.12):
    """掐掉首尾静音，各留一点余量"""
    if audio is None or len(audio) == 0:
        return audio
    idx = np.where(np.abs(audio) > thresh)[0]
    if len(idx) == 0:
        return audio
    m = int(sr * margin)
    a = max(0, idx[0] - m)
    b = min(len(audio), idx[-1] + m)
    return audio[a:b]


class SysAudioRecorder(QThread):
    """录制电脑正在播放的声音（WASAPI 回环），不需要麦克风"""

    done = pyqtSignal(bool, str)
    tick = pyqtSignal(int)

    def __init__(self, out_path: str, seconds: int = 20, sr: int = 48000,
                 parent=None):
        super().__init__(parent)
        self.out_path = out_path
        self.seconds = seconds
        self.sr = sr
        self._running = True

    def stop(self) -> None:
        self._running = False

    def run(self) -> None:
        try:
            import soundcard as sc
            # 必须录「默认扬声器」的回环，否则可能录到虚拟设备（全是静音）
            mic = None
            try:
                spk = sc.default_speaker()
                mic = sc.get_microphone(id=str(spk.name), include_loopback=True)
            except Exception:
                mic = None
            if mic is None:
                loops = [m for m in sc.all_microphones(include_loopback=True)
                         if getattr(m, "isloopback", False)]
                if not loops:
                    self.done.emit(False, "没找到可录制的系统声音设备")
                    return
                mic = loops[0]
            chunks = []
            with mic.recorder(samplerate=self.sr, channels=1) as rec:
                for i in range(self.seconds):
                    if not self._running:
                        break
                    chunks.append(rec.record(numframes=self.sr))
                    self.tick.emit(i + 1)
            if not chunks:
                self.done.emit(False, "没有录到声音")
                return
            audio = np.concatenate(chunks).astype(np.float32).reshape(-1)
            # 去掉首尾静音：开头空白会让克隆模型判断错语速
            audio = _trim_silence(audio, self.sr)
            peak = float(np.abs(audio).max()) if audio.size else 0.0
            if peak > 1e-6:
                audio = audio / peak * 0.95
            pcm = (np.clip(audio, -1.0, 1.0) * 32767).astype("<i2")
            with wave.open(self.out_path, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(self.sr)
                w.writeframes(pcm.tobytes())
            self.done.emit(True, self.out_path)
        except Exception as e:
            self.done.emit(False, f"{type(e).__name__}: {e}")


class PageClone(QWidget):
    voices_changed = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self.audio_path: str = ""
        self._ready = False
        self._recorder = None
        self._rec_timer = QTimer(self)
        self._rec_timer.setInterval(1000)
        self._rec_timer.timeout.connect(self._rec_tick)
        self._rec_sec = 0
        self._task: Task | None = None
        self._preview = QMediaPlayer(self, QMediaPlayer.StreamPlayback)
        self._build()
        self.refresh_list()

    # ------------------------------------------------------------ 界面
    def _build(self) -> None:
        root = QHBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(14)

        # ============ 左：克隆流程 ============
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(10)

        g0 = W.group("为什么要克隆声音")
        z0 = QVBoxLayout(g0)
        z0.addWidget(W.muted(
            "内置音色再好，也不是你的声音。克隆之后，你的直播口播就是"
            "「你本人在念」，观众听着更真、更信任。\n"
            "流程只有三步：录 20 秒 → 上传 → 得到「我的音色」，之后在配音页里直接选它。"))
        lv.addWidget(g0)

        g1 = W.group("① 选择克隆服务")
        z1 = QVBoxLayout(g1)
        z1.setSpacing(8)
        self.provider_combo = QComboBox()
        for p in PROVIDERS:
            self.provider_combo.addItem(p["name"], p["id"])
        z1.addWidget(self.provider_combo)

        row = QHBoxLayout()
        self.note_label = W.hint("")
        row.addWidget(self.note_label, 1)
        self.btn_apply = W.button("去申请 Key ↗", "ghost")
        row.addWidget(self.btn_apply)
        z1.addLayout(row)
        lv.addWidget(g1)

        g2 = W.group("② 录制 / 选择声音样本")
        z2 = QVBoxLayout(g2)
        z2.setSpacing(8)

        # 样本状态条：一条 chip 显示当前文件，右边放操作按钮
        r1 = QHBoxLayout()
        r1.setSpacing(8)
        self.file_label = QLabel("还没有样本")
        self.file_label.setObjectName("fileChip")
        self.file_label.setWordWrap(False)
        r1.addWidget(self.file_label)
        r1.addStretch(1)
        self.btn_pick = W.button("选择文件", "ghost")
        r1.addWidget(self.btn_pick)
        z2.addLayout(r1)

        r2 = QHBoxLayout()
        r2.setSpacing(8)
        self.btn_rec = W.button("● 开始麦克风录音（20 秒）", "primary")
        self.btn_rec.setToolTip("用麦克风录你自己的声音")
        self.btn_sys = W.button("● 开始本地音频录音（20 秒）", "ghost")
        self.btn_sys.setToolTip(
            "录制电脑正在播放的声音（桌面音频），不需要麦克风。\n"
            "适合直接拿现成的音频素材当样本。")
        self.btn_play_ref = W.button("试听样本", "ghost")
        self.btn_play_ref.setEnabled(False)
        r2.addWidget(self.btn_rec)
        r2.addWidget(self.btn_sys)
        r2.addWidget(self.btn_play_ref)
        r2.addStretch(1)
        self.rec_label = W.muted("")
        r2.addWidget(self.rec_label)
        z2.addLayout(r2)

        z2.addWidget(W.hline())

        row_t = QHBoxLayout()
        lb_ref = W.muted("样本里说的原话（可自行修改）")
        lb_ref.setWordWrap(False)
        row_t.addWidget(lb_ref)
        row_t.addStretch(1)
        self.btn_asr = W.button("识别录音内容", "ghost",
                                "用语音识别把样本里的话转成文字，填进朗读稿")
        self.btn_asr.clicked.connect(self._manual_asr)
        row_t.addWidget(self.btn_asr)
        self.btn_sample_text = W.button("用默认稿", "ghost", "填回默认朗读稿")
        row_t.addWidget(self.btn_sample_text)
        self.btn_save_default = W.button("设为默认", "ghost",
                                         "把当前这段存成默认朗读稿，下次打开自动带出来")
        row_t.addWidget(self.btn_save_default)
        z2.addLayout(row_t)

        self.ref_text = QPlainTextEdit()
        self.ref_text.setFixedHeight(150)
        self.ref_text.setPlainText(self._default_sample())
        self.ref_text.setPlaceholderText(
            "把录音时实际说的话，原样打在这里；也可以随便改成你自己想说的")
        z2.addWidget(self.ref_text)

        tip = W.hint("说的是别的内容？改成你实际说的话即可 —— 填得越准，克隆越像。")
        tip.setWordWrap(False)
        z2.addWidget(tip)
        lv.addWidget(g2)

        g3 = W.group("③ 生成我的音色")
        z3 = QVBoxLayout(g3)
        z3.setSpacing(8)
        r3 = QHBoxLayout()
        z3.addWidget(W.muted("音色名称"))
        self.name_edit = QLineEdit()
        self.name_edit.setPlaceholderText("例：我自己的声音")
        r3.addWidget(self.name_edit, 1)
        z3.addLayout(r3)
        self.btn_clone = W.button("开始克隆", "primary")
        self.btn_clone.setMinimumHeight(40)
        z3.addWidget(self.btn_clone)
        self.status = W.muted("")
        z3.addWidget(self.status)
        lv.addWidget(g3)
        lv.addStretch(1)

        left.setMinimumWidth(430)
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setFrameShape(QScrollArea.NoFrame)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        left_scroll.setWidget(left)
        root.addWidget(left_scroll, 3)

        # ============ 右：音色库 ============
        right = QWidget()
        rv = QVBoxLayout(right)
        rv.setContentsMargins(0, 0, 0, 0)
        rv.setSpacing(10)

        g4 = W.group("我的音色库")
        z4 = QVBoxLayout(g4)
        self.voice_list = QListWidget()
        z4.addWidget(self.voice_list, 1)
        r4 = QHBoxLayout()
        self.btn_try = W.button("试听")
        self.btn_del = W.button("删除", "danger")
        r4.addWidget(self.btn_try)
        r4.addWidget(self.btn_del)
        r4.addStretch(1)
        z4.addLayout(r4)
        rv.addWidget(g4, 1)

        g5 = W.group("录音要点（照做，克隆成功率 90% 以上）")
        z5 = QVBoxLayout(g5)
        z5.addWidget(W.muted(
            "1. 时长 10~30 秒，太长反而不好；\n"
            "2. 安静环境，关掉风扇、空调、窗外的声音；\n"
            "3. 手机离嘴 15 厘米左右，正常音量，别喊也别耳语；\n"
            "4. 语速正常、情绪平稳，不要唱歌、不要笑场；\n"
            "5. 只录你自己一个人说话，别有背景音乐；\n"
            "6. 填上「样本里说的原话」，相似度会明显提升。"))
        rv.addWidget(g5)
        root.addWidget(right, 2)

        # 事件
        self.provider_combo.currentIndexChanged.connect(self._on_provider)
        self.btn_apply.clicked.connect(self._open_apply)
        self.btn_pick.clicked.connect(self._pick_file)
        self.btn_rec.clicked.connect(self._toggle_record)
        self.btn_sys.clicked.connect(self._toggle_sys_record)
        self.btn_play_ref.clicked.connect(self._play_ref)
        self.btn_sample_text.clicked.connect(
            lambda: self.ref_text.setPlainText(self._default_sample()))
        self.btn_save_default.clicked.connect(self._save_default_sample)
        self.btn_clone.clicked.connect(self._do_clone)
        self.btn_try.clicked.connect(self._try_voice)
        self.btn_del.clicked.connect(self._del_voice)

        pid = CFG.get("clone.provider", "siliconflow")
        i = self.provider_combo.findData(pid)
        self.provider_combo.setCurrentIndex(max(0, i))
        self._ready = False
        self._on_provider()
        self._ready = True

    # ------------------------------------------------------------ 服务商
    @staticmethod
    def _default_sample() -> str:
        """默认朗读稿：优先用用户自定义的，没有就用内置的"""
        return (CFG.get("clone.sample_text") or "").strip() or CLONE_SAMPLE_TEXT

    def _save_default_sample(self) -> None:
        text = self.ref_text.toPlainText().strip()
        if not text:
            QMessageBox.information(self, "内容为空", "先写一段再设为默认")
            return
        CFG.set("clone.sample_text", text)
        self.status.setText("✅ 已设为默认朗读稿，下次打开会自动带出来")

    def _on_provider(self, *_a) -> None:
        pid = self.provider_combo.currentData()
        p = PROVIDER_MAP.get(pid, {})
        tip = p.get("tip", "")
        url = p.get("key_url", "")
        txt = tip
        if url:
            txt += f"\n申请地址：{url}"
        if pid in ("gptsovits", "custom"):
            txt += "\n这类自建服务不需要申请，直接填地址即可（在「设置」里配置）。"
        self.note_label.setText(txt)
        self.btn_apply.setEnabled(bool(url))
        if getattr(self, "_ready", False):
            CFG.set("clone.provider", pid)

    def _open_apply(self) -> None:
        url = PROVIDER_MAP.get(self.provider_combo.currentData(), {}).get("key_url", "")
        if url:
            webbrowser.open(url)

    # ------------------------------------------------------------ 样本
    def _pick_file(self) -> None:
        p, _ = QFileDialog.getOpenFileName(
            self, "选择声音样本", "",
            "音频文件 (*.wav *.mp3 *.m4a *.flac *.ogg);;所有文件 (*.*)")
        if p:
            self._set_audio(p)

    def _set_audio(self, p: str) -> None:
        self.audio_path = p
        name = Path(p).name
        if len(name) > 30:
            name = name[:27] + "…"
        self.file_label.setText(f"已选择：{name}")
        from ui import theme
        self.file_label.setStyleSheet(f"color:{theme.c('accent')};")
        self.btn_play_ref.setEnabled(True)
        self.btn_rec.setText("● 重新录麦克风（20 秒）")

    def _toggle_record(self) -> None:
        if self._recorder is not None:
            self._stop_record()
            return
        if getattr(self, "_sysrec", None) is not None:
            self._stop_sys_record()
            return
        try:
            from PyQt5.QtMultimedia import (QAudioEncoderSettings, QAudioRecorder,
                                            QMultimedia)
            rec = QAudioRecorder(self)
            s = QAudioEncoderSettings()
            s.setCodec("audio/pcm")
            s.setSampleRate(24000)
            s.setChannelCount(1)
            s.setQuality(QMultimedia.HighQuality)
            rec.setEncodingSettings(s)
            rec.setContainerFormat("audio/x-wav")
            out = voice_lib_dir() / f"rec_{time.strftime('%Y%m%d_%H%M%S')}.wav"
            rec.setOutputLocation(QUrl.fromLocalFile(str(out)))
            rec.record()
            self._recorder = rec
            self._rec_out = out
            self._rec_sec = 0
            self._rec_timer.start()
            self.btn_rec.setText("■ 停止录音")
            self.btn_sys.setEnabled(False)
            self.rec_label.setText("录音中 0 秒…")
        except Exception as e:
            self._recorder = None
            QMessageBox.warning(
                self, "录音不可用",
                f"本机录音设备打开失败（{type(e).__name__}）。\n"
                "请改用手机录一段，再点「选择文件」导入。")

    def _rec_tick(self) -> None:
        self._rec_sec += 1
        self.rec_label.setText(f"录音中 {self._rec_sec} 秒…（建议 15~25 秒）")
        if self._rec_sec >= 20:
            self._stop_record()

    def _stop_record(self) -> None:
        self._rec_timer.stop()
        self.btn_rec.setText("● 开始麦克风录音（20 秒）")
        try:
            self._recorder.stop()
        except Exception:
            pass
        self._recorder = None
        self.btn_sys.setEnabled(True)
        out = getattr(self, "_rec_out", None)
        if out and Path(out).exists() and Path(out).stat().st_size > 2048:
            self._set_audio(str(out))
            self._auto_transcribe(str(out), self._rec_sec)
        else:
            self.rec_label.setText("录音失败，请改用手机录音后导入")

    def _manual_asr(self) -> None:
        if not (self.audio_path and Path(self.audio_path).exists()):
            QMessageBox.information(self, "还没有样本", "先录一段或选一个音频文件")
            return
        self._auto_transcribe(self.audio_path, 0)

    def _auto_transcribe(self, path: str, secs: float = 0) -> None:
        """录完自动识别文字填进朗读稿：ref_text 必须和音频逐字对应，
        手打逐字稿不现实，对不上会导致克隆语速失真。"""
        try:
            self.rec_label.setText("正在识别录音内容…")
            t = Task(transcribe, path)
            self._asr_task = t
            t.ok.connect(lambda txt: self._on_asr_ok(txt, path, secs))
            t.fail.connect(lambda _m: self._on_asr_fail(path, secs))
            t.start()
        except Exception:
            pass

    def _on_asr_ok(self, text: str, path: str, secs: float) -> None:
        if text:
            self.ref_text.setPlainText(text)
            tip = self._check_sample_fit(path, secs)
            self.rec_label.setText(f"已识别 {len(text)} 字　{tip}")
        else:
            self._on_asr_fail(path, secs)

    def _on_asr_fail(self, path: str, secs: float) -> None:
        tip = self._check_sample_fit(path, secs)
        self.rec_label.setText(f"识别失败，请手动填写朗读稿　{tip}")

    def _check_sample_fit(self, path: str, secs: float) -> str:
        """检查录音时长和朗读稿字数是否匹配（不匹配克隆出来语速会失真）"""
        try:
            text = self.ref_text.toPlainText().strip()
            n = len([c for c in text if not c.isspace()])
            if n == 0 or secs <= 0:
                return ""
            rate = n / secs
            if rate > 6.5:
                return (f"⚠ {n} 字配 {secs:.0f} 秒（{rate:.1f} 字/秒）——稿子太长或录得太短，"
                        "克隆出来会明显偏快。建议重录到 20 秒左右，或把稿子删短。")
            if rate < 2.0:
                return (f"⚠ {n} 字配 {secs:.0f} 秒（{rate:.1f} 字/秒）——录得太长或稿子太短，"
                        "克隆出来会偏慢。建议把稿子补全或缩短录音。")
            return f"✓ {n} 字配 {secs:.0f} 秒（{rate:.1f} 字/秒），匹配良好"
        except Exception:
            return ""

    # ---- 桌面音频（回环）录制 ----
    def _toggle_sys_record(self) -> None:
        if getattr(self, "_sysrec", None) is not None:
            self._stop_sys_record()
            return
        if self._recorder is not None:
            self._stop_record()
        out = voice_lib_dir() / f"sys_{time.strftime('%Y%m%d_%H%M%S')}.wav"
        r = SysAudioRecorder(str(out), parent=self)
        r.done.connect(self._on_sys_done)
        r.tick.connect(self._on_sys_tick)
        self._sysrec = r
        self._sys_out = out
        self._sys_sec = 0
        self.btn_sys.setText("■ 停止录制")
        self.btn_rec.setEnabled(False)
        self.rec_label.setText("录制中 0 秒…（先播放要录的声音）")
        r.start()

    def _on_sys_tick(self, sec: int) -> None:
        self._sys_sec = sec
        self.rec_label.setText(f"录制中 {sec} 秒…（建议 15~25 秒）")

    def _on_sys_done(self, ok: bool, msg: str) -> None:
        self._sysrec = None
        self.btn_sys.setText("● 开始本地音频录音（20 秒）")
        self.btn_rec.setEnabled(True)
        if ok and Path(msg).exists() and Path(msg).stat().st_size > 2048:
            self._set_audio(msg)
            self._auto_transcribe(msg, getattr(self, "_sys_sec", 0))
        else:
            self.rec_label.setText(f"录制失败：{msg}")

    def _stop_sys_record(self) -> None:
        r = getattr(self, "_sysrec", None)
        if r is not None:
            r.stop()

    def _play_ref(self) -> None:
        if not self.audio_path or not Path(self.audio_path).exists():
            return
        self._preview.stop()
        self._preview.setMedia(QMediaContent(
            QUrl.fromLocalFile(str(Path(self.audio_path).resolve()))))
        self._preview.play()

    # ------------------------------------------------------------ 克隆
    def _do_clone(self) -> None:
        if self._task and self._task.isRunning():
            return
        if not self.audio_path or not Path(self.audio_path).exists():
            QMessageBox.information(self, "还没有样本", "先录一段或选一个音频文件")
            return
        name = self.name_edit.text().strip() or f"我的音色 {time.strftime('%m%d%H%M')}"
        pid = self.provider_combo.currentData()
        ref = self.ref_text.toPlainText().strip()

        self.btn_clone.setEnabled(False)
        self.btn_clone.setText("上传中，请稍等…")
        self.status.setText("正在把样本上传到服务商并生成音色，通常 10~40 秒…")

        t = Task(enroll, pid, self.audio_path, name, ref)
        self._task = t
        t.ok.connect(self._on_clone_ok)
        t.fail.connect(self._on_clone_fail)
        t.start()

    def _on_clone_ok(self, entry: dict) -> None:
        self.btn_clone.setEnabled(True)
        self.btn_clone.setText("开始克隆")
        add_voice(entry)
        self.status.setText(f"✅ 已生成音色「{entry['name']}」，现在可以在配音页选它了")
        self.name_edit.clear()
        self.refresh_list()
        self.voices_changed.emit("clone:" + str(entry["id"]))

    def _on_clone_fail(self, msg: str) -> None:
        self.btn_clone.setEnabled(True)
        self.btn_clone.setText("开始克隆")
        self.status.setText("❌ 克隆失败")
        QMessageBox.warning(self, "克隆失败", msg.split("\n")[0])

    # ------------------------------------------------------------ 音色库
    def refresh_list(self) -> None:
        short = {"siliconflow": "硅基流动", "fishaudio": "Fish Audio",
                 "minimax": "MiniMax", "gptsovits": "GPT-SoVITS", "custom": "自定义"}
        self.voice_list.clear()
        for v in list_voices():
            prov = short.get(v.get("provider"), v.get("provider") or "")
            it = QListWidgetItem()
            it.setData(Qt.UserRole, v["id"])
            it.setToolTip(f"{prov} · {v.get('created', '')}")
            card = QWidget()
            cv = QVBoxLayout(card)
            cv.setContentsMargins(9, 6, 9, 6)
            cv.setSpacing(1)
            name = QLabel(f"★  {v['name']}")
            name.setObjectName("voiceName")
            sub = W.hint(f"{prov} · {v.get('created', '')}")
            cv.addWidget(name)
            cv.addWidget(sub)
            it.setSizeHint(card.sizeHint())
            self.voice_list.addItem(it)
            self.voice_list.setItemWidget(it, card)
        if self.voice_list.count() == 0:
            it = QListWidgetItem("还没有克隆音色，按左边三步做一个吧")
            it.setFlags(Qt.NoItemFlags)
            it.setTextAlignment(Qt.AlignCenter)
            self.voice_list.addItem(it)

    def _cur_voice_id(self) -> str | None:
        it = self.voice_list.currentItem()
        if not it:
            return None
        return it.data(Qt.UserRole)

    def _try_voice(self) -> None:
        vid = self._cur_voice_id()
        if not vid:
            return
        self.btn_try.setEnabled(False)
        self.btn_try.setText("生成中…")
        t = Task(synth_clone, "这是我的克隆音色试听，听起来像不像我？", vid)
        self._try_task = t

        def ok(p):
            self.btn_try.setEnabled(True)
            self.btn_try.setText("试听")
            self._preview.stop()
            self._preview.setMedia(QMediaContent(QUrl.fromLocalFile(str(Path(p).resolve()))))
            self._preview.play()

        def fail(m):
            self.btn_try.setEnabled(True)
            self.btn_try.setText("试听")
            QMessageBox.warning(self, "试听失败", m.split("\n")[0])

        t.ok.connect(ok)
        t.fail.connect(fail)
        t.start()

    def _del_voice(self) -> None:
        vid = self._cur_voice_id()
        if not vid:
            return
        if QMessageBox.question(self, "确认删除", "删除后这个音色就不能用了，确定？") \
                != QMessageBox.Yes:
            return
        remove_voice(vid)
        self.refresh_list()
        self.voices_changed.emit("")
