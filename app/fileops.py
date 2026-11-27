"""文件复制（带进度回调），用于把数据库复制进 data/databases/。"""
import os
import shutil
from pathlib import Path
from typing import Callable, Optional

ProgressCb = Optional[Callable[[int, int], None]]


def copy_file(src, dst, on_progress: ProgressCb = None,
              chunk: int = 8 * 1024 * 1024) -> None:
    """分块复制，先写 .part 再原子替换，失败不会留下半个目标文件。"""
    src = Path(src)
    dst = Path(dst)
    if src.resolve() == dst.resolve():
        return
    dst.parent.mkdir(parents=True, exist_ok=True)
    total = src.stat().st_size
    done = 0
    tmp = dst.with_name(dst.name + ".part")
    try:
        with open(src, "rb") as fsrc, open(tmp, "wb") as fdst:
            while True:
                buf = fsrc.read(chunk)
                if not buf:
                    break
                fdst.write(buf)
                done += len(buf)
                if on_progress:
                    on_progress(done, total)
        shutil.copystat(src, tmp)
        os.replace(tmp, dst)
    except BaseException:
        try:
            tmp.unlink(missing_ok=True)
        except Exception:
            pass
        raise
    if on_progress and total == 0:
        on_progress(0, 0)
