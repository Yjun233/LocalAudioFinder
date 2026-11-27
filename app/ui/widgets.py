"""通用界面控件与格式化工具。"""
from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtGui import QFont, QKeySequence
from PySide6.QtWidgets import (QAbstractItemView, QApplication, QHeaderView,
                               QMenu, QPlainTextEdit, QTableWidget,
                               QTableWidgetItem)

RESULT_COLUMNS = ["歌曲", "输入匹配度", "库覆盖度", "匹配哈希数", "偏移(秒)", "SHA1"]


def human_size(n) -> str:
    n = float(n or 0)
    if n < 1024:
        return f"{int(n)} B"
    for unit in ("KB", "MB", "GB", "TB"):
        n /= 1024.0
        if n < 1024 or unit == "TB":
            return f"{n:.2f} {unit}"
    return f"{n:.2f} TB"


class LogView(QPlainTextEdit):
    def __init__(self, parent=None):
        super().__init__(parent)
        self.setReadOnly(True)
        self.setMaximumBlockCount(5000)
        self.setFont(QFont("Consolas", 9))
        self.setMinimumHeight(150)

    def line(self, text: str):
        self.appendPlainText(str(text))
        sb = self.verticalScrollBar()
        sb.setValue(sb.maximum())


class ResultsTable(QTableWidget):
    """识别结果表：支持 Ctrl+C、右键菜单复制歌名/整行/全部。"""

    def __init__(self, parent=None):
        super().__init__(0, len(RESULT_COLUMNS), parent)
        self.setHorizontalHeaderLabels(RESULT_COLUMNS)
        self.setEditTriggers(QAbstractItemView.EditTrigger.NoEditTriggers)
        self.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.setSelectionMode(QAbstractItemView.SelectionMode.ExtendedSelection)
        self.verticalHeader().setVisible(False)
        header = self.horizontalHeader()
        header.setSectionResizeMode(0, QHeaderView.ResizeMode.Stretch)
        for c in range(1, len(RESULT_COLUMNS)):
            header.setSectionResizeMode(c, QHeaderView.ResizeMode.ResizeToContents)
        self.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.customContextMenuRequested.connect(self._on_context_menu)

    # ------------------------------------------------------------ clipboard
    def _rows(self):
        rows = sorted({idx.row() for idx in self.selectedIndexes()})
        if not rows and self.currentRow() >= 0:
            rows = [self.currentRow()]
        return rows

    def _row_text(self, row, first_col=0, last_col=None):
        last_col = self.columnCount() if last_col is None else last_col
        values = []
        for col in range(first_col, last_col):
            item = self.item(row, col)
            values.append(item.text() if item is not None else "")
        return "\t".join(values)

    def copy_names(self):
        rows = self._rows()
        if rows:
            QApplication.clipboard().setText("\n".join(self._row_text(r, 0, 1) for r in rows))

    def copy_selected_rows(self):
        rows = self._rows()
        if rows:
            QApplication.clipboard().setText("\n".join(self._row_text(r) for r in rows))

    def copy_all(self):
        if self.rowCount():
            QApplication.clipboard().setText(
                "\n".join(self._row_text(r) for r in range(self.rowCount())))

    # --------------------------------------------------------------- events
    def keyPressEvent(self, event):
        if event.matches(QKeySequence.StandardKey.Copy):
            self.copy_selected_rows()
            event.accept()
            return
        if event.matches(QKeySequence.StandardKey.SelectAll):
            self.selectAll()
            event.accept()
            return
        super().keyPressEvent(event)

    def _on_context_menu(self, pos):
        index = self.indexAt(pos)
        if index.isValid() and index.row() not in self._rows():
            self.selectRow(index.row())
        if not self._rows():
            return
        menu = QMenu(self)
        act_name = menu.addAction("复制歌曲名")
        act_row = menu.addAction("复制选中行")
        act_all = menu.addAction("复制全部")
        chosen = menu.exec(self.viewport().mapToGlobal(pos))
        if chosen is act_name:
            self.copy_names()
        elif chosen is act_row:
            self.copy_selected_rows()
        elif chosen is act_all:
            self.copy_all()


def make_results_table() -> ResultsTable:
    return ResultsTable()


def fill_results(table: QTableWidget, results) -> None:
    results = results or []
    table.setRowCount(len(results))
    for row, item in enumerate(results):
        values = [
            item.get("song_name", ""),
            item.get("input_confidence", ""),
            item.get("fingerprinted_confidence", ""),
            item.get("hashes_matched_in_input", ""),
            item.get("offset_seconds", ""),
            item.get("file_sha1", ""),
        ]
        for col, value in enumerate(values):
            cell = QTableWidgetItem(str(value))
            cell.setTextAlignment(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter)
            table.setItem(row, col, cell)
    table.resizeRowsToContents()
