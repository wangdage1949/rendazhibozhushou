# -*- coding: utf-8 -*-
"""AI 文案页：选模型 → 填 Key（旁边一键去官网申请）→ 对话生成文案 / 多人对话 / PPT"""
from __future__ import annotations

import html
import shutil
import webbrowser
from pathlib import Path

from PyQt5.QtCore import Qt, QTimer, pyqtSignal
from PyQt5.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog,
                             QHBoxLayout, QLabel, QLineEdit, QListWidget,
                             QListWidgetItem, QMessageBox, QPlainTextEdit,
                             QTextBrowser, QVBoxLayout, QWidget)

from core import history, llm
from core.attachments import FILTER, Attachment, extract
from core.config import CFG
from core.prompts import ANSWER_LENGTHS, COPY_SKILL, DIALOGUE_SKILL
from core.worker import StreamTask, Task
from ui import theme
from ui import widgets as W

SCENES_COPY = [
    ("直播开场", "帮我写一段直播开场白，30 秒左右，要有钩子、要能让人留下来，直接给成品，不要解释。"),
    ("产品讲解", "帮我写一段产品讲解话术，突出卖点和使用场景，200 字以内，口语化，可以直接念。"),
    ("互动留人", "帮我写 5 句互动话术，用来在直播间冷场时拉互动、留人，每句不超过 30 字。"),
    ("憋单催单", "帮我写一段憋单催单话术，制造紧迫感，但不能虚假承诺，150 字以内。"),
    ("下播预告", "帮我写一段下播预告，说明下一场的时间和福利，100 字以内。"),
    ("循环口播", "帮我写一段可以反复循环播放的口播文案，200 字左右，每轮结尾要能自然接回开头。"),
]

SCENES_DIALOGUE = [
    ("比特币抗量子", "写一段两个人讨论「比特币能不能抗住量子计算」的对话，"
                     "要有具体数据、有来有回、结尾给结论，大约 5000 字。"),
    ("AI 取代主播", "写一段两个人讨论「AI 会不会取代真人主播」的对话，观点要有冲突，大约 1500 字。"),
    ("价格战", "写一段两个人讨论「直播带货该不该打价格战」的对话，大约 1200 字。"),
    ("新品值不值", "写一段两个人讨论「这款新品到底值不值得买」的对话，"
                   "一个想买一个劝退，要有具体理由，大约 1000 字。"),
]

