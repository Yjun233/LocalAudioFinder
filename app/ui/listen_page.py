"""「听」页：录制系统正在播放的声音（WASAPI 回环）并识别。"""
from __future__ import annotations

from PySide6.QtWidgets import (QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QSpinBox, QVBoxLayout, QWidget)

from ..tasks import Task
from .widgets import fill_results, make_results_table


class ListenPage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.task = None

        root = QVBoxLayout(self)
        self.summary = QLabel("—")
        self.summary.setWordWrap(True)
        root.addWidget(self.summary)

        row = QHBoxLayout()
        row.addWidget(QLabel("录制秒数："))
        self.seconds_spin = QSpinBox()
        self.seconds_spin.setRange(1, 120)
        self.seconds_spin.setValue(int(self.main.cfg.capture_seconds or 12))
        self.seconds_spin.valueChanged.connect(self._on_seconds_changed)
        row.addWidget(self.seconds_spin)
        self.btn_run = QPushButton("开始听")
        self.btn_run.clicked.connect(self._run)
        row.addWidget(self.btn_run)
        row.addStretch(1)
        root.addLayout(row)

        hint = QLabel("点击后开始录制电脑扬声器输出声，录完自动与当前项目的数据库匹配。"
                      "请提前播放你想识别的音频。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #888;")
        root.addWidget(hint)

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
            self.summary.setText(f"识别时使用项目「{p.name}」的数据库：{p.db_path()}")
        self._update_buttons()

    def set_running(self, running: bool):
        self._update_buttons()

    def _update_buttons(self):
        enabled = self.main.current_project() is not None and not self.main.engine.busy
        self.btn_run.setEnabled(enabled)
        self.seconds_spin.setEnabled(not self.main.engine.busy)

    def _on_seconds_changed(self, value):
        self.main.cfg.capture_seconds = int(value)
        self.main.cfg.save()

    # ----------------------------------------------------------------- run
    def _run(self):
        p = self.main.current_project()
        if p is None or self.main.engine.busy:
            return
        if not self.main.ensure_ffmpeg():
            return
        seconds = self.seconds_spin.value()
        self.table.setRowCount(0)
        self.status.setText(f"准备录制（{seconds} 秒）……")
        self.main.set_busy(True, "听：录制中…")

        def work(emit):
            self.main.engine.listen(p, seconds, emit)

        self.task = Task(work, self._on_event, self._on_done, parent=self)
        self.task.start()

    def _on_event(self, ev: dict):
        t = ev.get("type")
        if t == "countdown":
            self.status.setText(f"录音中……还剩 {ev.get('remaining', 0)} 秒")
        elif t == "status":
            self.status.setText(ev.get("msg", ""))
        elif t == "result":
            results = (ev.get("result") or {}).get("results") or []
            fill_results(self.table, results)
        elif t == "done":
            if not self.table.rowCount():
                self.status.setText("未匹配到任何本地音频。")
        elif t == "error":
            self.status.setText("失败：" + ev.get("msg", ""))
            if self.main.engine.busy:
                self.main.set_busy(False)
            QMessageBox.critical(self, "识别失败", ev.get("msg", "未知错误"))

    def _on_done(self):
        self.main.set_busy(False)
