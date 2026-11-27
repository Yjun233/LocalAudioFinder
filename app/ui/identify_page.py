"""「识别」页：选择一个音频文件，与当前项目数据库做匹配。"""
from __future__ import annotations

import os

from PySide6.QtWidgets import (QFileDialog, QHBoxLayout, QLabel, QLineEdit,
                               QMessageBox, QPushButton, QVBoxLayout, QWidget)

from ..tasks import Task
from .widgets import fill_results, make_results_table


class IdentifyPage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.task = None

        root = QVBoxLayout(self)
        self.summary = QLabel("—")
        self.summary.setWordWrap(True)
        root.addWidget(self.summary)

        row = QHBoxLayout()
        self.path_edit = QLineEdit()
        self.path_edit.setPlaceholderText("本机音频文件路径，如 E:/x/y.mp3")
        self.btn_browse = QPushButton("浏览…")
        self.btn_browse.clicked.connect(self._browse)
        self.btn_run = QPushButton("识别")
        self.btn_run.clicked.connect(self._run)
        row.addWidget(self.path_edit, 1)
        row.addWidget(self.btn_browse)
        row.addWidget(self.btn_run)
        root.addLayout(row)

        self.status = QLabel("就绪")
        root.addWidget(self.status)

        self.table = make_results_table()
        root.addWidget(self.table, 1)

    # -------------------------------------------------------------- refresh
    def refresh(self):
        p = self.main.current_project()
        if p is None:
            self.summary.setText("请先在「项目」页新建或导入一个项目。")
        else:
            self.summary.setText(f"使用项目「{p.name}」的数据库：{p.db_path()}")
        self._update_buttons()

    def set_running(self, running: bool):
        self._update_buttons()

    def _update_buttons(self):
        enabled = self.main.current_project() is not None and not self.main.engine.busy
        self.btn_run.setEnabled(enabled)
        self.btn_browse.setEnabled(enabled)

    # ----------------------------------------------------------------- run
    def _browse(self):
        fn, _ = QFileDialog.getOpenFileName(
            self, "选择要识别的音频", "", "音频文件 (*.mp3 *.wav *.flac *.m4a *.ogg *.aac);;所有文件 (*.*)")
        if fn:
            self.path_edit.setText(fn)

    def _run(self):
        p = self.main.current_project()
        if p is None or self.main.engine.busy:
            return
        if not self.main.ensure_ffmpeg():
            return
        path = self.path_edit.text().strip()
        if not path or not os.path.isfile(path):
            QMessageBox.warning(self, "文件无效", "请填写或选择一个存在的音频文件。")
            return

        self.table.setRowCount(0)
        self.status.setText("识别中……")
        self.main.set_busy(True, "识别中…")

        def work(emit):
            res = self.main.engine.identify(p, path)
            emit({"type": "result", "result": res})
            emit({"type": "done"})

        self.task = Task(work, self._on_event, self._on_done, parent=self)
        self.task.start()

    def _on_event(self, ev: dict):
        t = ev.get("type")
        if t == "result":
            results = (ev.get("result") or {}).get("results") or []
            fill_results(self.table, results)
            if results:
                self.status.setText(f"匹配到 {len(results)} 个结果")
            else:
                self.status.setText("未匹配到任何本地音频（库里没有这段，或录音太短/太吵）。")
        elif t == "error":
            self.status.setText("失败：" + ev.get("msg", ""))
            if self.main.engine.busy:
                self.main.set_busy(False)
            QMessageBox.critical(self, "识别失败", ev.get("msg", "未知错误"))

    def _on_done(self):
        self.main.set_busy(False)
