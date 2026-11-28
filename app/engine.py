"""DejaVu 引擎封装：项目切换、状态查询、建库、重建、识别、听。

设计要点：
  - DejaVu 实例按项目缓存；切换项目 / 建库完成后丢弃缓存（它内部缓存了已指纹化集合）。
  - 长任务互斥：建库 / 重建 / 听 任一运行中，其它任务直接拒绝。
  - 所有函数在后台线程执行，通过 emit(dict) 推送进度事件，绝不触碰 Qt 控件。
"""
from __future__ import annotations

import os
import threading
import time
from collections import defaultdict
from typing import Callable, List, Optional

from . import paths
from .config import Project
from .progress import TqdmBridge

Emit = Callable[[dict], None]


def _status(msg: str, phase: str = "info") -> dict:
    return {"type": "status", "msg": msg, "phase": phase}


def _jsonable(obj):
    if isinstance(obj, dict):
        return {k: _jsonable(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_jsonable(v) for v in obj]
    if hasattr(obj, "item"):
        try:
            return obj.item()
        except Exception:
            pass
    return obj


class Engine:
    def __init__(self):
        self._lock = threading.Lock()
        self._io = threading.Lock()  # 串行化所有数据库读写，避免统计与建库争用
        self._busy: Optional[str] = None
        self._dejavu = None
        self._dejavu_project: Optional[str] = None

    # ------------------------------------------------------------------ busy
    @property
    def busy(self) -> Optional[str]:
        return self._busy

    def _begin(self, label: str):
        with self._lock:
            if self._busy:
                raise RuntimeError(f"已有任务在运行：{self._busy}，请等待其结束。")
            self._busy = label
        self._io.acquire()

    def _end(self):
        try:
            self._io.release()
        except RuntimeError:
            pass
        with self._lock:
            self._busy = None

    # --------------------------------------------------------------- dejavu
    def drop_cache(self):
        self._dejavu = None
        self._dejavu_project = None

    def _dejavu_for(self, project: Project):
        if self._dejavu is not None and self._dejavu_project == project.id:
            return self._dejavu
        db = project.db_path()
        db.parent.mkdir(parents=True, exist_ok=True)
        cfg = {"database": {"file": str(db)}, "database_type": "sqlite",
               "topn": max(1, min(100, int(project.topn or 10)))}
        if project.fingerprint_limit:
            cfg["fingerprint_limit"] = int(project.fingerprint_limit)
        from dejavu import Dejavu
        djv = Dejavu(cfg)
        self._dejavu, self._dejavu_project = djv, project.id
        return djv

    # --------------------------------------------------------------- status
    def status(self, project: Project, counts: bool = True) -> dict:
        db = project.db_path()
        info = {
            "db_path": str(db),
            "db_exists": db.exists(),
            "db_size": db.stat().st_size if db.exists() else 0,
            "songs": 0,
            "fingerprints": 0,
            "folders": [
                {"name": f.name, "path": str(paths.resolve(f.path)),
                 "exists": paths.resolve(f.path).is_dir()}
                for f in project.folders
            ],
            "ffmpeg": bool(paths.ffmpeg_available()),
            "ffmpeg_path": paths.ffmpeg_available(),
            "error": None,
        }
        if counts and info["db_exists"]:
            if not self._io.acquire(timeout=1.5):
                info["error"] = "数据库正忙，请稍后刷新"
                return info
            try:
                djv = self._dejavu_for(project)
                info["songs"] = djv.db.get_num_songs()
                info["fingerprints"] = djv.db.get_num_fingerprints()
            except Exception as e:
                info["error"] = str(e)
            finally:
                self._io.release()
        return info

    # ---------------------------------------------------------------- build
    def build(self, project: Project, emit: Emit) -> dict:
        self._begin("建库")
        try:
            djv = self._dejavu_for(project)
            folders = self._existing_folders(project, emit)
            if not folders:
                raise RuntimeError("项目没有可用的音频文件夹，请先在「项目」页添加。")
            emit(_status(f"开始建库：{project.name}（{len(folders)} 个文件夹，"
                         f"格式 {'/'.join(project.extensions)}）", "start"))
            for i, folder in enumerate(folders, 1):
                emit(_status(f"[{i}/{len(folders)}] 指纹化：{folder}"))
                with TqdmBridge(emit, prefix=f"{i}/{len(folders)}"):
                    djv.fingerprint_directory(str(folder), project.extensions,
                                              project.n_processes)
            songs = djv.db.get_num_songs()
            fps = djv.db.get_num_fingerprints()
            emit({"type": "done", "songs": songs, "fingerprints": fps,
                  "msg": f"建库完成：{songs} 首 / {fps} 条指纹"})
            return {"songs": songs, "fingerprints": fps}
        finally:
            self.drop_cache()
            self._end()

    # -------------------------------------------------------------- rebuild
    def rebuild(self, project: Project, emit: Emit, dry_run: bool = False) -> dict:
        """以项目文件夹的并集为唯一权威重建数据库（可选只预检不改动）。"""
        self._begin("预检" if dry_run else "重建")
        try:
            folders = self._existing_folders(project, emit)
            if not folders:
                raise RuntimeError("项目没有可用的音频文件夹，请先在「项目」页添加。")

            db_existed = project.db_path().exists()
            djv = self._dejavu_for(project) if (db_existed or not dry_run) else None

            from dejavu.logic.decoder import find_files, unique_hash
            from dejavu.config.settings import FIELD_FILE_SHA1, FIELD_SONG_ID

            emit(_status("正在扫描音频文件夹……"))
            files: List[str] = []
            seen = set()
            for folder in folders:
                for p, _ext in find_files(str(folder), project.extensions):
                    key = os.path.normcase(os.path.abspath(p))
                    if key not in seen:
                        seen.add(key)
                        files.append(p)
            emit(_status(f"文件夹内音频文件：{len(files)} 个"))

            current_hashes = {}
            for i, p in enumerate(files, 1):
                try:
                    current_hashes[unique_hash(p)] = p
                except Exception as e:
                    emit(_status(f"跳过（读取失败）：{p}（{e}）", "warn"))
                if i % 200 == 0:
                    emit(_status(f"扫描文件 {i}/{len(files)}"))
            emit(_status(f"目录内有效内容指纹（去重后）：{len(current_hashes)} 个"))

            db_songs = djv.db.get_songs() if djv is not None else []
            emit(_status(f"库内已指纹化歌曲：{len(db_songs)} 首"))

            hash_to_songs = defaultdict(list)
            for s in db_songs:
                hash_to_songs[s[FIELD_FILE_SHA1]].append(s)

            stale_ids, dup_ids = [], []
            for h, songs in hash_to_songs.items():
                if h not in current_hashes:
                    stale_ids.extend(s[FIELD_SONG_ID] for s in songs)
                elif len(songs) > 1:
                    ids = sorted(s[FIELD_SONG_ID] for s in songs)
                    dup_ids.extend(ids[1:])

            db_hash_set = {s[FIELD_FILE_SHA1] for s in db_songs}
            new_files = [p for h, p in current_hashes.items() if h not in db_hash_set]

            summary = (f"残留（库有目录无）：{len(stale_ids)} 首；"
                       f"重复冗余：{len(dup_ids)} 首；"
                       f"新增/变更待补录：{len(new_files)} 个")
            emit(_status(summary))

            stats = {"stale": len(stale_ids), "dup": len(dup_ids),
                     "new": len(new_files), "db": len(db_songs),
                     "dir_unique": len(current_hashes)}

            if dry_run:
                emit(_status("（预检）未做任何修改。"))
                emit({"type": "done", "dry_run": True, **stats,
                      "msg": f"预检完成：{summary}"})
                return stats

            to_delete = stale_ids + dup_ids
            if to_delete:
                emit(_status(f"正在清除 {len(stale_ids)} 首残留 + {len(dup_ids)} 首重复冗余……"))
                with djv.db.cursor() as cur:
                    ph = ", ".join(["?"] * len(to_delete))
                    cur.execute(f"DELETE FROM fingerprints WHERE song_id IN ({ph})", to_delete)
                    cur.execute(f"DELETE FROM songs WHERE song_id IN ({ph})", to_delete)

            # 清理孤儿指纹（song_id 已不存在），历史上中断的建库可能留下
            with djv.db.cursor() as cur:
                cur.execute(
                    f"DELETE FROM fingerprints WHERE {FIELD_SONG_ID} NOT IN "
                    f"(SELECT {FIELD_SONG_ID} FROM songs)")
                orphan = cur.rowcount or 0
            if orphan:
                emit(_status(f"清理孤儿指纹：{orphan} 条"))

            emit(_status("开始增量补录（新文件 / 被修改的文件）……"))
            before = djv.db.get_num_songs()
            for i, folder in enumerate(folders, 1):
                emit(_status(f"[{i}/{len(folders)}] 增量指纹化：{folder}"))
                with TqdmBridge(emit, prefix=f"{i}/{len(folders)}"):
                    djv.fingerprint_directory(str(folder), project.extensions,
                                              project.n_processes)
            after = djv.db.get_num_songs()
            fps = djv.db.get_num_fingerprints()
            emit({"type": "done", "before": before, "after": after,
                  "songs": after, "fingerprints": fps,
                  "msg": f"重建完成：歌曲 {before} → {after}，指纹 {fps} 条"})
            return {"before": before, "after": after, "fingerprints": fps}
        finally:
            self.drop_cache()
            self._end()

    # ------------------------------------------------------------- identify
    def identify(self, project: Project, path: str) -> dict:
        self._begin("识别")
        try:
            return self._recognize(project, path)
        finally:
            self._end()

    def _recognize(self, project: Project, path: str) -> dict:
        if not os.path.isfile(path):
            raise RuntimeError(f"文件不存在：{path}")
        djv = self._dejavu_for(project)
        from dejavu.logic.recognizer.file_recognizer import FileRecognizer
        return _jsonable(djv.recognize(FileRecognizer, path) or {})

    # --------------------------------------------------------------- listen
    def listen(self, project: Project, seconds: int, emit: Emit) -> dict:
        self._begin("听")
        try:
            from .capture import capture

            out = paths.CAPTURES_DIR / "capture.wav"
            emit(_status(f"准备捕获系统声音（{seconds} 秒）……", "prepare"))
            state = {}

            def _cap():
                try:
                    capture(seconds=seconds, output_path=str(out))
                except Exception as e:  # 子线程异常必须在此接住
                    state["err"] = str(e)

            th = threading.Thread(target=_cap, daemon=True)
            th.start()
            start = time.monotonic()
            while th.is_alive():
                remain = max(0, int(seconds - (time.monotonic() - start)))
                emit({"type": "countdown", "remaining": remain, "total": seconds})
                time.sleep(0.2)
            th.join()
            if state.get("err"):
                raise RuntimeError(f"音频捕获失败：{state['err']}")

            emit(_status("录制完成，正在识别……", "identify"))
            res = self._recognize(project, str(out))
            emit({"type": "result", "result": res})
            emit({"type": "done", "msg": "识别完成",
                  "results": res.get("results", [])})
            return res
        finally:
            self._end()

    # -------------------------------------------------------------- helpers
    def _existing_folders(self, project: Project, emit: Optional[Emit] = None) -> List[str]:
        ok = []
        for f in project.folders:
            p = paths.resolve(f.path)
            if p.is_dir():
                ok.append(str(p))
            elif emit:
                emit(_status(f"跳过不存在的文件夹：{p}", "warn"))
        return ok
