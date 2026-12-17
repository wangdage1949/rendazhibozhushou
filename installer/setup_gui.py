# -*- coding: utf-8 -*-
"""仁达直播配音助手 · Windows 安装程序

双击运行 → 选安装位置 → 复制文件 → 建桌面/开始菜单快捷方式 → 注册卸载项
卸载：安装目录下的「卸载.exe」双击，或 控制面板 → 程序和功能

打包：python tools/build_installer.py
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

APP_NAME = "仁达直播配音助手"
APP_VERSION = "1.5.24"
EXE_NAME = "仁达直播配音助手.exe"
PUBLISHER = "wangdage1949"
REG_UNINSTALL = rf"Software\Microsoft\Windows\CurrentVersion\Uninstall\{APP_NAME}"


# ---------------------------------------------------------------- 路径

def resource_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(getattr(sys, "_MEIPASS", Path(sys.executable).parent))
    return Path(__file__).resolve().parent


def payload_dir() -> Path:
    """被打包进来的程序本体"""
    for cand in (resource_dir() / "_app", Path(__file__).resolve().parent.parent / "dist" / APP_NAME):
        if cand.is_dir():
            return cand
    raise RuntimeError("安装包内缺少程序文件（_app）")


def default_target() -> Path:
    base = os.environ.get("LOCALAPPDATA") or str(Path.home())
    return Path(base) / "Programs" / APP_NAME


def desktop_dir() -> Path:
    try:
        import win32com.client
        shell = win32com.client.Dispatch("WScript.Shell")
        return Path(shell.SpecialFolders("Desktop"))
    except Exception:
        return Path.home() / "Desktop"


def startmenu_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home())
    return Path(base) / "Microsoft" / "Windows" / "Start Menu" / "Programs"


# ---------------------------------------------------------------- 快捷方式

def make_shortcut(lnk: Path, target: Path, workdir: Path, icon: Path, desc: str) -> bool:
    try:
        import win32com.client
        shell = win32com.client.Dispatch("WScript.Shell")
        sc = shell.CreateShortCut(str(lnk))
        sc.Targetpath = str(target)
        sc.WorkingDirectory = str(workdir)
        sc.Description = desc
        # 图标不单独指定：exe 已内嵌图标，中文路径写进 .lnk 会被转成 ANSI 失效
        sc.save()
        return True
    except Exception:
        return False


def shortcut_paths() -> tuple[Path, Path]:
    return (desktop_dir() / f"{APP_NAME}.lnk",
            startmenu_dir() / f"{APP_NAME}.lnk")


# ---------------------------------------------------------------- 安装

def install(target: Path, want_desktop: bool, want_start: bool,
            on_progress=None) -> None:
    src = payload_dir()
    target.mkdir(parents=True, exist_ok=True)

    files = [p for p in src.rglob("*") if p.is_file()]
    total = max(1, len(files))
    for i, f in enumerate(files, 1):
        rel = f.relative_to(src)
        dst = target / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(f, dst)
        if on_progress:
            on_progress(i, total, str(rel))

    exe = target / EXE_NAME
    icon = target / "_internal" / "assets" / "app.ico"
    if not icon.exists():
        icon = exe

    if want_desktop:
        make_shortcut(desktop_dir() / f"{APP_NAME}.lnk", exe, target, icon,
                      "仁达直播配音助手")
    if want_start:
        sd = startmenu_dir()
        sd.mkdir(parents=True, exist_ok=True)
        make_shortcut(sd / f"{APP_NAME}.lnk", exe, target, icon, "仁达直播配音助手")

    _copy_uninstaller(target)
    _write_registry(target, exe)


def _copy_uninstaller(target: Path) -> None:
    """把安装程序自身复制成 卸载.exe"""
    try:
        if getattr(sys, "frozen", False):
            me = Path(sys.executable)
            if me.resolve() != (target / "卸载.exe").resolve():
                shutil.copy2(me, target / "卸载.exe")
    except Exception:
        pass


def _write_registry(target: Path, icon: Path) -> None:
    try:
        import winreg
        key = winreg.CreateKey(winreg.HKEY_CURRENT_USER, REG_UNINSTALL)
        vals = {
            "DisplayName": APP_NAME,
            "DisplayVersion": APP_VERSION,
            "Publisher": PUBLISHER,
            "DisplayIcon": f"{icon},0",
            "InstallLocation": str(target),
            "UninstallString": f'"{target / "卸载.exe"}" --uninstall',
            "QuietUninstallString": f'"{target / "卸载.exe"}" --uninstall --quiet',
            "NoModify": 1,
            "NoRepair": 1,
        }
        for k, v in vals.items():
            winreg.SetValueEx(key, k, 0,
                              winreg.REG_DWORD if isinstance(v, int) else winreg.REG_SZ, v)
        winreg.CloseKey(key)
    except Exception:
        pass


# ---------------------------------------------------------------- 卸载

def _remove_shortcuts() -> None:
    for lnk in shortcut_paths():
        try:
            if lnk.exists():
                lnk.unlink()
        except Exception:
            pass
    try:
        folder = startmenu_dir() / APP_NAME
        if folder.is_dir():
            shutil.rmtree(folder, ignore_errors=True)
    except Exception:
        pass


def _remove_registry() -> None:
    try:
        import winreg
        winreg.DeleteKey(winreg.HKEY_CURRENT_USER, REG_UNINSTALL)
    except Exception:
        pass


def _remove_files(target: Path) -> None:
    """删程序文件，保留 data（配置、音频、克隆样本）"""
    if not target.is_dir():
        return
    for child in list(target.iterdir()):
        if child.name == "data":
            continue
        try:
            if child.is_dir():
                shutil.rmtree(child, ignore_errors=True)
            else:
                child.unlink()
        except Exception:
            pass


def uninstall(quiet: bool = False) -> None:
    """从安装目录运行时，先把自身复制到临时目录，由副本去删安装目录"""
    target = default_target()
    if getattr(sys, "frozen", False):
        target = Path(sys.executable).resolve().parent

    if not quiet:
        try:
            import ctypes
            r = ctypes.windll.user32.MessageBoxW(
                None,
                f"确定要卸载「{APP_NAME}」吗？\n\n"
                "程序文件会被删除，你的配置和音频会保留在 data 文件夹里。",
                "卸载确认", 0x04 | 0x40)      # YESNO + 问号图标
            if r != 6:                        # 6 = 是
                return
        except Exception:
            pass

    if getattr(sys, "frozen", False):
        try:
            import tempfile
            tmp = Path(tempfile.gettempdir()) / f"tts_uninst_{int(__import__('time').time())}.exe"
            shutil.copy2(sys.executable, tmp)
            args = [str(tmp), "--uninstall-final", str(target)]
            if quiet:
                args.append("--quiet")
            subprocess.Popen(args, creationflags=0x08000000)  # CREATE_NO_WINDOW
            return
        except Exception:
            pass

    _finish_uninstall(target, quiet)


def _finish_uninstall(target: Path, quiet: bool) -> None:
    _remove_shortcuts()
    _remove_registry()

    if not quiet:
        try:
            import ctypes
            ctypes.windll.user32.MessageBoxW(
                None, f"{APP_NAME} 已卸载。\n\n（你的配置和音频保留在 data 文件夹里）",
                "卸载完成", 0x40)
        except Exception:
            pass

    _remove_files(target)
    # 目录已空则删掉；data 还在就保留
    try:
        target.rmdir()
    except Exception:
        pass


# ---------------------------------------------------------------- GUI

def run_gui() -> int:
    from PyQt5.QtCore import QThread, Qt, pyqtSignal
    from PyQt5.QtGui import QFont, QIcon
    from PyQt5.QtWidgets import (QApplication, QCheckBox, QFileDialog,
                                 QHBoxLayout, QLabel, QLineEdit, QMessageBox,
                                 QProgressBar, QPushButton, QVBoxLayout, QWidget)

    from ui import theme
    from ui import widgets as W

    QApplication.setAttribute(Qt.AA_EnableHighDpiScaling, True)
    app = QApplication(sys.argv)
    app.setFont(QFont("Microsoft YaHei UI", 9))
    theme.apply(app, "light")

    class Worker(QThread):
        tick = pyqtSignal(int, int, str)
        done = pyqtSignal(bool, str)

        def __init__(self, target, d, s):
            super().__init__()
            self.target, self.d, self.s = target, d, s

        def run(self):
            try:
                install(self.target, self.d, self.s,
                        on_progress=lambda i, n, f: self.tick.emit(i, n, f))
                self.done.emit(True, "")
            except Exception as e:
                self.done.emit(False, f"{type(e).__name__}: {e}")

    win = QWidget()
    win.setWindowTitle(f"{APP_NAME} 安装程序")
    win.setFixedWidth(560)
    v = QVBoxLayout(win)
    v.setContentsMargins(24, 22, 24, 18)
    v.setSpacing(12)

    icon_path = resource_dir() / "assets" / "app.ico"
    if not icon_path.exists():
        icon_path = Path(__file__).resolve().parent.parent / "assets" / "app.ico"
    if icon_path.exists():
        win.setWindowIcon(QIcon(str(icon_path)))

    title = QLabel(APP_NAME)
    f = QFont("Microsoft YaHei UI", 17)
    f.setBold(True)
    title.setFont(f)
    v.addWidget(title)
    v.addWidget(W.muted(f"版本 {APP_VERSION} · 一键安装到本机，不需要管理员权限"))

    v.addWidget(W.hline())

    v.addWidget(W.muted("安装位置"))
    row = QHBoxLayout()
    path_edit = QLineEdit(str(default_target()))
    row.addWidget(path_edit, 1)
    btn_browse = W.button("浏览…", "ghost")
    row.addWidget(btn_browse)
    v.addLayout(row)

    chk_desktop = QCheckBox("在桌面创建快捷方式")
    chk_desktop.setChecked(True)
    chk_start = QCheckBox("在开始菜单创建快捷方式")
    chk_start.setChecked(True)
    chk_run = QCheckBox("安装完成后立即运行")
    chk_run.setChecked(True)
    v.addWidget(chk_desktop)
    v.addWidget(chk_start)
    v.addWidget(chk_run)

    v.addWidget(W.hline())

    prog = QProgressBar()
    prog.setTextVisible(False)
    prog.setRange(0, 100)
    prog.setValue(0)
    v.addWidget(prog)
    status = W.muted("准备就绪")
    v.addWidget(status)

    btns = QHBoxLayout()
    btns.addStretch(1)
    btn_cancel = W.button("取消")
    btn_install = W.button("开始安装", "primary")
    btn_install.setMinimumWidth(120)
    btn_install.setMinimumHeight(36)
    btns.addWidget(btn_cancel)
    btns.addWidget(btn_install)
    v.addLayout(btns)

    state = {"worker": None, "installed": False}

    def browse():
        d = QFileDialog.getExistingDirectory(win, "选择安装位置", path_edit.text())
        if d:
            path_edit.setText(d)

    def start():
        target = Path(path_edit.text().strip() or default_target())
        if (target / EXE_NAME).exists():
            if QMessageBox.question(
                    win, "已存在",
                    f"这个目录里已经有 {APP_NAME}，要覆盖安装吗？") != QMessageBox.Yes:
                return
        try:
            target.mkdir(parents=True, exist_ok=True)
        except Exception as e:
            QMessageBox.warning(win, "无法写入", f"{target}\n\n{e}")
            return

        btn_install.setEnabled(False)
        btn_cancel.setEnabled(False)
        path_edit.setEnabled(False)
        chk_desktop.setEnabled(False)
        chk_start.setEnabled(False)
        status.setText("正在复制文件…")

        w = Worker(target, chk_desktop.isChecked(), chk_start.isChecked())
        state["worker"] = w

        def on_tick(i, n, name):
            prog.setRange(0, n)
            prog.setValue(i)
            status.setText(f"正在安装 {i}/{n}：{name}")

        def on_done(ok, err):
            btn_cancel.setEnabled(True)
            if ok:
                state["installed"] = True
                prog.setValue(prog.maximum())
                status.setText("✅ 安装完成，桌面和开始菜单都有快捷方式了")
                btn_install.setText("完成")
                btn_install.setEnabled(True)
                btn_install.clicked.disconnect()
                btn_install.clicked.connect(finish)
                if chk_run.isChecked():
                    launch(target)
                    finish()
            else:
                status.setText("❌ 安装失败")
                btn_install.setText("重试")
                btn_install.setEnabled(True)
                path_edit.setEnabled(True)
                QMessageBox.critical(win, "安装失败", err)

        w.tick.connect(on_tick)
        w.done.connect(on_done)
        w.start()

    def launch(target: Path):
        try:
            exe = target / EXE_NAME
            subprocess.Popen([str(exe)], cwd=str(target),
                             creationflags=0x00000008)
        except Exception:
            pass

    def finish():
        win.close()

    def cancel():
        if state["installed"]:
            finish()
            return
        if state["worker"] and state["worker"].isRunning():
            QMessageBox.information(win, "请稍候", "正在安装，请等它完成")
            return
        win.close()

    btn_browse.clicked.connect(browse)
    btn_install.clicked.connect(start)
    btn_cancel.clicked.connect(cancel)

    win.show()
    return app.exec_()


def _is_uninstaller_exe() -> bool:
    """判断自己是不是被复制成的「卸载.exe」"""
    try:
        if not getattr(sys, "frozen", False):
            return False
        return Path(sys.executable).stem.startswith("卸载")
    except Exception:
        return False


def main() -> int:
    args = sys.argv[1:]

    # 双击「卸载.exe」（不带参数）也要卸载，不能又弹安装界面
    if not args and _is_uninstaller_exe():
        uninstall(quiet=False)
        return 0

    if "--uninstall-final" in args:
        i = args.index("--uninstall-final")
        target = Path(args[i + 1]) if i + 1 < len(args) else default_target()
        _finish_uninstall(target, quiet="--quiet" in args)
        return 0
    if "--uninstall" in args:
        uninstall(quiet="--quiet" in args)
        return 0
    if "--silent" in args:
        install(default_target(), True, True)
        return 0
    return run_gui()


if __name__ == "__main__":
    sys.exit(main())
