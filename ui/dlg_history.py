# -*- coding: utf-8 -*-
"""历史对话浏览窗口"""
from __future__ import annotations

from PyQt5.QtCore import QSize, Qt
from PyQt5.QtWidgets import (QDialog, QHBoxLayout, QLabel, QListWidget,
                             QListWidgetItem, QMessageBox, QVBoxLayout, QWidget)

from core import history
from ui import widgets as W


class HistoryDialog(QDialog):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle("历史对话")
        self.setMinimumSize(560, 460)
        self.setWindowFlags(self.windowFlags() & ~Qt.WindowContextHelpButtonHint)
        self.picked: dict | None = None
        self._build()
        self._reload()

    def _build(self) -> None:
        v = QVBoxLayout(self)
        v.setContentsMargins(18, 16, 18, 14)
        v.setSpacing(10)

        v.addWidget(W.label("历史对话", "h1"))
        v.addWidget(W.muted("每次对话都会自动保存，程序异常退出也不会丢。双击一条就能恢复。"))

        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _i: self._open())
        v.addWidget(self.list, 1)

        row = QHBoxLayout()
        self.count = W.muted("")
        row.addWidget(self.count, 1)
        self.btn_del = W.button("删除", "danger")
        self.btn_open = W.button("打开这条", "primary")
        b_close = W.button("关闭")
        row.addWidget(self.btn_del)
        row.addWidget(b_close)
        row.addWidget(self.btn_open)
        v.addLayout(row)

        self.btn_del.clicked.connect(self._delete)
        self.btn_open.clicked.connect(self._open)
        b_close.clicked.connect(self.reject)

    def _reload(self) -> None:
        self.list.clear()
        items = history.list_all()
        self.count.setText(f"共 {len(items)} 条")
        if not items:
            it = QListWidgetItem("还没有历史对话")
            it.setFlags(Qt.NoItemFlags)
            self.list.addItem(it)
            return
        for d in items:
            it = QListWidgetItem()
            it.setData(Qt.UserRole, d["id"])
            card = QWidget()
            cv = QVBoxLayout(card)
            cv.setContentsMargins(12, 8, 12, 8)
            cv.setSpacing(3)
            name = d["title"]
            if len(name) > 30:
                name = name[:30] + "…"
            title = QLabel(name)
            title.setObjectName("voiceName")
            title.setWordWrap(False)
            sub = W.hint(f"{history.fmt_time(d['updated'])} · {d['turns']} 轮 · "
                         f"{d['chars']} 字")
            sub.setWordWrap(False)
            cv.addWidget(title)
            cv.addWidget(sub)
            card.setFixedHeight(56)
            it.setSizeHint(QSize(0, 56))
            self.list.addItem(it)
            self.list.setItemWidget(it, card)

    def _cur_id(self) -> str | None:
        it = self.list.currentItem()
        return it.data(Qt.UserRole) if it else None

    def _open(self) -> None:
        cid = self._cur_id()
        if not cid:
            return
        conv = history.load(cid)
        if not conv:
            QMessageBox.warning(self, "打不开", "这条记录读不出来")
            return
        self.picked = conv
        self.accept()

    def _delete(self) -> None:
        cid = self._cur_id()
        if not cid:
            return
        if QMessageBox.question(self, "确认删除", "删掉这条对话记录？") != QMessageBox.Yes:
            return
        history.delete(cid)
        self._reload()
