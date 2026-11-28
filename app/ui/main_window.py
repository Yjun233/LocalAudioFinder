"""主窗口：顶部项目切换、左侧导航、底部状态栏。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import QTimer
from PySide6.QtWidgets import (QComboBox, QDialog, QHBoxLayout, QLabel, QListWidget,
                               QMainWindow, QMessageBox, QPushButton,
                               QStackedWidget, QVBoxLayout, QWidget)

from .. import paths
from ..config import AppConfig
from ..engine import Engine
from ..tasks import Task
from ..version import APP_NAME, __version__
from .build_page import BuildPage
from .dialogs import AboutDialog, FfmpegDialog
from .identify_page import IdentifyPage
from .listen_page import ListenPage
from .projects_page import ProjectsPage
from .widgets import human_size


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle(f"{APP_NAME} · 本地听歌识曲  v{__version__}")
        self.resize(1100, 780)
        self.cfg = AppConfig.load()
        if self.cfg.ffmpeg_path:
            paths.set_ffmpeg(self.cfg.ffmpeg_path)
        self.engine = Engine()
        self._status_task = None
        self._build_ui()
        if self.cfg.projects and not self.cfg.active():
            self.cfg.active_project = self.cfg.projects[0].id
            self.cfg.save()
        self.refresh_all()
        QTimer.singleShot(300, self._startup_ffmpeg_check)

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        central = QWidget()
        self.setCentralWidget(central)
        root = QVBoxLayout(central)

        header = QHBoxLayout()
        header.addWidget(QLabel("项目："))
        self.project_combo = QComboBox()
        self.project_combo.setMinimumWidth(320)
        self.project_combo.currentIndexChanged.connect(self._on_project_combo)
        header.addWidget(self.project_combo)
        self.btn_new = QPushButton("新建项目…")
        self.btn_new.clicked.connect(self._new_project)
        header.addWidget(self.btn_new)
        self.btn_refresh = QPushButton("刷新状态")
        self.btn_refresh.clicked.connect(self.refresh_status)
        header.addWidget(self.btn_refresh)
        self.btn_ffmpeg = QPushButton("ffmpeg…")
        self.btn_ffmpeg.setToolTip("设置 ffmpeg 可执行文件路径（识别/建库需要）")
        self.btn_ffmpeg.clicked.connect(self.configure_ffmpeg)
        header.addWidget(self.btn_ffmpeg)
        self.btn_about = QPushButton("关于")
        self.btn_about.clicked.connect(self.show_about)
        header.addWidget(self.btn_about)
        header.addStretch(1)
        root.addLayout(header)

        body = QHBoxLayout()
        self.nav = QListWidget()
        self.nav.setFixedWidth(150)
        for name in ("项目", "建库", "识别", "听"):
            self.nav.addItem(name)
        body.addWidget(self.nav)

        self.stack = QStackedWidget()
        self.projects_page = ProjectsPage(self)
        self.build_page = BuildPage(self)
        self.identify_page = IdentifyPage(self)
        self.listen_page = ListenPage(self)
        for page in (self.projects_page, self.build_page,
                     self.identify_page, self.listen_page):
            self.stack.addWidget(page)
        body.addWidget(self.stack, 1)
        root.addLayout(body, 1)

        self.nav.currentRowChanged.connect(self.stack.setCurrentIndex)
        self.nav.setCurrentRow(0)

        sb = self.statusBar()
        self.lbl_project = QLabel("未选择项目")
        self.lbl_stats = QLabel("")
        self.lbl_ffmpeg = QLabel("")
        self.lbl_task = QLabel("")
        sb.addWidget(self.lbl_project)
        sb.addWidget(self.lbl_stats)
        sb.addPermanentWidget(self.lbl_task)
        sb.addPermanentWidget(self.lbl_ffmpeg)

    # -------------------------------------------------------------- helpers
    def current_project(self):
        return self.cfg.active()

    def _sync_combo(self):
        p = self.current_project()
        self.project_combo.blockSignals(True)
        self.project_combo.clear()
        if not self.cfg.projects:
            self.project_combo.addItem("（暂无项目）", None)
        else:
            for proj in self.cfg.projects:
                self.project_combo.addItem(
                    f"{proj.name}  ·  {Path(proj.file).name}", proj.id)
            idx = 0
            if p is not None:
                idx = max(0, self.project_combo.findData(p.id))
            self.project_combo.setCurrentIndex(idx)
        self.project_combo.blockSignals(False)

    def _on_project_combo(self, _index):
        pid = self.project_combo.currentData()
        if pid and pid != self.cfg.active_project:
            self.activate_project(pid)

    def _new_project(self):
        self.projects_page.create_project()

    def activate_project(self, pid: str):
        if self.engine.busy:
            QMessageBox.information(self, "任务进行中",
                                    "请等待当前任务结束后再切换项目。")
            self._sync_combo()
            return
        if not pid or pid == self.cfg.active_project:
            return
        self.cfg.active_project = pid
        self.cfg.save()
        self.engine.drop_cache()
        self.refresh_all()

    def refresh_all(self):
        if self.cfg.projects and not self.cfg.active():
            self.cfg.active_project = self.cfg.projects[0].id
            self.cfg.save()
        self._sync_combo()
        self.projects_page.refresh()
        self.build_page.refresh()
        self.identify_page.refresh()
        self.listen_page.refresh()
        self.refresh_status()

    def set_busy(self, busy: bool, text: str = ""):
        self.project_combo.setEnabled(not busy)
        self.btn_new.setEnabled(not busy)
        self.btn_refresh.setEnabled(not busy)
        self.btn_ffmpeg.setEnabled(not busy)
        for page in (self.projects_page, self.build_page,
                     self.identify_page, self.listen_page):
            page.set_running(busy)
        self.lbl_task.setText(text if busy else "")
        if not busy:
            self.refresh_status()

    # --------------------------------------------------------------- ffmpeg
    def show_about(self):
        AboutDialog(self).exec()

    def _update_ffmpeg_label(self):
        found = paths.ffmpeg_available()
        self.lbl_ffmpeg.setText("ffmpeg：可用" if found else "ffmpeg：未配置")
        self.lbl_ffmpeg.setToolTip(found or "点击上方「ffmpeg…」设置路径")

    def _startup_ffmpeg_check(self):
        if not paths.ffmpeg_available():
            self.configure_ffmpeg()

    def ensure_ffmpeg(self, interactive: bool = True) -> bool:
        if paths.ffmpeg_available():
            self._update_ffmpeg_label()
            return True
        if not interactive:
            return False
        return self.configure_ffmpeg()

    def configure_ffmpeg(self) -> bool:
        dlg = FfmpegDialog(self, self.cfg.ffmpeg_path or paths.ffmpeg_available())
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.path:
            self._update_ffmpeg_label()
            return False
        if not paths.set_ffmpeg(dlg.path):
            QMessageBox.warning(self, "设置失败", "无法使用该 ffmpeg 路径。")
            return False
        self.cfg.ffmpeg_path = dlg.path
        self.cfg.save()
        self._update_ffmpeg_label()
        self.refresh_status()
        return True

    # --------------------------------------------------------------- status
    def refresh_status(self):
        self._update_ffmpeg_label()
        p = self.current_project()
        if p is None:
            self.lbl_project.setText("未选择项目")
            self.lbl_stats.setText("")
            return
        self.lbl_project.setText(f"项目：{p.name}")
        if self.engine.busy:
            self.lbl_stats.setText("任务进行中…")
            return
        if self._status_task is not None and not self._status_task.finished:
            return

        pid = p.id
        self.lbl_stats.setText("统计中…")

        def work(emit):
            emit({"type": "info", "pid": pid,
                  "info": self.engine.status(p, counts=True)})

        def on_event(ev):
            if ev.get("type") == "error":
                self.lbl_stats.setText("统计失败：" + ev.get("msg", ""))
                return
            if ev.get("type") != "info" or ev.get("pid") != self.cfg.active_project:
                return
            info = ev["info"]
            text = (f"歌曲 {info['songs']} 首 · 指纹 {info['fingerprints']} · "
                    f"数据库 {human_size(info['db_size'])}")
            if info.get("error"):
                text += f" · DB错误：{info['error']}"
            self.lbl_stats.setText(text)

        def on_done():
            self._status_task = None
            # 统计期间切换了项目：补查一次新项目
            if self.cfg.active_project != pid:
                self.refresh_status()

        self._status_task = Task(work, on_event, on_done=on_done)
        self._status_task.start()

    # ------------------------------------------------------------ lifecycle
    def closeEvent(self, event):
        if self.engine.busy:
            ret = QMessageBox.question(
                self, "任务进行中",
                f"后台任务「{self.engine.busy}」尚未结束，确定退出？\n"
                "强制退出可能让数据库留下未完成的指纹（可用「重建库」修复）。")
            if ret != QMessageBox.StandardButton.Yes:
                event.ignore()
                return
        event.accept()
