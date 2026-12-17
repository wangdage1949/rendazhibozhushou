# -*- coding: utf-8 -*-
"""主窗口"""
from __future__ import annotations

from PyQt5.QtWidgets import QLabel, QMainWindow, QTabWidget

from core import license, llm
from core.config import APP_TITLE, APP_VERSION, CFG
from ui import theme as ui_theme
from core.voices import VOICES
from ui.page_ai import PageAI
from ui.page_clone import PageClone
from ui.page_dialogue import PageDialogue
from ui.page_face import PageFace
from ui.page_sssvip import PageSSVIP
from ui.page_player import PagePlayer
from ui.page_realtime import PageRealtime
from ui.page_settings import PageSettings
from ui.page_tts import PageTTS


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_TITLE}  v{APP_VERSION}")
        self.resize(1280, 820)
        self.setMinimumSize(1060, 700)

        self.tabs = QTabWidget()
        self.setCentralWidget(self.tabs)

        self.page_tts = PageTTS()
        self.page_dialogue = PageDialogue()
        self.page_player = PagePlayer()
        self.page_clone = PageClone()
        self.page_ai = PageAI()
        self.page_settings = PageSettings()
        self.page_realtime = PageRealtime()
        self.page_face = PageFace()
        self.page_sssvip = PageSSVIP(self.page_realtime, self.page_face)

        # 页签顺序按使用流程排：先写文案 → 再配音 → 最后播
        self.tabs.addTab(self.page_ai, "AI 写文案")
        self.tabs.addTab(self.page_clone, "声音克隆")
        self.tabs.addTab(self.page_tts, "单人配音")
        self.tabs.addTab(self.page_dialogue, "多人对话")
        self.tabs.addTab(self.page_realtime, "实时变声")
        self.tabs.addTab(self.page_face, "实时变脸")
        self.tabs.addTab(self.page_sssvip, "SSSVIP")
        self.tabs.addTab(self.page_player, "播放器")
        self.tabs.addTab(self.page_settings, "设置")

        # 信号互联
        self.page_ai.text_ready.connect(self._to_tts)
        self.page_ai.dialogue_ready.connect(self._to_dialogue)
        self.page_dialogue.ask_ai.connect(self._ask_ai_dialogue)
        self.page_clone.voices_changed.connect(self._on_voices_changed)
        for pg in (self.page_tts, self.page_dialogue, self.page_player):
            pg.will_play.connect(lambda _p=pg: self._stop_others(_p))
        self.page_settings.theme_changed.connect(self._on_theme)

        self.statusBar().showMessage(
            f"就绪 · 内置 {len(VOICES)} 种音色 · {len(llm.PROVIDERS)} 家模型服务商 · "
            f"{llm.MODEL_COUNT} 个模型")

        self.lic_label = QLabel("")
        self.lic_label.setObjectName("muted")
        self.statusBar().addPermanentWidget(self.lic_label)
        self._refresh_license()

        hint = QLabel("  单人口播用「配音播放」，多人对谈用「多人对话」  ")
        hint.setObjectName("muted")
        self.statusBar().addPermanentWidget(hint)

        self._sync_titlebar(ui_theme.mode())

    def _sync_titlebar(self, mode: str) -> None:
        """让 Windows 标题栏跟着主题走（深色主题用深色标题栏）"""
        try:
            import ctypes
            hwnd = int(self.winId())
            val = ctypes.c_int(1 if mode == "dark" else 0)
            for attr in (20, 19):
                if ctypes.windll.dwmapi.DwmSetWindowAttribute(
                        hwnd, attr, ctypes.byref(val), ctypes.sizeof(val)) == 0:
                    break
        except Exception:
            pass

    # ------------------------------------------------------------ 授权
    def _stop_others(self, keep) -> None:
        """一个页面开始播放时，把另外两个停掉（它们各有独立播放器）"""
        for pg in (self.page_tts, self.page_dialogue, self.page_player):
            if pg is keep:
                continue
            try:
                if pg.engine.state != "idle":
                    pg.engine.stop(silent=True)
            except Exception:
                pass

    def _refresh_license(self) -> None:
        st = license.status()
        icon = {"licensed": "✅", "trial": "⏳", "expired": "❌"}.get(st.mode, "")
        self.lic_label.setText(f"  {icon} {st.message}  ")
        if st.mode == "trial" and st.days_left <= 1:
            self.statusBar().showMessage(
                f"试用只剩 {st.days_left} 天，到期后请联系 {license.CONTACT} 获取授权码", 15000)

    # ------------------------------------------------------------ 跳转
    def _on_theme(self, mode: str) -> None:
        from PyQt5.QtWidgets import QApplication
        ui_theme.apply(QApplication.instance(), mode)
        self.page_ai.on_theme_changed()
        self._sync_titlebar(mode)
        self.statusBar().showMessage(
            f"已切换到{ui_theme.THEME_NAMES.get(mode, mode)}主题", 4000)

    def _to_tts(self, text: str) -> None:
        self.page_tts.set_text(text, CFG.get("llm.last_prompt", "") or "")
        self.tabs.setCurrentWidget(self.page_tts)
        self.statusBar().showMessage("文案已送到单人配音页，选好声音后点「生成并播放」", 6000)

    def _to_dialogue(self, text: str) -> None:
        self.page_dialogue.set_script(text, CFG.get("llm.last_prompt", "") or "")
        self.tabs.setCurrentWidget(self.page_dialogue)
        self.statusBar().showMessage("对话已送到多人对话页，给每个角色选好声音就能播", 8000)

    def _ask_ai_dialogue(self) -> None:
        self.tabs.setCurrentWidget(self.page_ai)
        self.page_ai.use_dialogue_skill()
        self.statusBar().showMessage("已切到「多人对话」技能，直接说你要什么内容就行", 8000)

    # ------------------------------------------------------------ 克隆音色
    def _on_voices_changed(self, key: str) -> None:
        self.page_tts.refresh_voices(select=key or None)
        self.page_dialogue.refresh_voices()
        if key:
            self.page_tts.select_voice(key)
            self.tabs.setCurrentWidget(self.page_tts)
            self.statusBar().showMessage(
                "新音色已加入并自动选中，点「生成并播放」就能听到你自己的声音", 10000)

    def closeEvent(self, e):
        for pg in (self.page_tts, self.page_dialogue, self.page_player):
            try:
                pg.engine.stop(silent=True)
            except Exception:
                pass
        # 实时变声的引擎是独立进程，关窗口时必须让它退出，否则会一直占着麦克风
        try:
            self.page_realtime.shutdown()
        except Exception:
            pass
        # 换脸是独立子进程，关窗口要一起收掉
        try:
            self.page_face.shutdown()
        except Exception:
            pass
        try:
            self.page_sssvip.shutdown()
        except Exception:
            pass
        e.accept()
