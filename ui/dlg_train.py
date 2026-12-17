# -*- coding: utf-8 -*-
"""精细训练对话框：选素材 → 填名字 → 训练 → 自动出现在音色列表

背后调用 realtime_vc/vc_train.py（Seed-VC few-shot 微调）。
为什么不是 RVC：RVC 训练依赖 fairseq，在 Windows + Python 3.11 上装不上。
Seed-VC 自带微调，同一套环境、同一个模型架构，训完直接就能实时用。
"""
from __future__ import annotations

import json
from pathlib import Path

from PyQt5.QtCore import QProcess, QProcessEnvironment, Qt, pyqtSignal
from PyQt5.QtWidgets import (QAbstractItemView, QDialog, QFileDialog,
                             QCheckBox, QFormLayout, QHBoxLayout, QLabel, QLineEdit,
                             QListWidget, QListWidgetItem, QMessageBox,
                             QPlainTextEdit, QProgressBar, QPushButton,
                             QSpinBox, QVBoxLayout)

from core.config import app_dir, audio_dir
from ui.widgets import muted as _muted

# Windows 下不弹黑窗
try:
    from ui.page_realtime import CREATE_NO_WINDOW
except Exception:                                    # pragma: no cover
    CREATE_NO_WINDOW = 0x08000000


