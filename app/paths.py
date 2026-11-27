"""项目路径与依赖引导。

必须在导入 dejavu / matplotlib 之前调用 bootstrap()：
  - 强制 matplotlib 使用 Agg 后端（dejavu 的 fingerprint.py 在模块顶层 import pyplot）
  - 源码运行时把 vendor/ 加入 sys.path；打包运行时 dejavu 已随 exe 一起冻结

ffmpeg 不再随包携带：优先使用 config.json 里用户指定的路径，否则用系统 PATH。
找不到时由界面提示用户手动选择。
"""
import os
import shutil
import sys
from pathlib import Path


def _app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


ROOT = _app_root()
VENDOR_DIR = ROOT / "vendor"
DATA_DIR = ROOT / "data"
DATABASES_DIR = DATA_DIR / "databases"
CAPTURES_DIR = DATA_DIR / "captures"
LOGS_DIR = DATA_DIR / "logs"
CONFIG_PATH = ROOT / "config.json"

FFMPEG_PATH = ""


def bootstrap():
    os.environ.setdefault("MPLBACKEND", "Agg")
    if not getattr(sys, "frozen", False):
        vendor = str(VENDOR_DIR)
        if vendor not in sys.path:
            sys.path.insert(0, vendor)
        existing = os.environ.get("PYTHONPATH", "")
        if vendor not in existing.split(os.pathsep):
            os.environ["PYTHONPATH"] = vendor + (os.pathsep + existing if existing else "")
    _hide_subprocess_windows()
    for d in (DATA_DIR, DATABASES_DIR, CAPTURES_DIR, LOGS_DIR):
        d.mkdir(parents=True, exist_ok=True)


def _hide_subprocess_windows():
    """windowed exe 里 pydub 调 ffmpeg 会闪控制台窗口，默认加 CREATE_NO_WINDOW。"""
    if os.name != "nt" or not getattr(sys, "frozen", False):
        return
    import subprocess
    if getattr(subprocess.Popen, "_laf_no_window", False):
        return
    original = subprocess.Popen

    def patched(*args, **kwargs):
        kwargs.setdefault("creationflags", subprocess.CREATE_NO_WINDOW)
        return original(*args, **kwargs)

    patched._laf_no_window = True
    subprocess.Popen = patched


def normalize_ffmpeg(value) -> str:
    """接受 ffmpeg.exe 路径或它所在的目录，返回可执行文件绝对路径；无效返回空串。"""
    if not value:
        return ""
    p = Path(os.path.expandvars(str(value))).expanduser()
    exe = "ffmpeg.exe" if os.name == "nt" else "ffmpeg"
    cand = (p / exe) if p.is_dir() else p
    try:
        if cand.is_file():
            return str(cand.resolve())
    except OSError:
        pass
    return ""


def set_ffmpeg(value) -> bool:
    """应用用户指定的 ffmpeg（加入 PATH 并设置 pydub 的 converter）。"""
    global FFMPEG_PATH
    path = normalize_ffmpeg(value)
    if not path:
        return False
    FFMPEG_PATH = path
    bin_dir = str(Path(path).parent)
    current = os.environ.get("PATH", "")
    if bin_dir not in current.split(os.pathsep):
        os.environ["PATH"] = bin_dir + (os.pathsep + current if current else "")
    try:
        from pydub import AudioSegment
        AudioSegment.converter = path
        probe = Path(path).with_name("ffprobe.exe" if os.name == "nt" else "ffprobe")
        if probe.is_file():
            AudioSegment.ffprobe = str(probe)
    except Exception:
        pass
    return True


def ffmpeg_available() -> str:
    """当前可用的 ffmpeg 路径：配置过的优先，否则从系统 PATH 找。"""
    if FFMPEG_PATH and Path(FFMPEG_PATH).is_file():
        return FFMPEG_PATH
    return shutil.which("ffmpeg") or ""


def resolve(path: str) -> Path:
    """把配置里的路径解析为绝对路径：支持相对项目根、~、%ENV%。"""
    p = os.path.expandvars(os.path.expanduser(str(path)))
    q = Path(p)
    if not q.is_absolute():
        q = ROOT / q
    return q.resolve()


def portable(path) -> str:
    """项目内的路径尽量存成相对项目根的 POSIX 形式，便于整体搬迁。"""
    p = Path(path).resolve()
    try:
        return p.relative_to(ROOT).as_posix()
    except ValueError:
        return str(p)
