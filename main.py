"""LocalAudioFinder 桌面版入口。

注意：DejaVu 建库使用 multiprocessing.Pool，Windows 下子进程会重新导入本模块，
因此必须保留 __main__ 保护与 freeze_support()，且模块顶层不能有创建窗口等副作用。

打包后的验证：LocalAudioFinder.exe --selfcheck
  会在临时目录里建库 + 识别 + 解码 mp3，结果写入 exe 旁边的 selftest.log，退出码 0/1。
"""
import multiprocessing
import os
import sys

os.environ.setdefault("MPLBACKEND", "Agg")  # 必须在导入 dejavu（内部 import pyplot）之前

import app.paths as paths  # noqa: E402
from app.paths import bootstrap  # noqa: E402

bootstrap()

from app.version import __version__  # noqa: E402


def _redirect_frozen_streams():
    """windowed exe 没有控制台，把 stdout/stderr 落到 data/logs/app.log 方便排错。"""
    if not getattr(sys, "frozen", False):
        return
    try:
        paths.LOGS_DIR.mkdir(parents=True, exist_ok=True)
        stream = open(paths.LOGS_DIR / "app.log", "a", encoding="utf-8", buffering=1)
        sys.stdout = stream
        sys.stderr = stream
    except Exception:
        pass


def _make_tone(path, seconds=8, sr=44100):
    import numpy as np
    import wave

    t = np.linspace(0, seconds, sr * seconds, endpoint=False)
    sig = (np.sin(2 * np.pi * 440 * t) * 0.5 * 32767).astype(np.int16)
    with wave.open(str(path), "wb") as wf:
        wf.setnchannels(1)
        wf.setsampwidth(2)
        wf.setframerate(sr)
        wf.writeframes(sig.tobytes())


def _selfcheck() -> int:
    """打包产物自检：多进程建库、vendor 内嵌的 DejaVu、ffmpeg 解码链路。"""
    import json
    import shutil
    import subprocess
    import tempfile
    import traceback
    from pathlib import Path

    log_path = paths.ROOT / "selftest.log"

    def log(msg):
        line = f"[selfcheck] {msg}"
        try:
            print(line, flush=True)
        except Exception:
            pass
        try:
            with open(log_path, "a", encoding="utf-8") as f:
                f.write(line + "\n")
        except Exception:
            pass

    try:
        log_path.unlink()
    except Exception:
        pass

    log(f"root={paths.ROOT}")
    log(f"version={__version__}")
    log(f"frozen={getattr(sys, 'frozen', False)}  executable={sys.executable}")

    work = None
    try:
        import dejavu  # noqa: F401  验证内嵌的 DejaVu 可导入
        log(f"dejavu import OK: {getattr(dejavu, '__file__', '?')}")

        from app.config import AppConfig, Folder, Project
        from app.engine import Engine

        cfg = AppConfig.load()
        if cfg.ffmpeg_path:
            paths.set_ffmpeg(cfg.ffmpeg_path)
        ffmpeg = paths.ffmpeg_available()
        log(f"ffmpeg={ffmpeg or '(未配置)'}")
        if not ffmpeg:
            raise RuntimeError("找不到 ffmpeg：请先在程序里点「ffmpeg…」设置路径")
        log(f"ffprobe={shutil.which('ffprobe')}")

        try:
            import pyaudiowpatch  # noqa: F401  验证系统声音捕获的原生扩展可用
            log(f"pyaudiowpatch OK: {getattr(pyaudiowpatch, '__version__', '?')}")
        except Exception as e:
            log(f"pyaudiowpatch FAIL: {e!r}")
            raise

        work = Path(tempfile.mkdtemp(prefix="laf_frozen_"))
        audio = work / "audio"
        audio.mkdir()
        tone = audio / "tone.wav"
        _make_tone(tone)
        log("测试音频已生成")

        cfg = AppConfig(path=work / "config.json")
        proj = Project(id="t", name="T", file=str(work / "t.db"),
                       folders=[Folder("audio", str(audio))],
                       extensions=[".wav"], n_processes=2)
        cfg.add_project(proj)
        cfg.save()

        engine = Engine()
        events = []
        engine.build(proj, events.append)  # 走真实的多进程建库路径
        st = engine.status(proj)
        log(f"build: songs={st['songs']} fingerprints={st['fingerprints']} "
            f"db={st['db_path']}")
        assert st["songs"] == 1 and st["fingerprints"] > 0, "建库结果异常"

        res = engine.identify(proj, str(tone))
        top = (res.get("results") or [{}])[0]
        log(f"identify: {top.get('song_name')} confidence={top.get('input_confidence')}")
        assert top.get("song_name") == "tone", "识别结果不符"

        mp3 = work / "tone.mp3"
        cmd = [ffmpeg, "-y", "-i", str(tone), "-b:a", "320k", str(mp3)]
        kwargs = {"check": True, "capture_output": True}
        if os.name == "nt":
            kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
        subprocess.run(cmd, **kwargs)
        assert mp3.exists() and mp3.stat().st_size > 0, "mp3 生成失败"

        from pydub import AudioSegment
        seg = AudioSegment.from_file(str(mp3))
        log(f"mp3 decoded: {len(seg)} ms  (ffmpeg 解码链路 OK)")
        assert len(seg) > 1000, "mp3 解码结果异常"

        log("SELFTEST PASS")
        return 0
    except Exception as e:
        log("SELFTEST FAIL: " + repr(e))
        log(traceback.format_exc())
        return 1
    finally:
        if work is not None:
            shutil.rmtree(work, ignore_errors=True)


def main():
    multiprocessing.freeze_support()
    _redirect_frozen_streams()
    if "--selfcheck" in sys.argv:
        sys.exit(_selfcheck())

    from PySide6.QtWidgets import QApplication

    from app.ui.main_window import MainWindow

    app = QApplication(sys.argv)
    app.setApplicationName("LocalAudioFinder")
    app.setApplicationDisplayName("LocalAudioFinder")
    win = MainWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    multiprocessing.freeze_support()
    main()