class TrainDialog(QDialog):
    """训练完成时发 trained(str) 信号，带上模型名"""

    trained = pyqtSignal(str)

    def __init__(self, engine: Path, parent=None):
        super().__init__(parent)
        self.engine = Path(engine)
        self.proc: QProcess | None = None
        self.model_name = ""
        self.autostart = False
        self._files: list[tuple[Path, float]] = []
        # 素材库：单独一个文件夹，录音都往这里存
        self.mat_dir = app_dir() / "素材库"

        self.setWindowTitle("精细训练 · 用你自己的声音训一个专属音色")
        self.setMinimumWidth(680)
        self.setMinimumHeight(520)

        root = QVBoxLayout(self)
        root.setSpacing(10)

        tip = QLabel(
            "素材要求：<b>10~15 分钟</b>单人干净人声，不能有背景音乐和第二个人。<br>"
            "低于 10 分钟训出来一定糊——这是硬门槛，不是调参能救的。<br>"
            "素材可以是 mp3/wav/m4a，程序会自动降噪、按停顿切分、电平归一。")
        tip.setWordWrap(True)
        root.addWidget(tip)

        rec_row = QHBoxLayout()
        rec_row.addStretch(1)
        self.btn_rec_mic = QPushButton("🎤 录音（麦克风）")
        self.btn_rec_mic.setToolTip("用麦克风录，适合自己念稿子当素材")
        self.btn_rec_mic.clicked.connect(lambda: self._record("mic"))
        self.btn_rec_pc = QPushButton("🔊 录音（本地）")
        self.btn_rec_pc.setToolTip(
            "录电脑正在播放的声音。\n"
            "需要把系统输出切到 CABLE Input，再从 CABLE Output 录。")
        self.btn_rec_pc.clicked.connect(lambda: self._record("pc"))
        rec_row.addWidget(self.btn_rec_mic)
        rec_row.addWidget(self.btn_rec_pc)
        root.addLayout(rec_row)

        form = QFormLayout()
        form.setSpacing(8)

        row = QHBoxLayout()
        self.ed_src = QLineEdit()
        self.ed_src.setPlaceholderText("选择放素材的文件夹")
        # 默认指向播放器存音频的地方，用户不用自己翻
        try:
            self.mat_dir.mkdir(parents=True, exist_ok=True)
            self.ed_src.setText(str(self.mat_dir))
        except Exception:
            pass
        btn = QPushButton("浏览…")
        btn.clicked.connect(self._pick_src)
        self.btn_refresh = QPushButton("刷新")
        self.btn_refresh.setToolTip("重新扫描目录（刚录好的音频不会自动出现）")
        self.btn_refresh.clicked.connect(self._scan)
        row.addWidget(self.ed_src, 1)
        row.addWidget(btn)
        row.addWidget(self.btn_refresh)
        form.addRow(_muted("素材文件夹"), row)

        self.lab_scan = QLabel("")
        self.lab_scan.setWordWrap(True)
        form.addRow(_muted(""), self.lab_scan)
        self.ed_src.textChanged.connect(self._scan)

        pick_row = QHBoxLayout()
        pick_row.addWidget(_muted("勾选素材"))
        self.btn_all = QPushButton("全选")
        self.btn_all.clicked.connect(lambda: self._check_all(True))
        self.btn_none = QPushButton("全不选")
        self.btn_none.clicked.connect(lambda: self._check_all(False))
        self.btn_probe = QPushButton("检测音色一致性")
        self.btn_probe.setToolTip(
            "用说话人识别模型逐个算音色指纹，\n"
            "把和多数人不像的文件标出来——避免把几个人的声音混在一起训。")
        self.btn_probe.clicked.connect(self._probe)
        pick_row.addWidget(self.btn_all)
        pick_row.addWidget(self.btn_none)
        pick_row.addWidget(self.btn_probe)
        pick_row.addStretch(1)
        form.addRow(_muted(""), pick_row)

        self.lst = QListWidget()
        self.lst.setSelectionMode(QAbstractItemView.NoSelection)
        self.lst.setMinimumHeight(120)
        self.lst.itemChanged.connect(lambda _i: self._update_sel())
        form.addRow(_muted(""), self.lst)

        self.ed_name = QLineEdit()
        self.ed_name.setPlaceholderText("比如 liudehua（只能是字母数字汉字）")
        form.addRow(_muted("模型名"), self.ed_name)

        self.ck_autostart = QCheckBox("训完立即变声（自动切到新音色并启动）")
        self.ck_autostart.setChecked(True)
        form.addRow(_muted("完成后"), self.ck_autostart)

        self.sp_steps = QSpinBox()
        self.sp_steps.setRange(200, 6000)
        self.sp_steps.setSingleStep(100)
        self.sp_steps.setValue(1500)
        self.sp_steps.setSuffix(" 步")
        self.sp_steps.setToolTip(
            "1000 步约 7 分钟。素材多可以加到 2000~3000，"
            "但超过 3000 容易过拟合（声音变僵）。")
        form.addRow(_muted("训练步数"), self.sp_steps)
        root.addLayout(form)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self.bar.setTextVisible(True)
        root.addWidget(self.bar)

        self.log = QPlainTextEdit()
        self.log.setReadOnly(True)
        self.log.setMinimumHeight(200)
        self.log.setStyleSheet("font-family: Consolas, monospace; font-size: 12px;")
        root.addWidget(self.log, 1)

        bottom = QHBoxLayout()
        bottom.addStretch(1)
        self.btn_start = QPushButton("开始训练")
        self.btn_start.setDefault(True)
        self.btn_start.clicked.connect(self._start)
        self.btn_close = QPushButton("关闭")
        self.btn_close.clicked.connect(self.reject)
        bottom.addWidget(self.btn_start)
        bottom.addWidget(self.btn_close)
        root.addLayout(bottom)
        self._scan()

    # ------------------------------------------------------------ 交互
    def _pick_src(self) -> None:
        d = QFileDialog.getExistingDirectory(self, "选择素材文件夹")
        if d:
            self.ed_src.setText(d)

    def _scan(self) -> None:
        """扫描目录，把每个音频列出来让人勾选（只按时长算够不够是错的：
        不同人的音频混在一起训出来是四不像）"""
        d = Path(self.ed_src.text().strip() or ".")
        # 刷新时记住之前勾了哪些（按路径），新出现的默认勾上
        keep = {str(f) for f in self._selected()} if self.lst.count() else set()
        self.lst.blockSignals(True)
        self.lst.clear()
        self._files = []
        if not d.is_dir():
            self.lst.blockSignals(False)
            self.lab_scan.setText("⚠ 这个目录不存在")
            self.lab_scan.setStyleSheet("color:#d9534f;")
            return
        exts = (".wav", ".mp3", ".m4a", ".flac", ".ogg")
        files = sorted(p for p in d.rglob("*") if p.suffix.lower() in exts)
        for f in files:
            dur = 0.0
            try:
                import soundfile as sf
                dur = float(sf.info(str(f)).duration)
            except Exception:
                pass
            self._files.append((f, dur))
            it = QListWidgetItem(f"{f.name}    {dur:6.1f}s")
            it.setFlags(it.flags() | Qt.ItemIsUserCheckable)
            it.setCheckState(Qt.Checked if (not keep or str(f) in keep)
                             else Qt.Unchecked)
            it.setData(Qt.UserRole, str(f))
            self.lst.addItem(it)
        self.lst.blockSignals(False)
        self._update_sel()

    def _check_all(self, on: bool) -> None:
        self.lst.blockSignals(True)
        for i in range(self.lst.count()):
            self.lst.item(i).setCheckState(Qt.Checked if on else Qt.Unchecked)
        self.lst.blockSignals(False)
        self._update_sel()

    def _selected(self) -> list[Path]:
        out = []
        for i in range(self.lst.count()):
            it = self.lst.item(i)
            if it.checkState() == Qt.Checked:
                out.append(Path(it.data(Qt.UserRole)))
        return out

    def _update_sel(self) -> None:
        sel = set(self._selected())
        total = sum(d for f, d in self._files if f in sel)
        mins = total / 60
        if not sel:
            self.lab_scan.setText("⚠ 一个都没勾选")
            self.lab_scan.setStyleSheet("color:#d9534f;")
            return
        head = f"已勾选 {len(sel)}/{len(self._files)} 个，共 {mins:.1f} 分钟"
        if mins >= 10:
            self.lab_scan.setText(f"{head} —— 时长够了（还要确认是同一个人）")
            self.lab_scan.setStyleSheet("color:#3c9d4a;")
        else:
            self.lab_scan.setText(
                f"{head} —— 建议再补 {10 - mins:.1f} 分钟，否则训出来会糊")
            self.lab_scan.setStyleSheet("color:#c9822a;")

    def _probe(self) -> None:
        """调 realtime_vc 的说话人识别，把和多数人不像的文件标出来"""
        files = self._selected()
        if len(files) < 2:
            QMessageBox.information(self, "至少两个文件", "至少要勾 2 个文件才能比对")
            return
        py = self.engine / ".venv" / "Scripts" / "python.exe"
        script = self.engine / "check_speakers.py"
        if not py.is_file() or not script.is_file():
            QMessageBox.warning(self, "检测不可用",
                                f"没找到：\n{script}\n\n跳过这步，人工确认是否同一个人。")
            return
        self.btn_probe.setEnabled(False)
        self._say("正在比对音色，请稍候…")
        p = QProcess(self)
        p.setProgram(str(py))
        p.setArguments(["-u", str(script), "--files", ";".join(str(f) for f in files)])
        p.setWorkingDirectory(str(self.engine))
        p.setProcessChannelMode(QProcess.SeparateChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert("PYTHONUTF8", "1")
        env.insert("PYTHONIOENCODING", "utf-8")
        p.setProcessEnvironment(env)
        try:
            p.setCreateProcessArgumentsModifier(
                lambda a: setattr(a, "flags", a.flags | CREATE_NO_WINDOW))
        except Exception:
            pass
        p.finished.connect(lambda c, _s: self._probe_done(p, c))
        self._probe_proc = p
        p.start()

    def _probe_done(self, p: QProcess, code: int) -> None:
        self.btn_probe.setEnabled(True)
        raw = bytes(p.readAllStandardOutput()).decode("utf-8", "replace")
        try:
            res = json.loads(raw.strip().splitlines()[-1])
        except Exception:
            self._say("检测失败，输出：")
            self._say(raw[-400:])
            return
        bad = set(res.get("outliers") or [])
        sims = res.get("sims") or {}
        self._say("—" * 40)
        for i in range(self.lst.count()):
            it = self.lst.item(i)
            path = it.data(Qt.UserRole)
            name = Path(path).name
            v = sims.get(path)
            if path in bad:
                it.setCheckState(Qt.Unchecked)
                it.setText(f"{name}  ⚠ 和多数人不像（相似度 {v}）→ 已取消勾选")
            elif v is not None:
                it.setText(f"{name}  相似度 {v}")
        if bad:
            self._say(f"⚠ 有 {len(bad)} 个文件不像同一个人，已自动取消勾选。")
            self._say("如果它们确实是同一个人（只是录音环境不同），可以手动勾回来。")
        else:
            self._say("✅ 勾选的文件音色一致，可以开始训练。")

    def _record(self, kind: str) -> None:
        """开录音窗口，录完直接进素材库并勾上"""
        from ui.dlg_rec import RecDialog
        dlg = RecDialog(self.mat_dir, kind, self)
        dlg.recorded.connect(self._on_recorded)
        dlg.exec_()

    def _on_recorded(self, path: str) -> None:
        # 切到素材库并刷新
        self.ed_src.setText(str(self.mat_dir))
        self._scan()
        # 新文件默认没勾（因为保留了旧的勾选），这里显式勾上
        for i in range(self.lst.count()):
            it = self.lst.item(i)
            if it.data(Qt.UserRole) == path:
                it.setCheckState(Qt.Checked)
                self.lst.scrollToItem(it)
                break
        self._update_sel()
        self._say(f"已加入素材库：{Path(path).name}")

    def _say(self, s: str) -> None:
        self.log.appendPlainText(s)
        self.log.verticalScrollBar().setValue(
            self.log.verticalScrollBar().maximum())

    def _start(self) -> None:
        picked = self._selected()
        name = self.ed_name.text().strip()
        if not picked:
            QMessageBox.information(self, "先选素材", "请勾选要训练的音频文件")
            return

        # 防呆 1：素材不能就在 datasets/<模型名>/ 里
        # 训练会先清空输出目录，等于把自己的输入删掉（踩过一次，丢了 136 段）
        import re as _re
        safe = _re.sub(r"[^\w\u4e00-\u9fa5-]+", "_", name).strip("_") or "model"
        ds_dir = (self.engine / "datasets" / safe).resolve()
        for f in picked:
            try:
                f.resolve().relative_to(ds_dir)
            except ValueError:
                continue
            QMessageBox.warning(
                self, "素材和输出目录是同一个",
                f"你选的素材就在：\n{ds_dir}\n\n"
                "训练开始时会先清空这个目录，等于把自己的输入删掉。\n\n"
                "请换个模型名，或者把素材复制到别的文件夹。")
            return

        # 防呆 2：同名模型已存在
        if (self.engine / "seed_vc" / "runs" / safe).exists():
            r = QMessageBox.question(
                self, "同名模型已存在",
                f"「{safe}」已经训练过，继续会覆盖它。\n确定要重新训练吗？",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                return

        src = ";".join(str(f) for f in picked)
        if not name:
            QMessageBox.information(self, "先起名", "给这个音色起个名字")
            return
        py = self.engine / ".venv" / "Scripts" / "python.exe"
        script = self.engine / "vc_train.py"
        if not py.is_file() or not script.is_file():
            QMessageBox.warning(
                self, "找不到训练程序",
                f"没找到：\n{py}\n{script}\n\n"
                "请在「实时变声」页右上角确认引擎目录设置正确。")
            return

        self.model_name = name
        self.btn_start.setEnabled(False)
        self.bar.setValue(0)
        self.log.clear()
        self._say(f"素材：{len(picked)} 个文件")
        self._say(f"模型：{name}  步数：{self.sp_steps.value()}")
        self._say("—" * 40)

        p = QProcess(self)
        p.setProgram(str(py))
        p.setArguments(["-u", str(script), "--src", src, "--name", name,
                        "--steps", str(self.sp_steps.value())])
        p.setWorkingDirectory(str(self.engine))
        p.setProcessChannelMode(QProcess.SeparateChannels)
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
        p.finished.connect(self._on_done)
        self.proc = p
        p.start()

    # ------------------------------------------------------------ 进程输出
    def _on_out(self) -> None:
        if self.proc is None:
            return
        raw = bytes(self.proc.readAllStandardOutput()).decode(
            "utf-8", "replace")
        for line in raw.splitlines():
            line = line.strip()
            if not line:
                continue
            if line.startswith("{"):
                try:
                    ev = json.loads(line)
                except Exception:
                    self._say(line)
                    continue
                self._handle(ev)
            else:
                self._say(line)

    def _handle(self, ev: dict) -> None:
        kind = ev.get("event")
        if kind == "prepared":
            mins = float(ev.get("seconds", 0)) / 60
            self._say(f"训练集就绪：{ev.get('chunks')} 段 / {mins:.1f} 分钟")
            if mins < 10:
                self._say(f"⚠ 素材只有 {mins:.1f} 分钟，低于 10 分钟，"
                          "训出来大概率还是不够像。")
        elif kind == "progress":
            step = int(ev.get("step", 0))
            total = max(1, int(ev.get("total", 1)))
            self.bar.setValue(int(step / total * 100))
            loss = ev.get("loss")
            extra = f"  loss {float(loss):.3f}" if loss is not None else ""
            if step % 50 == 0 or step == total:
                self._say(f"第 {step}/{total} 步{extra}")
        elif kind == "done":
            self.bar.setValue(100)
            self._say("—" * 40)
            self._say(f"✅ 训练完成：{ev.get('name')}")
            self._say(f"模型：{ev.get('model')}")
            self.autostart = bool(self.ck_autostart.isChecked())
            self.trained.emit(str(ev.get("name") or self.model_name))
        elif kind == "error":
            self._say(f"❌ {ev.get('message')}")

    def _on_err(self) -> None:
        if self.proc is None:
            return
        txt = bytes(self.proc.readAllStandardError()).decode(
            "utf-8", "replace").strip()
        if txt:
            for line in txt.splitlines()[-6:]:
                self._say(line)

    def _on_done(self, code: int, _status) -> None:
        self.btn_start.setEnabled(True)
        if code != 0:
            self._say(f"进程退出码 {code}，训练没有正常结束。")
        self.proc = None

    def closeEvent(self, e) -> None:
        if self.proc is not None and self.proc.state() == QProcess.Running:
            r = QMessageBox.question(
                self, "训练还在跑", "训练还没结束，确定关闭吗？（训练会被中断）",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                e.ignore()
                return
            self.proc.kill()
            self.proc.waitForFinished(2000)
        e.accept()
