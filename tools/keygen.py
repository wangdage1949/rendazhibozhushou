# -*- coding: utf-8 -*-
"""注册机（卖家自己用）：根据客户机器码生成授权码

图形界面：python tools/keygen.py
命令行：  python tools/keygen.py --hwid A1B2-C3D4-E5F6-7890 --days 30
打包：    python tools/build_keygen.py  → 输出/注册机.exe
"""
from __future__ import annotations

import os
import sys
from datetime import date, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import license as L  # noqa: E402


def cli() -> int:
    args = sys.argv[1:]
    hwid = ""
    days = 30
    for i, a in enumerate(args):
        if a == "--hwid" and i + 1 < len(args):
            hwid = args[i + 1]
        if a == "--days" and i + 1 < len(args):
            days = int(args[i + 1])
    if not hwid:
        print("用法：keygen.py --hwid A1B2-C3D4-E5F6-7890 --days 30")
        return 1
    try:
        code = L.make_code(hwid, days)
    except Exception as e:
        print("生成失败：", e)
        return 2
    exp = "永久" if days >= L.PERMANENT_THRESHOLD else str(date.today() + timedelta(days=days))
    print(f"机器码：{hwid}\n授权天数：{days}\n到期：{exp}\n授权码：{code}")
    return 0


def gui() -> int:
    from PyQt5.QtCore import Qt
    from PyQt5.QtGui import QFont
    from PyQt5.QtWidgets import (QApplication, QCheckBox, QHBoxLayout, QLabel,
                                 QLineEdit, QMessageBox, QPlainTextEdit,
                                 QSpinBox, QVBoxLayout, QWidget)
    from ui import theme as ui_theme
    from ui import widgets as W

    app = QApplication(sys.argv)
    app.setFont(QFont("Microsoft YaHei UI", 9))
    ui_theme.apply(app, "dark")

    win = QWidget()
    win.setWindowTitle("注册机 · 仁达直播配音助手")
    win.setMinimumWidth(520)
    v = QVBoxLayout(win)
    v.setContentsMargins(20, 18, 20, 16)
    v.setSpacing(10)

    t = QLabel("授权码注册机")
    f = QFont("Microsoft YaHei UI", 14)
    f.setBold(True)
    t.setFont(f)
    v.addWidget(t)
    v.addWidget(W.hint("客户在软件「授权」窗口复制机器码发给你，粘到下面生成授权码。"))

    v.addWidget(W.muted("客户机器码"))
    hwid = QLineEdit()
    hwid.setPlaceholderText("A1B2-C3D4-E5F6-7890")
    hwid.setStyleSheet("font-family:Consolas,monospace;font-size:15px;letter-spacing:1px;")
    v.addWidget(hwid)

    row = QHBoxLayout()
    row.addWidget(W.muted("授权天数"))
    days = QSpinBox()
    days.setRange(1, 36500)
    days.setValue(30)
    days.setSuffix(" 天")
    row.addWidget(days)
    perm = QCheckBox("永久授权")
    perm.toggled.connect(lambda on: days.setEnabled(not on))
    row.addWidget(perm)
    row.addStretch(1)
    v.addLayout(row)

    btn = W.button("生成授权码", "primary")
    btn.setMinimumHeight(38)
    v.addWidget(btn)

    out = QPlainTextEdit()
    out.setReadOnly(True)
    out.setFixedHeight(96)
    out.setStyleSheet("font-family:Consolas,monospace;font-size:16px;letter-spacing:1px;")
    v.addWidget(out)

    info = W.muted("")
    v.addWidget(info)

    row2 = QHBoxLayout()
    copy = W.button("复制授权码")
    row2.addWidget(copy)
    row2.addStretch(1)
    v.addLayout(row2)

    def gen():
        h = hwid.text().strip()
        if not h:
            QMessageBox.information(win, "提示", "先粘贴客户机器码")
            return
        n = L.PERMANENT_THRESHOLD if perm.isChecked() else days.value()
        try:
            code = L.make_code(h, n)
        except Exception as e:
            QMessageBox.warning(win, "生成失败", str(e))
            return
        out.setPlainText(code)
        exp = "永久" if perm.isChecked() else str(date.today() + timedelta(days=days.value()))
        info.setText(f"有效期至：{exp}　｜　把授权码发给客户，在软件里粘贴激活即可")

    def do_copy():
        if out.toPlainText().strip():
            QApplication.clipboard().setText(out.toPlainText().strip())
            copy.setText("已复制")
            from PyQt5.QtCore import QTimer
            QTimer.singleShot(1200, lambda: copy.setText("复制授权码"))

    btn.clicked.connect(gen)
    copy.clicked.connect(do_copy)
    hwid.returnPressed.connect(gen)

    win.show()
    return app.exec_()


if __name__ == "__main__":
    sys.exit(cli() if "--hwid" in sys.argv else gui())
