"""把 DejaVu 内部的 tqdm 进度桥接到引擎事件队列（零修改 DejaVu 源码）。

DejaVu 的 fingerprint_directory 使用模块级全局名 `tqdm`，因此只要在调用期间把
`dejavu.tqdm` 替换成下面的类，就能拿到逐文件进度。
"""


def make_tqdm_cls(emit, prefix: str = ""):
    class QueueTqdm:
        def __init__(self, iterable=None, total=None, desc="", unit="", **kw):
            self.iterable = iterable
            if total is not None:
                self.total = total
            elif iterable is not None:
                try:
                    self.total = len(iterable)
                except TypeError:
                    self.total = None
            else:
                self.total = None
            self.desc = desc
            self.unit = unit
            self.n = 0
            self._last = ""
            emit({"type": "progress", "done": 0, "total": self.total,
                  "current": "", "phase": "start", "prefix": prefix})

        def __enter__(self):
            return self

        def __exit__(self, *args):
            self.close()
            return False

        def update(self, n=1):
            self.n += n
            emit({"type": "progress", "done": self.n, "total": self.total,
                  "current": self._last, "phase": "running", "prefix": prefix})

        def set_postfix(self, ordered_dict=None, refresh=True, **kw):
            data = {}
            if ordered_dict:
                data.update(ordered_dict)
            data.update(kw)
            if data.get("last"):
                self._last = str(data["last"])

        def set_postfix_str(self, s):
            self._last = str(s)

        def close(self):
            emit({"type": "progress", "done": self.n, "total": self.total,
                  "current": self._last, "phase": "close", "prefix": prefix})

        def __iter__(self):
            for x in self.iterable:
                yield x
                self.update(1)

    return QueueTqdm


class TqdmBridge:
    """with TqdmBridge(emit): djv.fingerprint_directory(...)"""

    def __init__(self, emit, prefix: str = ""):
        self.emit = emit
        self.prefix = prefix
        self._orig = None

    def __enter__(self):
        import dejavu as djv_module
        self._orig = getattr(djv_module, "tqdm", None)
        djv_module.tqdm = make_tqdm_cls(self.emit, self.prefix)
        return self

    def __exit__(self, *args):
        import dejavu as djv_module
        if self._orig is not None:
            djv_module.tqdm = self._orig
        return False
