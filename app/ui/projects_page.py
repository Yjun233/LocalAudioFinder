"""「项目」页：项目的增删改、建库对象（多个音频文件夹）、旧配置/旧数据库导入。"""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QDialog, QFileDialog,
                               QGroupBox, QHBoxLayout, QHeaderView, QLabel,
                               QListWidget, QListWidgetItem, QMessageBox,
                               QPushButton, QSpinBox, QTableWidget,
                               QTableWidgetItem, QVBoxLayout, QWidget)

from .. import paths
from ..config import KNOWN_EXTENSIONS, Folder, _slug
from .dialogs import ProjectDialog, ask_project_name, copy_file_with_progress
from .widgets import human_size


class ProjectsPage(QWidget):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self._updating = False
        self._build_ui()

    # ------------------------------------------------------------------ UI
    def _build_ui(self):
        root = QVBoxLayout(self)

        # 项目列表
        box = QGroupBox("项目（一个项目 = 一个数据库）")
        box_layout = QVBoxLayout(box)
        self.table = QTableWidget(0, 5)
        self.table.setHorizontalHeaderLabels(["名称", "数据库文件", "大小", "文件夹", "状态"])
        self.table.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.table.verticalHeader().setVisible(False)
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        for c in (2, 3, 4):
            header.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.table.itemSelectionChanged.connect(self._on_table_selection)
        box_layout.addWidget(self.table)

        row = QHBoxLayout()
        self.btn_new = QPushButton("新建项目…")
        self.btn_new.clicked.connect(self.create_project)
        self.btn_edit = QPushButton("编辑…")
        self.btn_edit.clicked.connect(self.edit_project)
        self.btn_del = QPushButton("删除")
        self.btn_del.clicked.connect(self.delete_project)
        self.btn_import_db = QPushButton("导入已有数据库…")
        self.btn_import_db.clicked.connect(self.import_database)
        for btn in (self.btn_new, self.btn_edit, self.btn_del, self.btn_import_db):
            row.addWidget(btn)
        row.addStretch(1)
        box_layout.addLayout(row)
        root.addWidget(box)

        # 建库对象
        self.folder_box = QGroupBox("建库对象（当前项目的音频文件夹；重建时取并集）")
        fl = QVBoxLayout(self.folder_box)
        self.active_label = QLabel("当前项目：—")
        self.active_label.setStyleSheet("font-weight: 600;")
        fl.addWidget(self.active_label)

        self.folder_list = QListWidget()
        self.folder_list.setMinimumHeight(110)
        fl.addWidget(self.folder_list)

        frow = QHBoxLayout()
        self.btn_add_folder = QPushButton("添加文件夹…")
        self.btn_add_folder.clicked.connect(self.add_folder)
        self.btn_rm_folder = QPushButton("移除选中")
        self.btn_rm_folder.clicked.connect(self.remove_folder)
        self.btn_open_folder = QPushButton("在资源管理器中打开")
        self.btn_open_folder.clicked.connect(self.open_folder)
        frow.addWidget(self.btn_add_folder)
        frow.addWidget(self.btn_rm_folder)
        frow.addWidget(self.btn_open_folder)
        frow.addStretch(1)
        fl.addLayout(frow)

        # 格式
        ext_row = QHBoxLayout()
        ext_row.addWidget(QLabel("音频格式："))
        self._ext_checks = {}
        for ext in KNOWN_EXTENSIONS:
            cb = QCheckBox(ext)
            cb.toggled.connect(self._on_ext_changed)
            self._ext_checks[ext] = cb
            ext_row.addWidget(cb)
        ext_row.addStretch(1)
        fl.addLayout(ext_row)

        # 参数
        param_row = QHBoxLayout()
        param_row.addWidget(QLabel("并行进程数："))
        self.proc_spin = QSpinBox()
        self.proc_spin.setRange(1, 32)
        self.proc_spin.valueChanged.connect(self._on_params_changed)
        param_row.addWidget(self.proc_spin)
        param_row.addSpacing(16)
        param_row.addWidget(QLabel("只指纹化前："))
        self.limit_spin = QSpinBox()
        self.limit_spin.setRange(0, 7200)
        self.limit_spin.setSpecialValueText("整首")
        self.limit_spin.setSuffix(" 秒")
        self.limit_spin.valueChanged.connect(self._on_params_changed)
        param_row.addWidget(self.limit_spin)
        param_row.addSpacing(16)
        param_row.addWidget(QLabel("结果条数："))
        self.topn_spin = QSpinBox()
        self.topn_spin.setRange(1, 100)
        self.topn_spin.valueChanged.connect(self._on_params_changed)
        param_row.addWidget(self.topn_spin)
        param_row.addStretch(1)
        fl.addLayout(param_row)

        hint = QLabel("提示：这些修改会自动保存。重建库会以本页所有文件夹的并集为准，"
                      "删除数据库中不在这些文件夹里的歌曲指纹。")
        hint.setWordWrap(True)
        hint.setStyleSheet("color: #888;")
        fl.addWidget(hint)
        root.addWidget(self.folder_box)
        root.addStretch(1)

    # -------------------------------------------------------------- refresh
    def refresh(self):
        cfg = self.main.cfg
        self._updating = True
        try:
            self.table.setRowCount(len(cfg.projects))
            active_row = -1
            for row, p in enumerate(cfg.projects):
                db = p.db_path()
                exists = db.exists()
                size = human_size(db.stat().st_size) if exists else "—"
                values = [p.name, str(db), size, f"{len(p.folders)} 个",
                          "数据库已存在" if exists else "未建库"]
                for col, value in enumerate(values):
                    item = QTableWidgetItem(str(value))
                    if col == 0:
                        item.setData(Qt.ItemDataRole.UserRole, p.id)
                    self.table.setItem(row, col, item)
                if p.id == cfg.active_project:
                    active_row = row
            if active_row >= 0:
                self.table.selectRow(active_row)
            else:
                self.table.clearSelection()
        finally:
            self._updating = False
        self._refresh_active()

    def _refresh_active(self):
        cfg = self.main.cfg
        p = cfg.active()
        has = p is not None
        for w in (self.btn_edit, self.btn_del, self.btn_add_folder,
                  self.btn_rm_folder, self.btn_open_folder,
                  self.proc_spin, self.limit_spin):
            w.setEnabled(has)
        for cb in self._ext_checks.values():
            cb.setEnabled(has)
        self.folder_list.clear()
        if not has:
            self.active_label.setText("当前项目：—（请先新建或导入项目）")
            return

        self.active_label.setText(f"当前项目：{p.name}    ·    数据库：{p.db_path()}")
        for f in p.folders:
            exists = paths.resolve(f.path).is_dir()
            item = QListWidgetItem(f"{f.path}" + ("" if exists else "    （缺失）"))
            item.setData(Qt.ItemDataRole.UserRole, f.path)
            self.folder_list.addItem(item)

        self.proc_spin.blockSignals(True)
        self.proc_spin.setValue(max(1, int(p.n_processes or 1)))
        self.proc_spin.blockSignals(False)
        self.limit_spin.blockSignals(True)
        self.limit_spin.setValue(int(p.fingerprint_limit or 0))
        self.limit_spin.blockSignals(False)
        self.topn_spin.blockSignals(True)
        self.topn_spin.setValue(int(p.topn or 10))
        self.topn_spin.blockSignals(False)
        for ext, cb in self._ext_checks.items():
            cb.blockSignals(True)
            cb.setChecked(ext in p.extensions)
            cb.blockSignals(False)

    def set_running(self, running: bool):
        self._refresh_active()
        if running:
            for w in (self.btn_new, self.btn_edit, self.btn_del,
                      self.btn_import_db,
                      self.btn_add_folder, self.btn_rm_folder,
                      self.btn_open_folder, self.proc_spin, self.limit_spin,
                      self.topn_spin, self.table):
                w.setEnabled(False)
            for cb in self._ext_checks.values():
                cb.setEnabled(False)
        else:
            for btn in (self.btn_new, self.btn_import_db):
                btn.setEnabled(True)
            self.table.setEnabled(True)

    # ------------------------------------------------------------ selection
    def _on_table_selection(self):
        if self._updating:
            return
        row = self.table.currentRow()
        if row < 0:
            return
        item = self.table.item(row, 0)
        if item is None:
            return
        pid = item.data(Qt.ItemDataRole.UserRole)
        if pid and pid != self.main.cfg.active_project:
            self.main.activate_project(pid)

    # ------------------------------------------------------------- actions
    def create_project(self):
        if self.main.engine.busy:
            return
        dlg = ProjectDialog(self)
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.project:
            return
        default_file = f"data/databases/{_slug(dlg.project.name)}.db"
        proj = self.main.cfg.add_project(dlg.project)
        if proj.file == default_file:
            proj.file = f"data/databases/{proj.id}.db"
        self.main.cfg.active_project = proj.id
        self.main.cfg.save()
        self.main.engine.drop_cache()
        self.main.refresh_all()

    def edit_project(self):
        p = self.main.cfg.active()
        if not p or self.main.engine.busy:
            return
        dlg = ProjectDialog(self, p)
        if dlg.exec() != QDialog.DialogCode.Accepted or not dlg.project:
            return
        new = dlg.project
        new.id = p.id
        new.created_at = p.created_at
        cfg = self.main.cfg
        idx = cfg.projects.index(p)
        cfg.projects[idx] = new
        cfg.save()
        self.main.engine.drop_cache()
        self.main.refresh_all()

    def delete_project(self):
        p = self.main.cfg.active()
        if not p or self.main.engine.busy:
            return
        shared = any(o.id != p.id and o.db_path() == p.db_path()
                     for o in self.main.cfg.projects)
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Icon.Question)
        box.setWindowTitle("删除项目")
        box.setText(f"删除项目「{p.name}」？")
        box.setInformativeText("「仅移除项目」不会删除数据库文件。")
        b_keep = box.addButton("仅移除项目", QMessageBox.ButtonRole.AcceptRole)
        b_del = box.addButton("移除并删除数据库文件", QMessageBox.ButtonRole.DestructiveRole)
        b_cancel = box.addButton(QMessageBox.StandardButton.Cancel)
        box.exec()
        clicked = box.clickedButton()
        if clicked == b_cancel or clicked not in (b_keep, b_del):
            return
        delete_db = clicked == b_del
        if delete_db and shared:
            QMessageBox.warning(self, "无法删除数据库",
                                "该数据库还被其它项目使用，已改为仅移除项目。")
            delete_db = False
        self.main.cfg.remove_project(p.id, delete_db=delete_db)
        self.main.cfg.save()
        self.main.engine.drop_cache()
        self.main.refresh_all()

    def add_folder(self):
        p = self.main.cfg.active()
        if not p or self.main.engine.busy:
            return
        d = QFileDialog.getExistingDirectory(self, "选择音频文件夹")
        if not d:
            return
        if any(paths.resolve(f.path) == paths.resolve(d) for f in p.folders):
            return
        p.folders.append(Folder(name=Path(d).name or d, path=d))
        self.main.cfg.save()
        self._refresh_active()
        self.main.refresh_status()

    def remove_folder(self):
        p = self.main.cfg.active()
        if not p or self.main.engine.busy:
            return
        row = self.folder_list.currentRow()
        if 0 <= row < len(p.folders):
            del p.folders[row]
            self.main.cfg.save()
            self._refresh_active()
            self.main.refresh_status()

    def open_folder(self):
        row = self.folder_list.currentRow()
        if row < 0:
            return
        item = self.folder_list.item(row)
        target = paths.resolve(item.data(Qt.ItemDataRole.UserRole))
        if target.is_dir():
            import os
            os.startfile(str(target))

    def _on_ext_changed(self, _checked):
        p = self.main.cfg.active()
        if not p or self._updating:
            return
        exts = [e for e, cb in self._ext_checks.items() if cb.isChecked()]
        if not exts:
            # 至少保留一种格式：把刚取消的勾回来
            sender = self.sender()
            if isinstance(sender, QCheckBox):
                sender.blockSignals(True)
                sender.setChecked(True)
                sender.blockSignals(False)
            return
        p.extensions = exts
        self.main.cfg.save()

    def _on_params_changed(self, _value):
        p = self.main.cfg.active()
        if not p or self._updating:
            return
        p.n_processes = self.proc_spin.value()
        p.fingerprint_limit = self.limit_spin.value() or None
        p.topn = max(1, min(100, self.topn_spin.value()))
        self.main.cfg.save()
        self.main.engine.drop_cache()

    # -------------------------------------------------------------- imports
    def import_database(self):
        if self.main.engine.busy:
            return
        fn, _ = QFileDialog.getOpenFileName(self, "选择已有 DejaVu 数据库",
                                            str(paths.DATABASES_DIR),
                                            "SQLite 数据库 (*.db);;所有文件 (*.*)")
        if not fn:
            return
        src = Path(fn)
        name = ask_project_name(self, "导入已有数据库", src.stem)
        if not name:
            return
        dst = paths.DATABASES_DIR / src.name
        if dst.resolve() != src.resolve():
            if dst.exists():
                ret = QMessageBox.question(self, "目标已存在", f"{dst} 已存在，是否覆盖？")
                if ret != QMessageBox.StandardButton.Yes:
                    return
            if not copy_file_with_progress(self, src, dst):
                return
            db_ref = paths.portable(dst)
        else:
            db_ref = paths.portable(src)

        cfg = self.main.cfg
        proj = cfg.make_project(name, db_file=db_ref)
        proj = cfg.add_project(proj)
        cfg.active_project = proj.id
        cfg.save()
        self.main.engine.drop_cache()
        self.main.refresh_all()
        QMessageBox.information(self, "导入完成",
                                "数据库已导入。\n"
                                "DejaVu 数据库不记录音频来源路径，请在下方为该项目的"
                                "「建库对象」添加音频文件夹，才能继续建库/重建。")
