"""后台任务封装：fn(emit) 在子线程运行，事件在 GUI 线程通过 QTimer 派发。"""
from __future__ import annotations

import queue
import threading
import traceback
from typing import Callable, Optional

from PySide6.QtCore import QObject, QTimer

DONE = "__task_done__"


class Task(QObject):
    def __init__(self, fn: Callable[[Callable[[dict], None]], None],
                 on_event: Callable[[dict], None],
                 on_done: Optional[Callable[[], None]] = None,
                 parent=None):
        super().__init__(parent)
        self._fn = fn
        self._on_event = on_event
        self._on_done = on_done
        self._queue: "queue.Queue[dict]" = queue.Queue()
        self._timer = QTimer(self)
        self._timer.setInterval(100)
        self._timer.timeout.connect(self._drain)
        self._thread = threading.Thread(target=self._run, daemon=True)
        self.finished = False
        self.failed = False

    # 子线程里调用
    def emit(self, event: dict):
        self._queue.put(event)

    def _run(self):
        try:
            self._fn(self.emit)
        except Exception as e:
            traceback.print_exc()
            self._queue.put({"type": "error", "msg": f"{type(e).__name__}: {e}"})
        finally:
            self._queue.put({"type": DONE})

    def start(self):
        self._thread.start()
        self._timer.start()

    def _drain(self):
        while True:
            try:
                event = self._queue.get_nowait()
            except queue.Empty:
                break
            if event.get("type") == DONE:
                self._timer.stop()
                self.finished = True
                if self._on_done:
                    self._on_done()
                continue
            if event.get("type") == "error":
                self.failed = True
            try:
                self._on_event(event)
            except Exception:
                traceback.print_exc()
