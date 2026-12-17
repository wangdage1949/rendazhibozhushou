# -*- coding: utf-8 -*-
"""授权激活窗口"""
from __future__ import annotations

from PyQt5.QtCore import Qt, QTimer
from PyQt5.QtGui import QFont
from PyQt5.QtWidgets import (QApplication, QDialog, QHBoxLayout, QLabel,
                             QLineEdit, QMessageBox, QPlainTextEdit,
                             QVBoxLayout)

from core import license as L
from ui import widgets as W


class ActivationDialog(QDialog):
    def __init__(self, st: L.Status | None = None, parent=None):
        super().__init__(parent)
        self.st = st or L.status()
        self.setWindowTitle("软件授权 · 仁达直播配音助手")
        self.setMinimumWidth(520)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self._build()
        self._refresh()

    # ------------------------------------------------------------ 界面
    def _build(self) -> None:
        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(12)

        title = QLabel("仁达直播配音助手")
        f = QFont("Microsoft YaHei UI", 15)
        f.setBold(True)
        title.setFont(f)
        root.addWidget(title)

        self.state_label = QLabel("")
        self.state_label.setWordWrap(True)
        self.state_label.setObjectName("muted")
        root.addWidget(self.state_label)

        root.addWidget(W.hline())

        # 机器码
        root.addWidget(W.muted("本机机器码（发给客服换取授权码）"))
        row = QHBoxLayout()
        self.mc_edit = QLineEdit(L.machine_code())
        self.mc_edit.setReadOnly(True)
        self.mc_edit.setStyleSheet(
            "font-family:Consolas,monospace; font-size:15px; letter-spacing:1px;")
        row.addWidget(self.mc_edit, 1)
        b_copy = W.button("复制")
        b_copy.clicked.connect(self._copy_mc)
        row.addWidget(b_copy)
        root.addLayout(row)

        # 授权码（Ed25519 签名后比较长，用多行框整段粘贴）
        root.addWidget(W.muted("授权码（比较长，整段粘贴进来即可）"))
        self.code_edit = QPlainTextEdit()
        self.code_edit.setPlaceholderText(
            "把客服给你的授权码整段粘贴到这里（很长，会自动换行，不用手动改）")
        self.code_edit.setFixedHeight(76)
        self.code_edit.setStyleSheet(
            "font-family:Consolas,monospace; font-size:12px;")
        root.addWidget(self.code_edit)

        self.tip_label = QLabel("")
        self.tip_label.setWordWrap(True)
        self.tip_label.setObjectName("hint")
        root.addWidget(self.tip_label)

        root.addWidget(W.hline())

        # 联系方式
        contact = QLabel(f"购买授权 / 续费请联系：<b>wangdage1949</b>")
        contact.setTextFormat(Qt.RichText)
        root.addWidget(contact)

        # 按钮
        btns = QHBoxLayout()
        btns.addStretch(1)
        self.btn_quit = W.button("退出")
        self.btn_quit.clicked.connect(self.reject)
        self.btn_act = W.button("激活", "primary")
        self.btn_act.setMinimumWidth(110)
        self.btn_act.clicked.connect(self._activate)
        btns.addWidget(self.btn_quit)
        btns.addWidget(self.btn_act)
        root.addLayout(btns)

    # ------------------------------------------------------------ 逻辑
    def _refresh(self) -> None:
        st = self.st
        if st.mode == "licensed":
            self.state_label.setText(f"✅ {st.message}")
        elif st.mode == "trial":
            self.state_label.setText(f"⏳ {st.message}，到期后需要授权码才能继续使用。")
        else:
            self.state_label.setText(f"❌ {st.message}")
        self.tip_label.setText(
            f"试用期 {L.TRIAL_DAYS} 天，从首次运行开始计算。"
            "授权码与本机机器码绑定，换电脑需要重新申请。")

    def _copy_mc(self) -> None:
        QApplication.clipboard().setText(self.mc_edit.text())
        self.btn_act.setFocus()
        self.tip_label.setText("机器码已复制，发给客服 wangdage1949 即可。")

    def _activate(self) -> None:
        ok, msg = L.activate(self.code_edit.toPlainText())
        if ok:
            self.st = L.status()
            QMessageBox.information(self, "激活成功", msg)
            self.accept()
        else:
            QMessageBox.warning(self, "激活失败", msg)
