# -*- coding: utf-8 -*-
"""可弹出的预览窗口

实时变脸 / SSSVIP 的预览区可以单独弹成一个窗口，方便拖到副屏、
放大看细节，或者直播时单独摆放。关掉窗口就自动收回内嵌预览。
"""
from __future__ import annotations

from PyQt5.QtCore import Qt
from PyQt5.QtGui import QImage, QPixmap
from PyQt5.QtWidgets import QDialog, QLabel, QVBoxLayout


class PreviewWindow(QDialog):
    """独立预览窗。调用 set_image(QImage) 推画面。"""

    def __init__(self, title: str = "预览", parent=None):
        super().__init__(parent)
        # 独立窗口：不挡主界面操作
        self.setWindowFlags(Qt.Window)
        self.setWindowTitle(title)
        self.setMinimumSize(720, 540)
        self.resize(960, 720)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(0, 0, 0, 0)
        self.lab = QLabel("等待画面…")
        self.lab.setAlignment(Qt.AlignCenter)
        self.lab.setStyleSheet(
            "background:#0d0f14;color:#5a6172;font-size:14px;")
        lay.addWidget(self.lab)

        self._img: QImage | None = None
        self.closed_by_user = False

    # ------------------------------------------------------------ 画面
    def set_image(self, img: QImage) -> None:
        self._img = img
        self._redraw()

    def _redraw(self) -> None:
        if self._img is None or self.lab.width() < 8:
            return
        pm = QPixmap.fromImage(self._img)
        self.lab.setPixmap(pm.scaled(self.lab.size(), Qt.KeepAspectRatio,
                                     Qt.SmoothTransformation))

    def resizeEvent(self, e) -> None:
        super().resizeEvent(e)
        self._redraw()

    def keyPressEvent(self, e) -> None:
        # F11 / Esc 全屏切换，方便看细节
        if e.key() == Qt.Key_F11:
            self.showNormal() if self.isFullScreen() else self.showFullScreen()
            return
        if e.key() == Qt.Key_Escape and self.isFullScreen():
            self.showNormal()
            return
        super().keyPressEvent(e)

    def closeEvent(self, e) -> None:
        self.closed_by_user = True
        super().closeEvent(e)
