# -*- coding: utf-8 -*-
"""设置页：模型密钥（每家都带一键申请入口）、克隆服务、代理、提示词"""
from __future__ import annotations

import os
import webbrowser

from PyQt5.QtCore import Qt, pyqtSignal
from PyQt5.QtWidgets import (QApplication, QCheckBox, QComboBox, QFileDialog,
                             QHBoxLayout,
                             QLabel, QLineEdit, QMessageBox, QPlainTextEdit,
                             QPushButton, QScrollArea, QSpinBox, QTableWidget,
                             QTableWidgetItem, QVBoxLayout, QWidget)

from core import license, llm, proxy
from core.config import CFG, DEFAULT_SYSTEM_PROMPT, audio_dir, config_path, data_dir
from ui import widgets as W


class PageSettings(QWidget):
    theme_changed = pyqtSignal(str)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._loading = True
        self._build()
        self._load()
        self._loading = False

    # ------------------------------------------------------------ 界面
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        inner = QWidget()
        iv = QVBoxLayout(inner)
        iv.setContentsMargins(14, 14, 14, 14)
        iv.setSpacing(12)

        # ---------- 外观 ----------
        g0 = W.group("外观")
        z0 = QHBoxLayout(g0)
        z0.setSpacing(10)
        z0.addWidget(W.muted("主题"))
        self.theme_combo = QComboBox()
        self.theme_combo.addItem("深色（夜间）", "dark")
        self.theme_combo.addItem("浅色（白天）", "light")
        self.theme_combo.setFixedWidth(180)
        z0.addWidget(self.theme_combo)
        z0.addWidget(W.hint("切换后立刻生效，自动记住；直播时用深色，白天或投屏用浅色"))
        z0.addStretch(1)
        self.theme_combo.currentIndexChanged.connect(self._on_theme)
        iv.addWidget(g0)

        # ---------- 模型密钥 ----------
        g1 = W.group(f"模型密钥（{len(llm.PROVIDERS)} 家服务商 · {llm.MODEL_COUNT} 个模型）")
        z1 = QVBoxLayout(g1)
        z1.setSpacing(8)
        z1.addWidget(W.muted(
            "在「申请入口」点一下就能跳到官网申请 Key，申请完把 Key 粘贴到右边那格。"
            "国内模型（DeepSeek、通义、Kimi 等）直连可用；国际模型（OpenAI、Claude、Gemini 等）"
            "需要下面填代理。"))

        self.table = QTableWidget(len(llm.PROVIDERS), 4)
        self.table.setHorizontalHeaderLabels(["服务商", "接口地址（可改）", "API Key", "申请入口"])
        self.table.verticalHeader().setVisible(False)
        self.table.setAlternatingRowColors(True)
        self.table.setShowGrid(False)
        self.table.setWordWrap(False)
        hh = self.table.horizontalHeader()
        hh.setStretchLastSection(False)
        self.table.setColumnWidth(0, 200)
        self.table.setColumnWidth(1, 330)
        self.table.setColumnWidth(2, 300)
        self.table.setColumnWidth(3, 96)
        hh.setSectionResizeMode(0, hh.Fixed)
        hh.setSectionResizeMode(1, hh.Interactive)
        hh.setSectionResizeMode(2, hh.Stretch)
        hh.setSectionResizeMode(3, hh.Fixed)
        self.table.setMinimumHeight(360)

        self._row_of: dict[int, str] = {}
        self._base_edits: dict[str, QLineEdit] = {}
        self._key_edits: dict[str, QLineEdit] = {}
        self.table.verticalHeader().setDefaultSectionSize(36)
        for r, p in enumerate(llm.PROVIDERS):
            it0 = QTableWidgetItem(f"{llm.REGION_LABELS.get(p['region'], '')} · {p['name']}")
            it0.setFlags(it0.flags() & ~Qt.ItemIsEditable)
            self.table.setItem(r, 0, it0)

            # 接口地址：常驻输入框（不用双击，永远能看见字）
            ed_base = QLineEdit(p.get("base", ""))
            ed_base.setPlaceholderText("留空用默认")
            ed_base.setStyleSheet("QLineEdit{border:none;background:transparent;}")
            ed_base.editingFinished.connect(
                lambda pid=p["id"], w=ed_base: CFG.set(f"llm.base_urls.{pid}", w.text().strip()))
            self.table.setCellWidget(r, 1, ed_base)
            self._base_edits[p["id"]] = ed_base

            # API Key：常驻输入框
            ed_key = QLineEdit("")
            ed_key.setPlaceholderText("粘贴 API Key")
            ed_key.setStyleSheet("QLineEdit{border:none;background:transparent;}")
            ed_key.editingFinished.connect(
                lambda pid=p["id"], w=ed_key: CFG.set(f"llm.keys.{pid}", w.text().strip()))
            self.table.setCellWidget(r, 2, ed_key)
            self._key_edits[p["id"]] = ed_key

            url = p.get("key_url", "")
            btn = QPushButton("打开申请页" if url else "无需申请")
            btn.setEnabled(bool(url))
            btn.setCursor(Qt.PointingHandCursor)
            btn.setObjectName("tiny")
            if url:
                btn.clicked.connect(lambda _c=False, u=url: webbrowser.open(u))
            self.table.setCellWidget(r, 3, btn)
            self._row_of[r] = p["id"]

        z1.addWidget(self.table)
        iv.addWidget(g1)

        # ---------- 克隆服务 ----------
        g2 = W.group("声音克隆服务密钥")
        z2 = QVBoxLayout(g2)
        z2.setSpacing(8)
        self.sf_key = self._kv(z2, "硅基流动 Key（推荐，CosyVoice2 克隆）",
                               "https://cloud.siliconflow.cn/account/ak")
        self.fish_key = self._kv(z2, "Fish Audio Key（相似度更高）",
                                 "https://fish.audio/go-api")
        self.mm_key = self._kv(z2, "MiniMax Key", "https://platform.minimaxi.com/")
        self.mm_group = self._kv(z2, "MiniMax GroupId", "")
        self.gs_url = self._kv(z2, "GPT-SoVITS 服务地址", "", placeholder="http://127.0.0.1:9880")
        self.custom_url = self._kv(z2, "自定义接口地址", "", placeholder="http://127.0.0.1:8000")
        self.custom_key = self._kv(z2, "自定义接口 Key（可空）", "")
        iv.addWidget(g2)

        # ---------- 网络 ----------
        g3 = W.group("网络代理（访问国际模型时选一个就行）")
        z3 = QVBoxLayout(g3)
        z3.setSpacing(8)
        row = QHBoxLayout()
        row.addWidget(W.muted("当前代理"))
        self.proxy_combo = QComboBox()
        for name, url in proxy.PRESETS:
            self.proxy_combo.addItem(name, url)
        self.proxy_combo.addItem("自定义（手动填地址）", "__custom__")
        row.addWidget(self.proxy_combo, 1)
        self.btn_proxy_detect = W.button("自动检测", "ghost",
                                         "读取系统代理并探测本机常用端口")
        self.btn_proxy_test = W.button("测试连通")
        row.addWidget(self.btn_proxy_detect)
        row.addWidget(self.btn_proxy_test)
        z3.addLayout(row)

        self.proxy_custom_row = QWidget()
        row_c = QHBoxLayout(self.proxy_custom_row)
        row_c.setContentsMargins(0, 0, 0, 0)
        row_c.addWidget(W.muted("自定义地址"))
        self.proxy_custom = QLineEdit()
        self.proxy_custom.setPlaceholderText("http://127.0.0.1:7890")
        row_c.addWidget(self.proxy_custom, 1)
        z3.addWidget(self.proxy_custom_row)
        self.proxy_custom_row.setVisible(False)

        self.proxy_status = W.muted("")
        z3.addWidget(self.proxy_status)
        z3.addWidget(W.hint(
            "只有访问国际模型（OpenAI / Claude / Gemini 等）才需要代理，国内模型和语音合成都不需要。"
            "点「自动检测」会自动读取系统代理，并扫描本机正在运行的 Clash / v2ray 等端口。"))
        iv.addWidget(g3)

        # ---------- 授权 ----------
        g3b = W.group("软件授权")
        z3b = QVBoxLayout(g3b)
        z3b.setSpacing(8)
        self.lic_label = W.muted("")
        z3b.addWidget(self.lic_label)
        row_l = QHBoxLayout()
        row_l.addWidget(W.muted("本机机器码"))
        self.mc_edit = QLineEdit(license.machine_code())
        self.mc_edit.setReadOnly(True)
        self.mc_edit.setStyleSheet(
            "font-family:Consolas,monospace;font-size:14px;letter-spacing:1px;")
        row_l.addWidget(self.mc_edit, 1)
        b_mc = W.button("复制")
        b_mc.clicked.connect(self._copy_mc)
        row_l.addWidget(b_mc)
        self.btn_reactivate = W.button("输入授权码 / 续费", "ghost")
        self.btn_reactivate.clicked.connect(self._reactivate)
        row_l.addWidget(self.btn_reactivate)
        z3b.addLayout(row_l)
        z3b.addWidget(W.hint(f"试用 {license.TRIAL_DAYS} 天，到期后需要授权码。"
                             f"购买或续费请联系：{license.CONTACT}"))
        iv.addWidget(g3b)

        # ---------- 通用 ----------
        g4 = W.group("通用设置")
        z4 = QVBoxLayout(g4)
        z4.setSpacing(8)

        r1 = QHBoxLayout()
        r1.addWidget(W.muted("音频保存位置"))
        self.dir_label = QLineEdit()
        self.dir_label.setReadOnly(True)
        r1.addWidget(self.dir_label, 1)
        b1 = W.button("打开")
        b1.clicked.connect(lambda: os.startfile(str(audio_dir())))
        r1.addWidget(b1)
        z4.addLayout(r1)

        r2 = QHBoxLayout()
        self.remember_chk = QCheckBox("记住上次输入的文本")
        z4.addWidget(self.remember_chk)


        r3 = QHBoxLayout()
        r3.addWidget(W.muted("默认音量"))
        self.vol_spin = QSpinBox()
        self.vol_spin.setRange(0, 100)
        self.vol_spin.setSuffix(" %")
        r3.addWidget(self.vol_spin)
        r3.addSpacing(16)
        r3.addWidget(W.muted("生成温度"))
        self.temp_spin = QSpinBox()
        self.temp_spin.setRange(0, 200)
        self.temp_spin.setSuffix(" /100")
        self.temp_spin.setToolTip("越高越发散，写文案建议 70~95")
        r3.addWidget(self.temp_spin)
        r3.addStretch(1)
        z4.addLayout(r3)
        iv.addWidget(g4)

        # ---------- 提示词 ----------
        g5 = W.group("文案助手的系统提示词（决定它写出来的风格）")
        z5 = QVBoxLayout(g5)
        self.sys_edit = QPlainTextEdit()
        self.sys_edit.setMinimumHeight(150)
        z5.addWidget(self.sys_edit)
        rb = QHBoxLayout()
        b_reset = W.button("恢复默认", "ghost")
        b_reset.clicked.connect(lambda: self.sys_edit.setPlainText(DEFAULT_SYSTEM_PROMPT))
        rb.addWidget(b_reset)
        rb.addStretch(1)
        z5.addLayout(rb)
        iv.addWidget(g5)

        # ---------- 关于 ----------
        g6 = W.group("关于")
        z6 = QVBoxLayout(g6)
        from core.config import APP_TITLE, APP_VERSION
        z6.addWidget(W.muted(
            f"{APP_TITLE} v{APP_VERSION}\n"
            f"数据目录：{data_dir()}\n"
            f"配置文件：{config_path()}\n\n"
            "语音合成：微软 Edge 神经网络语音（30 个内置音色，免费）\n"
            "声音克隆：硅基流动 CosyVoice2 / Fish Audio / MiniMax / GPT-SoVITS\n"
            "模型对话：OpenAI 兼容协议，覆盖国内国际 31 家服务商\n\n"
            "所有密钥只保存在你自己电脑的配置文件里，不会上传到任何第三方服务器。"))
        iv.addWidget(g6)

        self.proxy_combo.currentIndexChanged.connect(self._on_proxy_combo)
        self.btn_proxy_detect.clicked.connect(self._detect_proxy)
        self.btn_proxy_test.clicked.connect(self._test_proxy)

        iv.addStretch(1)
        scroll.setWidget(inner)
        root.addWidget(scroll, 1)

        root.addWidget(W.hline())
        bar = QHBoxLayout()
        bar.setContentsMargins(14, 8, 14, 12)
        bar.addStretch(1)
        self.btn_save = W.button("保存全部设置", "primary")
        self.btn_save.setMinimumWidth(140)
        self.btn_save.clicked.connect(self._save_all)
        bar.addWidget(self.btn_save)
        root.addLayout(bar)

    def _kv(self, layout, title: str, url: str, placeholder: str = "") -> QLineEdit:
        row = QHBoxLayout()
        lb = W.muted(title)
        lb.setMinimumWidth(230)
        row.addWidget(lb)
        ed = QLineEdit()
        ed.setEchoMode(QLineEdit.Password)
        if placeholder:
            ed.setPlaceholderText(placeholder)
            ed.setEchoMode(QLineEdit.Normal)
        row.addWidget(ed, 1)
        if url:
            b = W.button("申请 ↗", "ghost")
            b.clicked.connect(lambda _c=False, u=url: webbrowser.open(u))
            row.addWidget(b)
        layout.addLayout(row)
        return ed

    # ------------------------------------------------------------ 读写
    def _load(self) -> None:
        for pid, ed in self._base_edits.items():
            p = llm.PROVIDER_MAP[pid]
            ed.setText(CFG.get(f"llm.base_urls.{pid}") or p.get("base", ""))
        for pid, ed in self._key_edits.items():
            ed.setText(CFG.get(f"llm.keys.{pid}") or "")

        self.sf_key.setText(CFG.get("clone.keys.siliconflow") or "")
        self.fish_key.setText(CFG.get("clone.keys.fishaudio") or "")
        self.mm_key.setText(CFG.get("clone.keys.minimax") or "")
        self.mm_group.setText(CFG.get("clone.minimax_group") or "")
        self.gs_url.setText(CFG.get("clone.base_urls.gptsovits") or "")
        self.custom_url.setText(CFG.get("clone.base_urls.custom") or "")
        self.custom_key.setText(CFG.get("clone.keys.custom") or "")

        i = self.theme_combo.findData(CFG.get("general.theme", "dark"))
        self.theme_combo.blockSignals(True)
        self.theme_combo.setCurrentIndex(max(0, i))
        self.theme_combo.blockSignals(False)

        cur = proxy.normalize(CFG.get("general.proxy") or "")
        idx = self.proxy_combo.findData(cur)
        if idx < 0 and cur:
            idx = self.proxy_combo.findData("__custom__")
            self.proxy_custom.setText(cur)
        self.proxy_combo.blockSignals(True)
        self.proxy_combo.setCurrentIndex(max(0, idx))
        self.proxy_combo.blockSignals(False)
        self.proxy_custom_row.setVisible(self.proxy_combo.currentData() == "__custom__")
        self.proxy_status.setText(f"当前：{proxy.label_of(cur)}" if cur else "当前：直连")
        self._refresh_license()
        self.dir_label.setText(str(audio_dir()))
        self.remember_chk.setChecked(bool(CFG.get("general.remember_text")))
        self.vol_spin.setValue(int(CFG.get("general.volume", 92) or 92))
        self.temp_spin.setValue(int(float(CFG.get("llm.temperature", 0.85)) * 100))
        self.sys_edit.setPlainText(CFG.get("llm.system") or DEFAULT_SYSTEM_PROMPT)

    def _on_theme(self, *_a) -> None:
        mode = self.theme_combo.currentData()
        if self._loading:
            return
        CFG.set("general.theme", mode)
        self.theme_changed.emit(mode)

    def _on_item_changed(self, item: QTableWidgetItem) -> None:
        if self._loading:
            return
        pid = self._row_of.get(item.row())
        if not pid:
            return
        if item.column() == 1:
            CFG.set(f"llm.base_urls.{pid}", item.text().strip())
        elif item.column() == 2:
            CFG.set(f"llm.keys.{pid}", item.text().strip())

    def _save_all(self) -> None:
        CFG.set("clone.keys.siliconflow", self.sf_key.text().strip())
        CFG.set("clone.keys.fishaudio", self.fish_key.text().strip())
        CFG.set("clone.keys.minimax", self.mm_key.text().strip())
        CFG.set("clone.minimax_group", self.mm_group.text().strip())
        CFG.set("clone.base_urls.gptsovits", self.gs_url.text().strip())
        CFG.set("clone.base_urls.custom", self.custom_url.text().strip())
        CFG.set("clone.keys.custom", self.custom_key.text().strip())

        CFG.set("general.proxy", self._current_proxy())
        CFG.set("general.remember_text", self.remember_chk.isChecked())
        CFG.set("general.volume", self.vol_spin.value())
        CFG.set("llm.temperature", self.temp_spin.value() / 100.0)
        CFG.set("llm.system", self.sys_edit.toPlainText())

        # 表格输入框里可能还有未失焦的内容
        for pid, ed in self._base_edits.items():
            CFG.set(f"llm.base_urls.{pid}", ed.text().strip())
        for pid, ed in self._key_edits.items():
            CFG.set(f"llm.keys.{pid}", ed.text().strip())

        CFG.save()
        self.btn_save.setText("已保存 ✓")
        from PyQt5.QtCore import QTimer
        QTimer.singleShot(1400, lambda: self.btn_save.setText("保存全部设置"))

    # ------------------------------------------------------------ 代理
    def _current_proxy(self) -> str:
        data = self.proxy_combo.currentData()
        if data == "__custom__":
            return proxy.normalize(self.proxy_custom.text())
        return proxy.normalize(data or "")

    def _on_proxy_combo(self, *_a) -> None:
        custom = self.proxy_combo.currentData() == "__custom__"
        self.proxy_custom_row.setVisible(custom)
        if not self._loading:
            CFG.set("general.proxy", self._current_proxy())
        self.proxy_status.setText(f"当前：{proxy.label_of(self._current_proxy())}")

    def _detect_proxy(self) -> None:
        self.btn_proxy_detect.setEnabled(False)
        self.btn_proxy_detect.setText("检测中…")
        QApplication.processEvents()
        found = proxy.guess_best()
        self.btn_proxy_detect.setEnabled(True)
        self.btn_proxy_detect.setText("自动检测")
        if not found:
            self.proxy_status.setText("没检测到代理：系统未开代理，本机常用端口也没监听")
            return
        idx = self.proxy_combo.findData(found)
        if idx < 0:
            idx = self.proxy_combo.findData("__custom__")
            self.proxy_custom.setText(found)
        self.proxy_combo.setCurrentIndex(idx)
        CFG.set("general.proxy", found)
        self.proxy_status.setText(f"已选：{proxy.label_of(found)}　（可点「测试连通」验证）")

    def _test_proxy(self) -> None:
        url = self._current_proxy()
        self.btn_proxy_test.setEnabled(False)
        self.btn_proxy_test.setText("测试中…")
        QApplication.processEvents()
        ok, msg = proxy.test(url)
        self.btn_proxy_test.setEnabled(True)
        self.btn_proxy_test.setText("测试连通")
        self.proxy_status.setText(("✅ " if ok else "❌ ") + msg)
        if ok:
            CFG.set("general.proxy", url)

    # ------------------------------------------------------------ 授权
    def _refresh_license(self) -> None:
        st = license.status()
        icon = {"licensed": "✅", "trial": "⏳", "expired": "❌"}.get(st.mode, "")
        self.lic_label.setText(f"{icon} {st.message}")
        self.btn_reactivate.setText(
            "输入授权码 / 续费" if st.mode != "licensed" else "更换授权码")

    def _copy_mc(self) -> None:
        QApplication.clipboard().setText(self.mc_edit.text())
        self.lic_label.setText("机器码已复制，发给客服 " + license.CONTACT)

    def _reactivate(self) -> None:
        from ui.dlg_activate import ActivationDialog
        dlg = ActivationDialog(license.status(), self)
        dlg.exec_()
        self._refresh_license()
