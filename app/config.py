"""配置与项目模型。

一个「项目」= 一个 .db 文件 + 若干音频文件夹（建库对象）。
项目之间互相独立，可随时切换；同一项目的多个文件夹在重建时取并集。

配置文件 config.json（v2）：
{
  "version": 2,
  "active_project": "endfield",
  "capture": {"seconds": 12},
  "projects": [
    {
      "id": "endfield",
      "name": "Endfield",
      "file": "data/databases/dejavu_endfield.db",
      "folders": [{"name": "Music", "path": "D:/Music/Library"}],
      "extensions": [".mp3"],
      "n_processes": 4,
      "fingerprint_limit": null,
      "created_at": "2026-11-26 10:00:00"
    }
  ]
}

旧版 audio-tool 的 config.json（含 audio_library / database.file）会在加载时自动迁移。
"""
from __future__ import annotations

import json
import os
import re
import shutil
import uuid
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Tuple

from . import paths

DEFAULT_EXTENSIONS = [".mp3", ".flac", ".wav", ".m4a", ".ogg"]
KNOWN_EXTENSIONS = [".mp3", ".flac", ".wav", ".m4a", ".ogg", ".aac", ".wma"]


def _now() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def _slug(text: str) -> str:
    s = re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]+", "-", str(text).strip()).strip("-").lower()
    return s or "project"


def _norm_exts(exts) -> List[str]:
    out = []
    for e in exts or []:
        e = "." + str(e).lower().lstrip(".")
        if e not in out:
            out.append(e)
    return out


@dataclass
class Folder:
    name: str
    path: str

    @classmethod
    def from_dict(cls, d) -> "Folder":
        if isinstance(d, str):
            return cls(name=Path(d).name or d, path=d)
        path = str(d.get("path", ""))
        return cls(name=str(d.get("name") or Path(path).name or path), path=path)


@dataclass
class Project:
    id: str
    name: str
    file: str
    folders: List[Folder] = field(default_factory=list)
    extensions: List[str] = field(default_factory=lambda: list(DEFAULT_EXTENSIONS))
    n_processes: int = 4
    fingerprint_limit: Optional[int] = None
    topn: int = 10
    created_at: str = field(default_factory=_now)

    def db_path(self) -> Path:
        return paths.resolve(self.file)

    def folder_dirs(self) -> List[Path]:
        return [paths.resolve(f.path) for f in self.folders]

    def to_dict(self) -> dict:
        return {
            "id": self.id,
            "name": self.name,
            "file": self.file,
            "folders": [{"name": f.name, "path": f.path} for f in self.folders],
            "extensions": list(self.extensions),
            "n_processes": int(self.n_processes),
            "fingerprint_limit": self.fingerprint_limit,
            "topn": int(self.topn),
            "created_at": self.created_at,
        }

    @classmethod
    def from_dict(cls, d: dict) -> "Project":
        return cls(
            id=str(d.get("id") or _slug(d.get("name", "project"))),
            name=str(d.get("name") or "未命名项目"),
            file=str(d.get("file") or ""),
            folders=[Folder.from_dict(x) for x in (d.get("folders") or [])],
            extensions=_norm_exts(d.get("extensions")) or list(DEFAULT_EXTENSIONS),
            n_processes=int(d.get("n_processes") or 4),
            fingerprint_limit=(int(d["fingerprint_limit"])
                               if d.get("fingerprint_limit") not in (None, 0, "0") else None),
            topn=max(1, min(100, int(d.get("topn") or 10))),
            created_at=str(d.get("created_at") or _now()),
        )