class PageAI(QWidget):
    text_ready = pyqtSignal(str)          # 送到配音页
    dialogue_ready = pyqtSignal(str)      # 送到多人对话页

    def __init__(self, parent=None):
        super().__init__(parent)
        self.blocks: list[list[str]] = []
        self.attachments: list[Attachment] = []
        self.task: StreamTask | None = None
        self.ppt_path: Path | None = None
        self._target = 0        # 用户要求的字数（0 = 没要求）
        self._round = 0         # 已续写轮数
        self._stall = 0         # 连续无进展轮数
        self._last_len = 0      # 上一轮结束时的字数
        self._gen = 0           # 任务代号：旧任务的信号一律丢弃
        self._keep: list = []   # 保住 QThread 引用，被回收会直接崩程序
        self._meta: dict = {}   # 流式元信息（finish_reason）
        self.conv = history.new_conv()   # 当前对话（自动落盘）
        self._render_timer = QTimer(self)
        self._render_timer.setSingleShot(True)
        self._render_timer.setInterval(90)
        self._render_timer.timeout.connect(self._render)
        self._dirty = False
        self._build()
        self._load_state()
        self._restore_last()

    # ------------------------------------------------------------ 界面
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(14, 14, 14, 14)
        root.setSpacing(7)

        # ---------- 模型 ----------
        top = W.group(f"① 选择模型（国内 + 国际，共 {llm.MODEL_COUNT} 个可选）")
        tv = QVBoxLayout(top)
        tv.setSpacing(8)

        r1 = QHBoxLayout()
        r1.addWidget(W.muted("地区"))
        self.region_combo = QComboBox()
        self.region_combo.addItem("全部", "")
        for k, v in llm.REGION_LABELS.items():
            self.region_combo.addItem(v, k)
        self.region_combo.setFixedWidth(92)
        r1.addWidget(self.region_combo)

        r1.addWidget(W.muted("服务商"))
        self.provider_combo = QComboBox()
        r1.addWidget(self.provider_combo, 3)

        r1.addWidget(W.muted("模型"))
        self.model_combo = QComboBox()
        self.model_combo.setEditable(True)
        self.model_combo.setInsertPolicy(QComboBox.NoInsert)
        r1.addWidget(self.model_combo, 3)
        self.btn_models = W.button("刷新", "ghost",
                                   "向服务商拉取当前可用的模型列表（模型下线时用这个）")
        self.btn_models.setFixedWidth(58)
        r1.addWidget(self.btn_models)
        tv.addLayout(r1)

        r2 = QHBoxLayout()
        r2.addWidget(W.muted("API Key"))
        self.key_edit = QLineEdit()
        self.key_edit.setEchoMode(QLineEdit.Password)
        self.key_edit.setPlaceholderText("粘贴这个服务商的 API Key，会自动保存")
        r2.addWidget(self.key_edit, 1)
        self.btn_apply = W.button("去申请 Key ↗", "ghost", "打开该服务商的官网申请页")
        self.btn_test = W.button("测试连接")
        r2.addWidget(self.btn_apply)
        r2.addWidget(self.btn_test)
        tv.addLayout(r2)

        self.note_label = W.hint("")
        tv.addWidget(self.note_label)
        root.addWidget(top)

        # ---------- 技能 + 附件 ----------
        sk = W.group("② 技能与附件")
        sv = QVBoxLayout(sk)
        sv.setSpacing(7)

        r3 = QHBoxLayout()
        r3.addWidget(W.muted("技能"))
        self.skill_combo = QComboBox()
        self.skill_combo.addItem("通用文案（单人口播）", "copy")
        self.skill_combo.addItem("多人对话脚本（2~8 个角色对谈）", "dialogue")
        self.skill_combo.setMinimumWidth(230)
        r3.addWidget(self.skill_combo)

        self.ans_combo = QComboBox()
        self.ans_combo.addItem("回答详细（推荐）", "long")
        self.ans_combo.addItem("回答正常", "normal")
        self.ans_combo.addItem("回答简短", "short")
        self.ans_combo.setFixedWidth(140)
        self.ans_combo.setToolTip("B 每次回答写多长")
        r3.addWidget(self.ans_combo)
        self.long_chk = QCheckBox("长文模式（写 5000 字以上）")
        self.long_chk.setToolTip("开启后放宽输出长度上限，模型会写得更长")
        r3.addWidget(self.long_chk)
        self.ppt_chk = QCheckBox("同时生成配套 PPT")
        r3.addWidget(self.ppt_chk)
        r3.addStretch(1)
        sv.addLayout(r3)

        r4 = QHBoxLayout()
        self.btn_attach = W.button("＋ 添加附件", "ghost",
                                   "支持 txt / md / docx / pdf / pptx / xlsx")
        r4.addWidget(self.btn_attach)
        self.attach_list = QListWidget()
        self.attach_list.setFixedHeight(46)
        self.attach_list.setObjectName("attachList")
        r4.addWidget(self.attach_list, 1)
        self.btn_attach_del = W.button("移除", "ghost")
        r4.addWidget(self.btn_attach_del)
        sv.addLayout(r4)
        root.addWidget(sk)

        # ---------- 场景 ----------
        self.scene_row = QHBoxLayout()
        self.scene_row.addWidget(W.muted("快捷场景"))
        self._scene_buttons: list[QWidget] = []
        root.addLayout(self.scene_row)

        # ---------- 对话区 ----------
        self.browser = QTextBrowser()
        self.browser.setOpenExternalLinks(True)
        self.browser.setMinimumHeight(150)
        root.addWidget(self.browser, 1)

        # ---------- PPT 结果条 ----------
        self.ppt_bar = QWidget()
        pb = QHBoxLayout(self.ppt_bar)
        pb.setContentsMargins(10, 6, 10, 6)
        self.ppt_bar.setObjectName("pptBar")
        self.ppt_label = QLabel("PPT 已生成")
        self.ppt_label.setObjectName("pptLabel")
        pb.addWidget(self.ppt_label, 1)
        self.btn_ppt_open = W.button("打开", "ghost")
        self.btn_ppt_dir = W.button("打开文件夹", "ghost")
        self.btn_ppt_save = W.button("下载到…", "primary")
        pb.addWidget(self.btn_ppt_open)
        pb.addWidget(self.btn_ppt_dir)
        pb.addWidget(self.btn_ppt_save)
        self.ppt_bar.setVisible(False)
        root.addWidget(self.ppt_bar)

        # ---------- 输入 ----------
        self.input = QPlainTextEdit()
        self.input.setFixedHeight(74)
        self.input.setPlaceholderText(
            "说人话就行，比如：写一段卖保温杯的直播文案 / 写一个比特币抗量子的多人对话 5000 字，配个 PPT。"
            "回车发送，Shift+回车换行。")
        root.addWidget(self.input)

        bot = QHBoxLayout()
        self.btn_send = W.button("发送", "primary")
        self.btn_send.setFixedWidth(92)
        self.btn_stop = W.button("停止", "danger")
        self.btn_stop.setEnabled(False)
        self.btn_ppt = W.button("生成 PPT", "ghost")
        self.btn_history = W.button("历史", "ghost", "查看/恢复之前的对话")
        self.btn_copy = W.button("复制", "ghost")
        self.btn_clear = W.button("清空", "ghost")
        self.btn_to_tts = W.button("送到配音页 →", "ghost")
        self.btn_to_dlg = W.button("送到多人对话 →", "ghost")
        bot.addWidget(self.btn_send)
        bot.addWidget(self.btn_stop)
        bot.addWidget(self.btn_ppt)
        bot.addStretch(1)
        bot.addWidget(self.btn_history)
        bot.addWidget(self.btn_copy)
        bot.addWidget(self.btn_clear)
        bot.addWidget(self.btn_to_tts)
        bot.addWidget(self.btn_to_dlg)
        root.addLayout(bot)

        # ---------- 事件 ----------
        self.region_combo.currentIndexChanged.connect(lambda _: self._fill_providers())
        self.provider_combo.currentIndexChanged.connect(self._on_provider)
        self.model_combo.currentTextChanged.connect(self._on_model)
        self.btn_models.clicked.connect(self._refresh_models)
        self.key_edit.editingFinished.connect(self._save_key)
        self.btn_apply.clicked.connect(self._open_apply)
        self.btn_test.clicked.connect(self._test)
        self.skill_combo.currentIndexChanged.connect(self._on_skill)
        self.ans_combo.currentIndexChanged.connect(self._on_answer_len)
        self.btn_attach.clicked.connect(self._add_attachment)
        self.btn_attach_del.clicked.connect(self._del_attachment)
        self.btn_send.clicked.connect(lambda: self._send())
        self.btn_stop.clicked.connect(self._stop)
        self.btn_copy.clicked.connect(self._copy)
        self.btn_history.clicked.connect(self._open_history)
        self.btn_clear.clicked.connect(self._clear)
        self.btn_to_tts.clicked.connect(self._to_tts)
        self.btn_to_dlg.clicked.connect(self._to_dialogue)
        self.btn_ppt.clicked.connect(self._make_ppt)
        self.btn_ppt_open.clicked.connect(self._open_ppt)
        self.btn_ppt_dir.clicked.connect(self._open_ppt_dir)
        self.btn_ppt_save.clicked.connect(self._save_ppt)
        self.input.installEventFilter(self)

    def eventFilter(self, obj, ev):
        from PyQt5.QtCore import QEvent
        if obj is self.input and ev.type() == QEvent.KeyPress:
            if ev.key() in (Qt.Key_Return, Qt.Key_Enter) and not (ev.modifiers() & Qt.ShiftModifier):
                self._send()
                return True
        return super().eventFilter(obj, ev)

    # ------------------------------------------------------------ 状态
    def _load_state(self) -> None:
        pid = CFG.get("llm.provider", "deepseek")
        self.region_combo.setCurrentIndex(0)
        self._fill_providers(select=pid)
        idx = self.skill_combo.findData(CFG.get("llm.skill", "copy"))
        self.skill_combo.setCurrentIndex(max(0, idx))
        j = self.ans_combo.findData(CFG.get("llm.answer_len", "long"))
        self.ans_combo.setCurrentIndex(max(0, j))
        self._on_skill()
        self._refresh_attach()
        self._render(force=True)

    def _fill_providers(self, select: str | None = None) -> None:
        region = self.region_combo.currentData() or None
        want = select or self.provider_combo.currentData() or CFG.get("llm.provider")
        self.provider_combo.blockSignals(True)
        self.provider_combo.clear()
        last = None
        for p in llm.providers_by_region(region):
            if last is not None and p["region"] != last:
                self.provider_combo.insertSeparator(self.provider_combo.count())
            self.provider_combo.addItem(llm.provider_label(p), p["id"])
            last = p["region"]
        i = self.provider_combo.findData(want)
        self.provider_combo.setCurrentIndex(i if i >= 0 else 0)
        self.provider_combo.blockSignals(False)
        self._on_provider()

    def _on_provider(self, *_a) -> None:
        pid = self.provider_combo.currentData()
        if not pid:
            return
        p = llm.PROVIDER_MAP.get(pid, {})
        saved = CFG.get(f"llm.models.{pid}") or []
        models = [m for m in (saved or p.get("models", [])) if m]
        self.model_combo.blockSignals(True)
        self.model_combo.clear()
        self.model_combo.addItems(models)
        self.model_combo.setCurrentText(CFG.get(f"llm.model.{pid}") or (models or [""])[0])
        self.model_combo.blockSignals(False)

        self.key_edit.blockSignals(True)
        self.key_edit.setText(llm.get_key(pid))
        self.key_edit.blockSignals(False)
        self.key_edit.setPlaceholderText(
            "该服务商免 Key，可直接用" if pid in ("ollama", "lmstudio", "custom")
            else "粘贴这个服务商的 API Key，会自动保存")

        url = llm.key_url(pid)
        self.btn_apply.setEnabled(bool(url))
        self.btn_apply.setText("去申请 Key ↗" if url else "无需申请")
        note = p.get("note", "")
        parts = [note] if note else []
        if url:
            parts.append(f"申请地址：{url}")
        self.note_label.setText(" ｜ ".join(parts))
        CFG.set("llm.provider", pid)

    def _on_model(self, text: str) -> None:
        pid = self.provider_combo.currentData()
        if pid and text.strip():
            # 只按服务商分别记，别再写全局 llm.model：
            # 全局键会被写成字符串，把 llm.model.<pid> 的字典结构顶掉，
            # 第二次切模型就抛 TypeError 直接崩程序。
            CFG.set(f"llm.model.{pid}", text.strip())

    def _refresh_models(self) -> None:
        pid = self.provider_combo.currentData()
        if not pid:
            return
        self._save_key()
        self.btn_models.setEnabled(False)
        self.btn_models.setText("…")
        t = Task(llm.list_models, pid)
        self._hold(t)

        def ok(models):
            self.btn_models.setEnabled(True)
            self.btn_models.setText("刷新")
            if not models:
                QMessageBox.information(self, "没有模型", "服务商返回了空列表")
                return
            CFG.set(f"llm.models.{pid}", models)
            cur = self.model_combo.currentText().strip()
            self.model_combo.blockSignals(True)
            self.model_combo.clear()
            self.model_combo.addItems(models)
            self.model_combo.setCurrentText(cur if cur in models else models[0])
            self.model_combo.blockSignals(False)
            CFG.set(f"llm.model.{pid}", self.model_combo.currentText())
            QMessageBox.information(
                self, "已更新",
                f"拉到 {len(models)} 个模型，已更新下拉列表。\n"
                f"当前选中：{self.model_combo.currentText()}")

        def fail(m):
            self.btn_models.setEnabled(True)
            self.btn_models.setText("刷新")
            QMessageBox.warning(self, "拉取失败",
                                m.split("\n")[0] + "\n\n有的服务商不支持 /models 接口，手动填模型名即可。")

        t.ok.connect(ok)
        t.fail.connect(fail)
        t.start()

    def _save_key(self) -> None:
        pid = self.provider_combo.currentData()
        if pid:
            CFG.set(f"llm.keys.{pid}", self.key_edit.text().strip())

    def _open_apply(self) -> None:
        url = llm.key_url(self.provider_combo.currentData())
        if url:
            webbrowser.open(url)

    def _test(self) -> None:
        self._save_key()
        pid = self.provider_combo.currentData()
        model = self.model_combo.currentText().strip()
        if not pid or not model:
            QMessageBox.information(self, "提示", "先选好服务商和模型")
            return
        self.btn_test.setEnabled(False)
        self.btn_test.setText("测试中…")
        t = Task(llm.ping, pid, model)
        self._hold(t)

        def ok(r):
            self.btn_test.setEnabled(True)
            self.btn_test.setText("测试连接")
            QMessageBox.information(self, "连接成功", f"模型回复：{r}")

        def fail(m):
            self.btn_test.setEnabled(True)
            self.btn_test.setText("测试连接")
            QMessageBox.warning(self, "连接失败", m.split("\n")[0])

        t.ok.connect(ok)
        t.fail.connect(fail)
        t.start()

    # ------------------------------------------------------------ 技能
    def _on_skill(self, *_a) -> None:
        skill = self.skill_combo.currentData()
        CFG.set("llm.skill", skill)
        for b in self._scene_buttons:
            b.setParent(None)
            b.deleteLater()
        self._scene_buttons.clear()
        # 清掉上一次加的占位弹簧
        while self.scene_row.count() > 1 and self.scene_row.itemAt(
                self.scene_row.count() - 1).spacerItem():
            self.scene_row.takeAt(self.scene_row.count() - 1)
        scenes = SCENES_DIALOGUE if skill == "dialogue" else SCENES_COPY
        for name, prompt in scenes:
            b = W.button(name, "ghost")
            b.clicked.connect(lambda _c=False, p=prompt: self._use_scene(p))
            self.scene_row.addWidget(b)
            self._scene_buttons.append(b)
        self.scene_row.addStretch(1)
        self.ans_combo.setVisible(skill == "dialogue")
        self.btn_to_dlg.setVisible(skill == "dialogue")
        self.btn_to_tts.setVisible(skill != "dialogue")
        self.btn_ppt.setText("生成配套 PPT" if skill == "dialogue" else "生成 PPT")

    def _on_answer_len(self, *_a) -> None:
        CFG.set("llm.answer_len", self.ans_combo.currentData())

    def use_dialogue_skill(self) -> None:
        i = self.skill_combo.findData("dialogue")
        self.skill_combo.setCurrentIndex(i)
        self.input.setFocus()

    # ------------------------------------------------------------ 附件
    def _add_attachment(self) -> None:
        paths, _ = QFileDialog.getOpenFileNames(self, "选择附件", "", FILTER)
        if not paths:
            return
        for p in paths:
            ok, text, info = extract(p)
            if not ok:
                QMessageBox.warning(self, "附件读取失败", f"{Path(p).name}\n{info}")
                continue
            self.attachments.append(Attachment(p, text, info))
        self._refresh_attach()

    def _del_attachment(self) -> None:
        row = self.attach_list.currentRow()
        if 0 <= row < len(self.attachments):
            self.attachments.pop(row)
            self._refresh_attach()

    def _refresh_attach(self) -> None:
        self.attach_list.clear()
        for a in self.attachments:
            it = QListWidgetItem(f"📎 {a.name}    {a.info}")
            it.setToolTip(a.path)
            self.attach_list.addItem(it)
        if not self.attachments:
            it = QListWidgetItem("没有附件。可上传 txt / docx / pdf / pptx / xlsx，让模型基于你的资料写")
            it.setFlags(Qt.NoItemFlags)
            self.attach_list.addItem(it)

    # ------------------------------------------------------------ 对话
    def _use_scene(self, prompt: str) -> None:
        self.input.setPlainText(prompt)
        if "5000" in prompt or "3000" in prompt:
            self.long_chk.setChecked(True)
        self._send()

    def _system_prompt(self) -> str:
        if self.skill_combo.currentData() == "dialogue":
            base = DIALOGUE_SKILL + ANSWER_LENGTHS.get(
                self.ans_combo.currentData() or "long", "")
        else:
            base = CFG.get("llm.system") or COPY_SKILL
        tgt = getattr(self, "_target", 0)
        if tgt:
            base += (f"\n\n【本次任务 · 字数硬指标】这篇正文要写到 {tgt} 字左右。"
                     f"写不满就继续往下深挖，不要提前收尾，"
                     f"也不要写任何关于篇幅的说明。")
        elif self.long_chk.isChecked():
            base += ("\n\n【本次任务】内容要写够长度，宁长勿短，"
                     "目标 4000~6000 字，写满再结束，不要提前收尾。")
        return base

    def _send(self, text: str | None = None) -> None:
        if self.task and self.task.isRunning():
            # 上一轮还在生成（多半是长文续写），用户又点了发送：
            # 先干净地停掉，别让两个任务抢同一个 blocks
            self._cancel_task()
        msg = (text if text is not None else self.input.toPlainText()).strip()
        if not msg and not self.attachments:
            return
        self._save_key()
        pid = self.provider_combo.currentData()
        model = self.model_combo.currentText().strip()
        if not pid or not model:
            QMessageBox.information(self, "提示", "先选好服务商和模型")
            return
        # 发送前就拦住没填 Key 的情况，别等生成了才报错
        if not llm.get_key(pid) and pid not in ("ollama", "lmstudio", "custom"):
            url = llm.key_url(pid)
            name = (llm.PROVIDER_MAP.get(pid) or {}).get("name") or pid
            r = QMessageBox.question(
                self, "还没填 API Key",
                f"当前服务商「{name}」还没填 API Key，不填调不通。\n\n"
                f"要去官网申请吗？拿到后粘到上面的输入框，会自动保存。"
                + (f"\n\n申请地址：{url}" if url else ""),
                QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
            if r == QMessageBox.Yes and url:
                webbrowser.open(url)
            self.key_edit.setFocus()
            return

        self.input.clear()
        # 记住这次的需求，送到配音页后直接拿它当音频文件名
        CFG.set("llm.last_prompt", msg)
        display = msg or "（请看附件）"
        self.blocks.append(["user", display])
        self.blocks.append(["assistant", ""])
        self._render(force=True)
        self._persist()

        content = msg
        if self.attachments:
            content = "\n\n".join(a.as_prompt() for a in self.attachments)
            content += "\n\n【我的要求】\n" + (msg or "请基于上面的资料帮我写。")

        # 先识别字数、先勾长文，再生成 system prompt —— 顺序反了提示词就丢目标
        self._target = self._detect_target(msg)
        self._round = 0
        self._stall = 0
        self._last_len = 0
        if self._target >= 1200 and not self.long_chk.isChecked():
            self.long_chk.setChecked(True)

        messages = [{"role": "system", "content": self._system_prompt()}]
        for role, text_ in self.blocks[-13:-1]:
            if text_.strip() and text_ != "（请看附件）":
                messages.append({"role": role, "content": text_})
        if messages and messages[-1]["role"] == "user":
            messages[-1]["content"] = content
        else:
            messages.append({"role": "user", "content": content})

        self.btn_send.setEnabled(False)
        self.btn_send.setText("生成中…")
        self.btn_stop.setEnabled(True)
        self.ppt_chk.setEnabled(False)
        self.ppt_bar.setVisible(False)

        self._start_stream(messages)

    # ------------------------------------------------------------ 流式
    def _start_stream(self, messages: list[dict]) -> None:
        pid = self.provider_combo.currentData()
        model = self.model_combo.currentText().strip()
        # 输出上限跟着目标字数走：中文 1 字约 1.5~2 token，给足余量
        tgt = getattr(self, "_target", 0)
        if tgt:
            max_tokens = min(8000, max(2048, int(tgt * 2.2) + 600))
        elif self.long_chk.isChecked():
            max_tokens = 8000
        else:
            max_tokens = None
        meta: dict = {}
        self._meta = meta

        def run(emit, should_stop):
            return llm.chat_stream(pid, model, messages, emit,
                                   max_tokens=max_tokens,
                                   should_stop=should_stop, meta=meta)

        # 任务代号：切会话/清空后，旧任务的回调一律作废
        self._gen = getattr(self, "_gen", 0) + 1
        gen = self._gen

        t = StreamTask(run)
        self.task = t
        # ★ 必须保住引用：QThread 被 Python 回收时线程还在跑，Qt 会直接 abort
        #   （0xc0000409 / Qt5Core，界面一闪就没，日志里什么都留不下）
        keep = getattr(self, "_keep", None)
        if keep is None:
            keep = self._keep = []
        keep.append(t)
        t.finished.connect(lambda: keep.remove(t) if t in keep else None)

        t.delta.connect(lambda piece, g=gen: self._on_delta(piece, g))
        t.done.connect(lambda text, g=gen: self._on_done(text, g))
        t.fail.connect(lambda msg, g=gen: self._on_fail(msg, g))
        t.start()

    def _cancel_task(self, wait_ms: int = 1500) -> None:
        """停掉正在跑的任务，并让它的回调失效"""
        self._gen = getattr(self, "_gen", 0) + 1
        t = self.task
        if t is not None and t.isRunning():
            try:
                t.stop()
                t.wait(wait_ms)
            except Exception:
                pass

    def _hold(self, t):
        """保住 QThread 的引用。

        QThread 对象被 Python 回收时如果底层线程还在跑，Qt 会直接 abort
        （异常码 0xc0000409，界面一闪就没，连 crash.log 都来不及写）。
        """
        self._keep.append(t)
        t.finished.connect(lambda: self._keep.remove(t) if t in self._keep else None)
        return t

    @staticmethod
    def _detect_target(text: str) -> int:
        """从需求里抠出目标字数。

        必须认全这几种说法，否则「要 8000 字只给 1500 字」：
          8000字 / 8千字 / 1.5万字 / 八千字 / 一千五百字 / 千字左右
        """
        import re
        t = text.replace("，", ",").replace("　", " ")

        # ① 阿拉伯数字 + 万/千
        m = re.search(r"(\d+(?:\.\d+)?)\s*万\s*字", t)
        if m:
            return int(float(m.group(1)) * 10000)
        m = re.search(r"(\d+(?:\.\d+)?)\s*千\s*字", t)
        if m:
            return int(float(m.group(1)) * 1000)
        # ② 阿拉伯数字 + 字（至少三位，避免「2 人」之类误判）
        m = re.search(r"(\d{3,6})\s*字", t)
        if m:
            return int(m.group(1))
        # ③ 中文数字 + 万/千/百/字
        m = re.search(r"([零〇一二三四五六七八九十百千万两]{1,8})\s*字", t)
        if m:
            n = PageAI._cn_to_int(m.group(1))
            if n:
                return n
        return 0

    # 中文数字表
    _CN_DIGIT = {"零": 0, "〇": 0, "一": 1, "二": 2, "两": 2, "三": 3, "四": 4,
                 "五": 5, "六": 6, "七": 7, "八": 8, "九": 9}
    _CN_UNIT = {"十": 10, "百": 100, "千": 1000}

    @staticmethod
    def _cn_to_int(s: str) -> int:
        """中文数字转整数：八千→8000、一千五百→1500、一万五千→15000、千→1000"""
        total = section = num = 0
        for ch in s:
            if ch in PageAI._CN_DIGIT:
                num = PageAI._CN_DIGIT[ch]
            elif ch in PageAI._CN_UNIT:
                section += (num or 1) * PageAI._CN_UNIT[ch]
                num = 0
            elif ch == "万":
                total += (section + num or 1) * 10000
                section = num = 0
            else:
                return 0
        return total + section + num

    @staticmethod
    def _char_count(text: str) -> int:
        """统计正文字数：去掉空白和角色标记，保留标点（接近 Word 口径）"""
        import re
        return len(re.sub(r"[\s【】\[\]]", "", text or ""))

    @classmethod
    def _strip_meta_tail(cls, text: str) -> str:
        """剪掉末尾的「（注意：以上约1500字，因篇幅限制…）」这类废话"""
        import re
        if not text or len(text) < 60:
            return text
        pat = re.compile(
            r"以上(?:的)?(?:对话|内容|文案|台词|文字|全文)?[^\n]{0,14}?\d+\s*字"
            r"|因篇幅|篇幅限制|受篇幅|无法达到|字数不足|如需更长"
            r"|建议分(?:多个|几个)?话题|（完）|\(完\)|本文到此|到此结束"
            r"|可以继续(?:扩展|展开|补充)")
        start = int(len(text) * 0.65)
        hit = pat.search(text[start:])
        if not hit:
            return text
        cut = start + hit.start()
        nl = text.rfind("\n", 0, cut)
        if nl > len(text) * 0.5:
            cut = nl          # 整行删掉，别留半句
        out = text[:cut].rstrip()
        return out if len(out) > len(text) * 0.5 else text

    def _continue_round(self) -> None:
        """字数不够 → 让它接着写，直到接近目标字数"""
        cur = self._last_answer()
        target = self._target
        got = self._char_count(cur)
        need = max(0, target - got)
        tail = cur[-260:].replace("\n", " ")
        fmt = ("，并继续保持【A】/【B】的角色格式"
               if self.skill_combo.currentData() == "dialogue" else "")
        # 这一轮要求写多少：不够多要，够多了也别狮子大开口
        ask = min(3000, max(1500, need))
        instr = (
            f"【续写任务 · 不是新任务】\n"
            f"你上面最后写到：「…{tail}」\n\n"
            f"现在正文只有 {got} 字，目标是 {target} 字，**还差 {need} 字**。\n\n"
            f"硬性要求：\n"
            f"1. 直接从最后那句之后接着往下写，不要重开、不要重复开头；\n"
            f"2. 换新角度、新例子、新数据，**不要重复已经说过的观点**；\n"
            f"3. 前面用过的数字保持不变，不许改口；\n"
            f"4. **不许写任何收尾或篇幅说明**：不写「以上就是」「总结一下」"
            f"「因篇幅限制」「以上约多少字」「建议分多个话题」，这一轮不要结束；\n"
            f"5. 这一轮至少再写 {ask} 字，把字数补足{fmt}。"
        )
        msgs = [{"role": "system", "content": self._system_prompt()}]
        for role, txt in self.blocks:
            if txt.strip():
                msgs.append({"role": role, "content": txt})
        msgs.append({"role": "user", "content": instr})

        self.btn_send.setText(f"续写中…（第 {self._round} 轮 · 已有 {got} 字）")
        self._start_stream(msgs)

    def _on_delta(self, piece: str, gen: int = 0) -> None:
        if gen and gen != self._gen:
            return                       # 旧任务的残留输出，丢掉
        if not self.blocks:
            return
        self.blocks[-1][1] += piece
        self._dirty = True
        if not self._render_timer.isActive():
            self._render_timer.start()

    def _on_done(self, full: str, gen: int = 0) -> None:
        if gen and gen != self._gen:
            return                       # 已经被新任务取代，别去改新会话的内容
        answer = self._last_answer()

        # ① 先把「以上约1500字，因篇幅限制…」这类废话剪掉，不然续写会接在它后面
        cleaned = self._strip_meta_tail(answer)
        if cleaned != answer and self.blocks:
            self.blocks[-1][1] = cleaned
            answer = cleaned

        # ② 按正文字数判断够不够（不含空白和角色标记）
        target = getattr(self, "_target", 0)
        cur = self._char_count(answer)
        prev = getattr(self, "_last_len", 0)
        grew = cur - prev
        self._last_len = cur
        # 连续两轮都没有实质进展才算写不动了，单轮卡一下还能再试
        self._stall = 0 if grew > 40 else getattr(self, "_stall", 0) + 1

        if (target and cur < target * 0.92 and getattr(self, "_round", 0) < 24
                and self._stall < 2):
            self._round = getattr(self, "_round", 0) + 1
            self._continue_round()
            return

        self.btn_send.setEnabled(True)
        self.btn_send.setText("发送")
        self.btn_stop.setEnabled(False)
        self.ppt_chk.setEnabled(True)
        # 用「界面上实际收到的内容」判断，别用返回值：
        # 流式过程中断时返回值可能是空的，但内容已经吐出来一半了，不能覆盖掉
        if not self._last_answer().strip() and self.blocks:
            self.blocks[-1][1] = "（模型没有返回内容，换个模型或检查额度）"
        self._render(force=True)
        self._persist()
        # 字数没达标时在标题栏提示，让用户知道是模型写不动了
        if target and cur < target * 0.92:
            self.btn_send.setText(f"发送（只写到 {cur}/{target} 字）")
            QTimer.singleShot(3000, lambda: self.btn_send.setText("发送"))
        if self.ppt_chk.isChecked() and self._last_answer():
            self._make_ppt()

    def _on_fail(self, msg: str, gen: int = 0) -> None:
        if gen and gen != self._gen:
            return
        self.btn_send.setEnabled(True)
        self.btn_send.setText("发送")
        self._round = 0
        self._stall = 0
        self.btn_stop.setEnabled(False)
        self.ppt_chk.setEnabled(True)
        if self.blocks:
            self.blocks[-1][1] = "⚠ " + msg.split("\n")[0]
        self._render(force=True)
        self._persist()

    def _stop(self) -> None:
        if self.task and self.task.isRunning():
            self.task.stop()
            self._gen += 1            # 让这次的回调失效，别回来改界面
            self.btn_stop.setEnabled(False)
            self.btn_send.setEnabled(True)
            self.btn_send.setText("发送")
            self._round = 0
            self._stall = 0
            self.ppt_chk.setEnabled(True)

    # ------------------------------------------------------------ 历史
    def _persist(self) -> None:
        if not self.blocks:
            return
        self.conv["blocks"] = [list(b) for b in self.blocks]
        self.conv["skill"] = self.skill_combo.currentData()
        self.conv["provider"] = self.provider_combo.currentData() or ""
        self.conv["model"] = self.model_combo.currentText().strip()
        history.save(self.conv)

    def _restore_last(self) -> None:
        conv = history.latest()
        if not conv or not conv.get("blocks"):
            return
        self.conv = conv
        self.blocks = [list(b) for b in conv["blocks"]]
        if self.blocks and self.blocks[-1][0] == "assistant" and not self.blocks[-1][1].strip():
            self.blocks.pop()
        self._render(force=True)

    def _open_history(self) -> None:
        from ui.dlg_history import HistoryDialog
        self._persist()
        dlg = HistoryDialog(self)
        if dlg.exec_() != dlg.Accepted or not dlg.picked:
            return
        conv = dlg.picked
        self.conv = conv
        self.blocks = [list(b) for b in conv.get("blocks", [])]
        if self.blocks and self.blocks[-1][0] == "assistant" and not self.blocks[-1][1].strip():
            self.blocks.pop()
        self._render(force=True)
        self.ppt_bar.setVisible(False)
        self.btn_history.setText("已恢复")
        QTimer.singleShot(1500, lambda: self.btn_history.setText("历史"))

    def _copy(self) -> None:
        txt = self._last_answer()
        if txt:
            QApplication.clipboard().setText(txt)
            self.btn_copy.setText("已复制")
            QTimer.singleShot(1200, lambda: self.btn_copy.setText("复制"))

    def _clear(self) -> None:
        # 正在生成/续写时清空，必须先把任务停掉，否则旧任务的输出会写进新会话，
        # 更糟的是任务对象被回收时线程还在跑，Qt 会直接把程序打掉
        self._cancel_task()
        self._persist()          # 先把当前这条存下来
        self.conv = history.new_conv()
        self.blocks.clear()
        self.attachments.clear()
        self._refresh_attach()
        self.ppt_bar.setVisible(False)
        self._round = 0
        self._stall = 0
        self._last_len = 0
        self.btn_send.setEnabled(True)
        self.btn_send.setText("发送")
        self.btn_stop.setEnabled(False)
        self._render(force=True)

    def _last_answer(self) -> str:
        for role, content in reversed(self.blocks):
            if role == "assistant" and content.strip():
                return content
        return ""

    def _to_tts(self) -> None:
        txt = self._last_answer()
        if not txt:
            QMessageBox.information(self, "还没有文案", "先让模型生成一段文案")
            return
        self.text_ready.emit(txt)

    def _to_dialogue(self) -> None:
        txt = self._last_answer()
        if not txt:
            QMessageBox.information(self, "还没有文案", "先让模型生成一段对话")
            return
        self.dialogue_ready.emit(txt)

    # ------------------------------------------------------------ PPT
    def _make_ppt(self) -> None:
        src = self._last_answer()
        if not src:
            QMessageBox.information(self, "还没有内容", "先生成文案或对话，再生成 PPT")
            return
        pid = self.provider_combo.currentData()
        model = self.model_combo.currentText().strip()
        if not pid or not model:
            QMessageBox.information(self, "提示", "先选好服务商和模型")
            return
        self.btn_ppt.setEnabled(False)
        self.btn_ppt.setText("PPT 排版中…")
        self.ppt_bar.setVisible(False)

        from core.pptx_builder import make_ppt
        t = Task(make_ppt, pid, model, src)
        self._hold(t)

        def ok(result):
            path, outline = result
            self.btn_ppt.setEnabled(True)
            self.btn_ppt.setText("生成配套 PPT" if self.skill_combo.currentData() == "dialogue"
                                 else "生成 PPT")
            self.ppt_path = Path(path)
            n = len(outline.get("slides", []))
            self.ppt_label.setText(f"PPT 已生成：{self.ppt_path.name}　（{n} 页）")
            self.ppt_bar.setVisible(True)

        def fail(m):
            self.btn_ppt.setEnabled(True)
            self.btn_ppt.setText("生成 PPT")
            QMessageBox.warning(self, "PPT 生成失败",
                                m.split("\n")[0] + "\n\n换个模型再试一次（建议用 DeepSeek / GPT-4o）")

        t.ok.connect(ok)
        t.fail.connect(fail)
        t.start()

    def _open_ppt(self) -> None:
        if self.ppt_path and self.ppt_path.exists():
            import os
            os.startfile(str(self.ppt_path))

    def _open_ppt_dir(self) -> None:
        if self.ppt_path and self.ppt_path.exists():
            import os
            os.startfile(str(self.ppt_path.parent))

    def _save_ppt(self) -> None:
        if not (self.ppt_path and self.ppt_path.exists()):
            return
        dst, _ = QFileDialog.getSaveFileName(
            self, "下载 PPT", self.ppt_path.name, "PowerPoint 文件 (*.pptx)")
        if not dst:
            return
        try:
            shutil.copy2(self.ppt_path, dst)
            QMessageBox.information(self, "已下载", dst)
        except Exception as e:
            QMessageBox.warning(self, "保存失败", str(e))

    # ------------------------------------------------------------ 渲染
    def _render(self, force: bool = False) -> None:
        if not force and not self._dirty:
            return
        self._dirty = False
        if not self.blocks:
            m, tx = theme.c("muted"), theme.c("text")
            lines = [
                "写单人口播 → 点「送到配音页」，选个声音就能循环播",
                "写多人对话 → 点「送到多人对话」，每个角色一种声音自动对谈",
                "勾「同时生成配套 PPT」→ 文案写完自动排版成 PPT，可直接下载",
            ]
            body = "".join(
                f"<div style='color:{m};font-size:13px;line-height:2.1;'>· {x}</div>"
                for x in lines)
            self.browser.setHtml(
                f"<div style='padding:26px 24px'>"
                f"<div style='color:{tx};font-size:15px;font-weight:600;"
                f"margin-bottom:14px'>选好模型，就能开始写了</div>{body}</div>")
            return

        out = [f"<div style='padding:6px 10px;line-height:1.92;font-size:13px'>"]
        for role, text in self.blocks:
            esc = html.escape(text).replace("\n", "<br>")
            if role == "user":
                out.append(
                    f"<div style='margin:14px 0 8px 0'>"
                    f"<span style='color:{theme.c('accent')};font-weight:600;"
                    f"font-size:12px;letter-spacing:1px'>你</span>"
                    f"<div style='color:{theme.c('dim')};margin-top:5px'>{esc}</div></div>")
            else:
                body = esc if esc else (
                    f"<span style='color:{theme.c('muted')}'>正在思考…</span>")
                out.append(
                    f"<div style='margin:12px 0 16px 0'>"
                    f"<span style='color:{theme.c('ok')};font-weight:600;"
                    f"font-size:12px;letter-spacing:1px'>AI</span>"
                    f"<div style='color:{theme.c('text')};margin-top:5px'>{body}</div></div>")
        out.append("</div>")
        self.browser.setHtml("".join(out))
        sb = self.browser.verticalScrollBar()
        sb.setValue(sb.maximum())

    def on_theme_changed(self) -> None:
        self._render(force=True)
