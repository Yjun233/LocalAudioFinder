"""对话框：新建/编辑项目、带进度的数据库复制。"""
from __future__ import annotations

from pathlib import Path
from typing import List, Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QCheckBox, QDialog, QDialogButtonBox, QFileDialog,
                               QGridLayout, QGroupBox, QHBoxLayout, QInputDialog,
                               QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QMessageBox, QProgressDialog, QPushButton,
                               QSpinBox, QVBoxLayout)

from .. import fileops, paths
from ..config import (DEFAULT_EXTENSIONS, KNOWN_EXTENSIONS, Folder, Project,
                      _slug, validate_project)
from ..tasks import Task
from ..version import APP_NAME, GITHUB_URL, __version__
from .widgets import human_size


class AboutDialog(QDialog):
    """关于：版本、主页与许可信息。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setWindowTitle(f"关于 {APP_NAME}")
        self.setMinimumWidth(480)

        root = QVBoxLayout(self)
        title = QLabel(f"<h2 style='margin:0'>{APP_NAME}</h2>")
        title.setTextFormat(Qt.TextFormat.RichText)
        root.addWidget(title)

        self.version_label = QLabel(f"版本 {__version__}")
        root.addWidget(self.version_label)

        desc = QLabel("本地音频指纹识别桌面工具。\n"
                      "基于 DejaVu（MIT）音频指纹算法，建库与识别全部在本机完成。")
        desc.setWordWrap(True)
        root.addWidget(desc)

        self.link_label = QLabel(
            f'GitHub：<a href="{GITHUB_URL}">{GITHUB_URL}</a>')
        self.link_label.setOpenExternalLinks(True)
        self.link_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextBrowserInteraction)
        root.addWidget(self.link_label)

        lic = QLabel("开源许可：MIT License\n"
                     "DejaVu 版权归其作者所有，按其 MIT 许可分发。")
        lic.setWordWrap(True)
        root.addWidget(lic)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Close)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)


# ---------------------------------------------------------------- 复制数据库
def copy_file_with_progress(parent, src, dst) -> bool:
    """带进度对话框复制文件；返回是否成功。"""
    src, dst = Path(src), Path(dst)
    if src.resolve() == dst.resolve():
        return True
    try:
        total = src.stat().st_size
    except Exception as e:
        QMessageBox.critical(parent, "复制失败", f"无法读取源数据库：{e}")
        return False

    dlg = QProgressDialog(f"正在复制数据库…\n0 B / {human_size(total)}", "", 0, 1000, parent)
    dlg.setWindowTitle("复制数据库")
    dlg.setCancelButton(None)
    dlg.setWindowModality(Qt.WindowModality.ApplicationModal)
    dlg.setMinimumDuration(0)
    dlg.setAutoClose(False)
    dlg.setAutoReset(False)
    dlg.setValue(0)

    state = {"ok": False, "err": None}

    def work(emit):
        fileops.copy_file(src, dst, on_progress=lambda d, t: emit(
            {"type": "progress", "done": d, "total": t}))
        emit({"type": "ok"})

    def on_event(ev):
        if ev.get("type") == "progress":
            total_now = ev.get("total") or 1
            dlg.setValue(int((ev.get("done") or 0) * 1000 / total_now))
            dlg.setLabelText(f"正在复制数据库…\n{human_size(ev.get('done'))} / "
                             f"{human_size(ev.get('total'))}")
        elif ev.get("type") == "ok":
            state["ok"] = True
        elif ev.get("type") == "error":
            state["err"] = ev.get("msg")

    task = Task(work, on_event, on_done=dlg.accept)
    task.start()
    dlg.exec()

    if state["err"]:
        QMessageBox.critical(parent, "复制失败", state["err"])
        return False
    return state["ok"]


# ---------------------------------------------------------------- 项目对话框
class ProjectDialog(QDialog):
    def __init__(self, parent=None, project: Optional[Project] = None):
        super().__init__(parent)
        self.setWindowTitle("编辑项目" if project else "新建项目")
        self.setMinimumWidth(680)
        self._editing = project is not None
        self._path_touched = project is not None
        self.project: Optional[Project] = None
        self._folders: List[Folder] = list(project.folders) if project else []

        root = QVBoxLayout(self)

        # 基本信息
        form = QGridLayout()
        form.addWidget(QLabel("项目名称"), 0, 0)
        self.name_edit = QLineEdit(project.name if project else "")
        self.name_edit.textChanged.connect(self._on_name_changed)
        form.addWidget(self.name_edit, 0, 1, 1, 2)

        form.addWidget(QLabel("数据库文件"), 1, 0)
        self.file_edit = QLineEdit(project.file if project else "")
        self.file_edit.textChanged.connect(self._on_path_edited)
        form.addWidget(self.file_edit, 1, 1)
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._browse_db)
        form.addWidget(browse, 1, 2)
        root.addLayout(form)

        hint = QLabel("数据库文件可留空：新建项目时默认保存到 data/databases/<项目名>.db。")
        hint.setStyleSheet("color: #888;")
        root.addWidget(hint)

        # 建库对象
        box = QGroupBox("建库对象（音频文件夹，可添加多个）")
        box_layout = QVBoxLayout(box)
        self.folder_list = QListWidget()
        self.folder_list.setMinimumHeight(120)
        box_layout.addWidget(self.folder_list)
        row = QHBoxLayout()
        add_btn = QPushButton("添加文件夹…")
        add_btn.clicked.connect(self._add_folder)
        rm_btn = QPushButton("移除选中")
        rm_btn.clicked.connect(self._remove_folder)
        row.addWidget(add_btn)
        row.addWidget(rm_btn)
        row.addStretch(1)
        box_layout.addLayout(row)
        root.addWidget(box)

        # 扩展名
        ext_box = QGroupBox("音频格式")
        ext_layout = QHBoxLayout(ext_box)
        self._ext_checks = {}
        enabled = set(project.extensions if project else DEFAULT_EXTENSIONS)
        for ext in KNOWN_EXTENSIONS:
            cb = QCheckBox(ext)
            cb.setChecked(ext in enabled)
            self._ext_checks[ext] = cb
            ext_layout.addWidget(cb)
        ext_layout.addStretch(1)
        root.addWidget(ext_box)

        # 指纹参数
        param_box = QGroupBox("指纹参数")
        param_layout = QHBoxLayout(param_box)
        param_layout.addWidget(QLabel("并行进程数"))
        self.proc_spin = QSpinBox()
        self.proc_spin.setRange(1, 32)
        self.proc_spin.setValue(project.n_processes if project else 4)
        param_layout.addWidget(self.proc_spin)
        param_layout.addSpacing(16)
        param_layout.addWidget(QLabel("只指纹化前"))
        self.limit_spin = QSpinBox()
        self.limit_spin.setRange(0, 7200)
        self.limit_spin.setSpecialValueText("整首")
        self.limit_spin.setSuffix(" 秒")
        self.limit_spin.setValue(project.fingerprint_limit if project and project.fingerprint_limit else 0)
        param_layout.addWidget(self.limit_spin)
        param_layout.addSpacing(16)
        param_layout.addWidget(QLabel("结果条数"))
        self.topn_spin = QSpinBox()
        self.topn_spin.setRange(1, 100)
        self.topn_spin.setValue(project.topn if project else 10)
        param_layout.addWidget(self.topn_spin)
        param_layout.addStretch(1)
        root.addWidget(param_box)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

        self._refresh_folders()
        if not project:
            self._on_name_changed("")

    # -- 内部 --
    def _default_file(self) -> str:
        name = self.name_edit.text().strip() or "project"
        return f"data/databases/{_slug(name)}.db"

    def _on_name_changed(self, _text):
        if not self._path_touched:
            self.file_edit.blockSignals(True)
            self.file_edit.setText(self._default_file())
            self.file_edit.blockSignals(False)

    def _on_path_edited(self, _text):
        self._path_touched = True

    def _browse_db(self):
        start = self.file_edit.text().strip() or str(paths.DATABASES_DIR / "project.db")
        start_path = paths.resolve(start)
        fn, _ = QFileDialog.getSaveFileName(self, "选择数据库文件", str(start_path),
                                            "SQLite 数据库 (*.db);;所有文件 (*.*)")
        if fn:
            self._path_touched = True
            self.file_edit.setText(paths.portable(fn))

    def _refresh_folders(self):
        self.folder_list.clear()
        for f in self._folders:
            item = QListWidgetItem(f"{f.path}    {'（缺失）' if not paths.resolve(f.path).is_dir() else ''}")
            item.setData(Qt.ItemDataRole.UserRole, f.path)
            self.folder_list.addItem(item)

    def _add_folder(self):
        d = QFileDialog.getExistingDirectory(self, "选择音频文件夹")
        if not d:
            return
        if any(f.path == d for f in self._folders):
            return
        self._folders.append(Folder(name=Path(d).name or d, path=d))
        self._refresh_folders()

    def _remove_folder(self):
        row = self.folder_list.currentRow()
        if 0 <= row < len(self._folders):
            del self._folders[row]
            self._refresh_folders()

    def _selected_extensions(self) -> List[str]:
        return [ext for ext, cb in self._ext_checks.items() if cb.isChecked()]

    def accept(self):
        name = self.name_edit.text().strip()
        file = self.file_edit.text().strip() or self._default_file()
        proj = Project(
            id=self.project.id if self.project else _slug(name),
            name=name,
            file=file,
            folders=list(self._folders),
            extensions=self._selected_extensions(),
            n_processes=self.proc_spin.value(),
            fingerprint_limit=(self.limit_spin.value() or None),
            topn=max(1, min(100, self.topn_spin.value())),
        )
        if self.project:
            proj.created_at = self.project.created_at
        errors, warnings = validate_project(proj)
        if errors:
            QMessageBox.warning(self, "无法保存", "\n".join(errors))
            return
        if warnings:
            ret = QMessageBox.question(self, "提示", "\n".join(warnings) + "\n\n仍然保存？")
            if ret != QMessageBox.StandardButton.Yes:
                return
        self.project = proj
        super().accept()


class FfmpegDialog(QDialog):
    """手动指定 ffmpeg 路径（未随包携带时使用）。"""

    def __init__(self, parent=None, current: str = ""):
        super().__init__(parent)
        self.setWindowTitle("设置 ffmpeg")
        self.setMinimumWidth(560)
        self.path = ""

        root = QVBoxLayout(self)
        tip = QLabel("未找到 ffmpeg。识别和建库需要用 ffmpeg 解码 mp3 等格式。\n"
                     "请选择 ffmpeg.exe，或它所在的 bin 目录。")
        tip.setWordWrap(True)
        root.addWidget(tip)

        row = QHBoxLayout()
        self.edit = QLineEdit(current)
        self.edit.setPlaceholderText(r"例如 C:\ffmpeg\bin\ffmpeg.exe")
        browse = QPushButton("浏览…")
        browse.clicked.connect(self._browse)
        row.addWidget(self.edit, 1)
        row.addWidget(browse)
        root.addLayout(row)

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok
                                   | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self.accept)
        buttons.rejected.connect(self.reject)
        root.addWidget(buttons)

    def _browse(self):
        start = self.edit.text().strip()
        fn, _ = QFileDialog.getOpenFileName(
            self, "选择 ffmpeg 可执行文件", start,
            "ffmpeg (ffmpeg.exe);;所有文件 (*.*)")
        if fn:
            self.edit.setText(fn)

    def accept(self):
        path = paths.normalize_ffmpeg(self.edit.text().strip())
        if not path:
            QMessageBox.warning(self, "路径无效",
                                "没有在该路径找到 ffmpeg 可执行文件。\n"
                                "请选择 ffmpeg.exe 或包含它的目录。")
            return
        self.path = path
        super().accept()


def ask_project_name(parent, title="导入数据库", default="") -> Optional[str]:
    text, ok = QInputDialog.getText(parent, title, "项目名称：", text=default)
    if not ok:
        return None
    return text.strip() or None
