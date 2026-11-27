"""「建库」页：增量建库、预检（dry-run）、以文件夹并集为准重建。"""
from __future__ import annotations

from PySide6.QtWidgets import (QHBoxLayout, QLabel, QMessageBox, QProgressBar,
                               QPushButton, QVBoxLayout, QWidget)

from .. import paths
from ..tasks import Task
from .widgets import LogView


class BuildPage(QWidget):
    MODE_TEXT = {"build": "建库", "dry": "预检", "rebuild": "重建"}

    def __init__(self, main):
        super().__init__()
        self.main = main
        self.task = None
        self._mode = "build"

        root = QVBoxLayout(self)
        self.summary = QLabel("—")
        self.summary.setWordWrap(True)
        root.addWidget(self.summary)

        row = QHBoxLayout()
        self.btn_build = QPushButton("开始建库（增量）")
        self.btn_build.clicked.connect(lambda: self._run("build"))
        self.btn_dry = QPushButton("预检（不改动）")
        self.btn_dry.clicked.connect(lambda: self._run("dry"))
        self.btn_rebuild = QPushButton("重建库（清理 + 补录）")
        self.btn_rebuild.clicked.connect(lambda: self._run("rebuild"))
        for btn in (self.btn_build, self.btn_dry, self.btn_rebuild):
            row.addWidget(btn)
        row.addStretch(1)
        root.addLayout(row)

        self.bar = QProgressBar()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        root.addWidget(self.bar)

        self.info = QLabel("就绪")
        self.info.setWordWrap(True)
        root.addWidget(self.info)

        self.log = LogView()
        root.addWidget(self.log, 1)

    # -------------------------------------------------------------- refresh
    def refresh(self):
        p = self.main.current_project()
        if p is None:
            self.summary.setText("请先在「项目」页新建或导入一个项目。")
        else:
            folders = [paths.resolve(f.path) for f in p.folders]
            missing = [x for x in folders if not x.is_dir()]
            text = (f"项目：{p.name}\n"
                    f"数据库：{p.db_path()}\n"
                    f"建库对象：{len(folders)} 个文件夹"
                    f"（{'/'.join(p.extensions)}，{p.n_processes} 进程）")
            if missing:
                text += f"\n注意：{len(missing)} 个文件夹不存在，将被跳过。"
            self.summary.setText(text)
        self._update_buttons()

    def set_running(self, running: bool):
        self._update_buttons()

    def _update_buttons(self):
        enabled = self.main.current_project() is not None and not self.main.engine.busy
        for btn in (self.btn_build, self.btn_dry, self.btn_rebuild):
            btn.setEnabled(enabled)

    # ----------------------------------------------------------------- run
    def _run(self, mode: str):
        p = self.main.current_project()
        if p is None or self.main.engine.busy:
            return
        if not self.main.ensure_ffmpeg():
            return
        if not any(paths.resolve(f.path).is_dir() for f in p.folders):
            QMessageBox.warning(self, "没有可用文件夹",
                                "请先在「项目」页为当前项目添加至少一个存在的音频文件夹。")
            return
        if mode == "rebuild":
            ret = QMessageBox.question(
                self, "重建库",
                "重建会以当前项目的所有文件夹并集为权威：\n"
                "• 删除数据库中「不在文件夹里」的歌曲指纹\n"
                "• 清理重复条目与孤儿指纹\n"
                "• 增量补录新增/修改的文件\n\n"
                "建议先点「预检」看看会改动多少。是否继续？")
            if ret != QMessageBox.StandardButton.Yes:
                return

        self.log.clear()
        self.bar.setRange(0, 100)
        self.bar.setValue(0)
        self._mode = mode
        self.info.setText(f"{self.MODE_TEXT[mode]}中……")
        self.main.set_busy(True, f"{self.MODE_TEXT[mode]}中…")

        def work(emit):
            if mode == "build":
                self.main.engine.build(p, emit)
            else:
                self.main.engine.rebuild(p, emit, dry_run=(mode == "dry"))

        self.task = Task(work, self._on_event, self._on_done, parent=self)
        self.task.start()

    def _on_event(self, ev: dict):
        t = ev.get("type")
        if t == "status":
            self.log.line(ev.get("msg", ""))
        elif t == "progress":
            total = ev.get("total")
            done = ev.get("done") or 0
            prefix = ev.get("prefix") or ""
            current = ev.get("current") or ""
            if total:
                self.bar.setRange(0, int(total))
                self.bar.setValue(int(done))
                pct = int(done * 100 / total)
                self.info.setText(f"{prefix} {done}/{total}（{pct}%） {current}".strip())
            else:
                self.bar.setRange(0, 0)
                self.info.setText(f"{prefix} 处理中… {current}".strip())
        elif t == "done":
            self.bar.setRange(0, 100)
            self.bar.setValue(100)
            msg = ev.get("msg", "完成")
            self.log.line("✔ " + msg)
            self.info.setText(msg)
            if ev.get("dry_run"):
                QMessageBox.information(self, "预检结果", msg)
        elif t == "error":
            self.log.line("✘ " + ev.get("msg", "未知错误"))
            self.info.setText(ev.get("msg", "失败"))
            self.bar.setRange(0, 100)
            self.bar.setValue(0)
            if self.main.engine.busy:
                self.main.set_busy(False)
            QMessageBox.critical(self, f"{self.MODE_TEXT.get(self._mode, '任务')}失败",
                                 ev.get("msg", "未知错误"))

    def _on_done(self):
        self.main.set_busy(False)
        self.main.refresh_status()
        self.refresh()