@dataclass
class AppConfig:
    version: int = 2
    active_project: Optional[str] = None
    projects: List[Project] = field(default_factory=list)
    capture_seconds: int = 12
    ffmpeg_path: str = ""
    path: Path = field(default_factory=lambda: paths.CONFIG_PATH)

    # ---------- 读取 / 保存 ----------
    @classmethod
    def load(cls, path=None) -> "AppConfig":
        p = Path(path) if path else paths.CONFIG_PATH
        cfg = cls(path=p)
        if not p.exists():
            return cfg
        try:
            raw = json.loads(p.read_text(encoding="utf-8-sig"))
        except Exception:
            return cfg
        if not isinstance(raw, dict):
            return cfg

        cfg.version = int(raw.get("version", 2) or 2)
        cfg.active_project = raw.get("active_project") or None
        cap = raw.get("capture") or {}
        try:
            cfg.capture_seconds = max(1, int(cap.get("seconds", 12)))
        except Exception:
            cfg.capture_seconds = 12
        cfg.ffmpeg_path = str(raw.get("ffmpeg_path") or "")
        projects = []
        for pd in raw.get("projects") or []:
            try:
                projects.append(Project.from_dict(pd))
            except Exception:
                continue
        cfg.projects = projects
        if cfg.active_project and not cfg.get(cfg.active_project):
            cfg.active_project = projects[0].id if projects else None
        return cfg

    def save(self) -> None:
        p = Path(self.path)
        p.parent.mkdir(parents=True, exist_ok=True)
        data = {
            "version": 2,
            "active_project": self.active_project,
            "capture": {"seconds": int(self.capture_seconds)},
            "ffmpeg_path": self.ffmpeg_path or "",
            "projects": [pr.to_dict() for pr in self.projects],
        }
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
        if p.exists():
            try:
                shutil.copy2(p, p.with_name(p.name + ".bak"))
            except Exception:
                pass
        os.replace(tmp, p)

    # ---------- 项目查询 / 维护 ----------
    def active(self) -> Optional[Project]:
        return self.get(self.active_project)

    def get(self, pid: Optional[str]) -> Optional[Project]:
        if not pid:
            return None
        for pr in self.projects:
            if pr.id == pid:
                return pr
        return None

    def ensure_unique_id(self, base: str) -> str:
        base = _slug(base)
        existing = {p.id for p in self.projects}
        if base not in existing:
            return base
        while True:
            cand = f"{base}-{uuid.uuid4().hex[:4]}"
            if cand not in existing:
                return cand

    def add_project(self, project: Project) -> Project:
        project.id = self.ensure_unique_id(project.id or project.name)
        self.projects.append(project)
        return project

    def remove_project(self, pid: str, delete_db: bool = False) -> None:
        proj = self.get(pid)
        if not proj:
            return
        self.projects = [p for p in self.projects if p.id != pid]
        if self.active_project == pid:
            self.active_project = self.projects[0].id if self.projects else None
        if delete_db:
            try:
                proj.db_path().unlink(missing_ok=True)
            except Exception:
                pass

    def make_project(self, name: str, db_file: Optional[str] = None,
                     folders: Optional[List[Folder]] = None,
                     extensions: Optional[List[str]] = None,
                     n_processes: int = 4,
                     fingerprint_limit: Optional[int] = None,
                     topn: int = 10) -> Project:
        pid = self.ensure_unique_id(name)
        if not db_file:
            db_file = f"data/databases/{pid}.db"
        return Project(
            id=pid, name=name, file=db_file, folders=list(folders or []),
            extensions=_norm_exts(extensions) or list(DEFAULT_EXTENSIONS),
            n_processes=int(n_processes), fingerprint_limit=fingerprint_limit,
            topn=max(1, min(100, int(topn))),
        )


def validate_project(project: Project) -> Tuple[List[str], List[str]]:
    """返回 (错误, 警告)。错误会阻止保存。"""
    errors, warnings = [], []
    if not project.name.strip():
        errors.append("项目名称不能为空。")
    if not project.file.strip():
        errors.append("数据库文件路径不能为空。")
    else:
        db = project.db_path()
        if db.exists() and db.is_dir():
            errors.append("数据库路径指向了一个文件夹。")
        if not db.parent.exists():
            try:
                db.parent.mkdir(parents=True, exist_ok=True)
            except Exception as e:
                errors.append(f"无法创建数据库目录：{e}")
    if not project.extensions:
        errors.append("至少选择一种音频扩展名。")
    if not project.folders:
        warnings.append("项目还没有音频文件夹，建库前需要添加。")
    for f in project.folders:
        if not paths.resolve(f.path).is_dir():
            warnings.append(f"文件夹不存在：{f.path}")
    return errors, warnings
