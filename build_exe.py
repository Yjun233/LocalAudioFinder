r"""构建 Windows 可执行程序（PyInstaller onedir）+ 分享压缩包。

用法：
    .venv\Scripts\python.exe build_exe.py

产物：
    dist\LocalAudioFinder\LocalAudioFinder.exe   ← 双击运行
    dist\LocalAudioFinder\_internal\             ← 运行时依赖，需与 exe 放在一起
    dist\LocalAudioFinder\data\                  ← 运行时数据（数据库/录音/日志）
    dist\LocalAudioFinder-v<版本>-win64.zip      ← 分享包（不含 data/config.json）

ffmpeg 不再随包携带：优先使用 config.json 中用户指定的路径，否则用系统 PATH。
找不到时程序会提示用户手动选择 ffmpeg.exe。

构建前会自动备份 dist 下的 data/ 与 config.json，构建后恢复，避免覆盖用户数据。
"""
import re
import shutil
import subprocess
import sys
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DIST_DIR = ROOT / "dist" / "LocalAudioFinder"
BUILD_DIR = ROOT / "build"
BACKUP_DIR = ROOT / ".userdata_backup"


def read_version() -> str:
    text = (ROOT / "app" / "version.py").read_text(encoding="utf-8")
    m = re.search(r'__version__\s*=\s*"([^"]+)"', text)
    if not m:
        raise RuntimeError("无法从 app/version.py 读取版本号")
    return m.group(1)


VERSION = read_version()
ZIP_PATH = ROOT / "dist" / f"LocalAudioFinder-v{VERSION}-win64.zip"


def _run(cmd):
    print(">>", " ".join(str(c) for c in cmd))
    subprocess.run(cmd, check=True, cwd=str(ROOT))


def backup_user_data():
    """PyInstaller --noconfirm 会清空 dist 目录，构建前把用户数据挪出来。"""
    if BACKUP_DIR.exists():
        shutil.rmtree(BACKUP_DIR, ignore_errors=True)
    items = [p for p in (DIST_DIR / "data", DIST_DIR / "config.json") if p.exists()]
    if not items:
        return None
    BACKUP_DIR.mkdir(parents=True, exist_ok=True)
    for p in items:
        shutil.move(str(p), str(BACKUP_DIR / p.name))
        print(f"backup {p} -> {BACKUP_DIR / p.name}")
    return BACKUP_DIR


def restore_user_data(backup):
    if not backup or not backup.exists():
        return
    data_src = backup / "data"
    if data_src.exists():
        target = DIST_DIR / "data"
        if target.exists():
            shutil.rmtree(target, ignore_errors=True)
        shutil.move(str(data_src), str(target))
    cfg_src = backup / "config.json"
    if cfg_src.exists():
        shutil.move(str(cfg_src), str(DIST_DIR / "config.json"))
    shutil.rmtree(backup, ignore_errors=True)
    print("用户数据已恢复（data / config.json）")


def write_version_file() -> Path:
    """生成 Windows 版本资源，让 exe 属性里能看到版本号。"""
    parts = [int(x) for x in VERSION.split(".") if x.isdigit()][:4]
    while len(parts) < 4:
        parts.append(0)
    file_ver = tuple(parts)
    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    path = BUILD_DIR / "version_info.txt"
    path.write_text(f"""VSVersionInfo(
  ffi=FixedFileInfo(
    filevers={file_ver},
    prodvers={file_ver},
    mask=0x3f, flags=0x0, OS=0x40004, fileType=0x1, subtype=0x0, date=(0, 0)
  ),
  kids=[
    StringFileInfo([
      StringTable('040904B0', [
        StringStruct('CompanyName', 'LocalAudioFinder contributors'),
        StringStruct('FileDescription', 'LocalAudioFinder - local audio fingerprinting'),
        StringStruct('FileVersion', '{VERSION}'),
        StringStruct('InternalName', 'LocalAudioFinder'),
        StringStruct('LegalCopyright', 'Copyright (c) 2026 LocalAudioFinder contributors (MIT)'),
        StringStruct('OriginalFilename', 'LocalAudioFinder.exe'),
        StringStruct('ProductName', 'LocalAudioFinder'),
        StringStruct('ProductVersion', '{VERSION}'),
        StringStruct('Comments', 'https://github.com/Yjun233/LocalAudioFinder')
      ])
    ]),
    VarFileInfo([VarStruct('Translation', [1033, 1200])])
  ]
)
""", encoding="utf-8")
    return path


def build():
    args = [
        sys.executable, "-m", "PyInstaller",
        "main.py",
        "--name", "LocalAudioFinder",
        "--noconfirm", "--clean", "--windowed",
        "--version-file", str(write_version_file()),
        "--paths", str(ROOT / "vendor"),
        "--collect-submodules", "dejavu",
        "--hidden-import", "dejavu.database_handler.sqlite_database",
        "--hidden-import", "dejavu.logic.recognizer.file_recognizer",
        "--hidden-import", "pyaudiowpatch",
        "--exclude-module", "dejavu.logic.recognizer.microphone_recognizer",
        "--exclude-module", "pyaudio",
        "--distpath", str(ROOT / "dist"),
        "--workpath", str(BUILD_DIR),
        "--specpath", str(BUILD_DIR),
    ]
    _run(args)


def prepare_data_dirs():
    for sub in ("databases", "captures", "logs"):
        (DIST_DIR / "data" / sub).mkdir(parents=True, exist_ok=True)
    print(f"data dirs ready under {DIST_DIR / 'data'}")


def make_zip():
    """打分享包：顶层为 LocalAudioFinder-win64/，排除用户数据与配置。"""
    if ZIP_PATH.exists():
        ZIP_PATH.unlink()
    exclude_top = {"data", "config.json", "selftest.log"}
    prefix = Path("LocalAudioFinder-win64")
    count = 0
    with zipfile.ZipFile(ZIP_PATH, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for path in sorted(DIST_DIR.rglob("*")):
            rel = path.relative_to(DIST_DIR)
            if rel.parts and rel.parts[0] in exclude_top:
                continue
            if path.is_file():
                zf.write(path, arcname=(prefix / rel).as_posix())
                count += 1
    print(f"分享包已生成：{ZIP_PATH}（{count} 个文件，"
          f"{ZIP_PATH.stat().st_size / 1024 / 1024:.0f} MB）")
    return ZIP_PATH


def main():
    print(f"版本：{VERSION}")
    backup = backup_user_data()
    try:
        build()
        if backup is None:
            prepare_data_dirs()
    finally:
        restore_user_data(backup)

    exe = DIST_DIR / "LocalAudioFinder.exe"
    if not exe.is_file():
        print("[ERROR] 构建失败：找不到 exe")
        sys.exit(1)

    make_zip()

    size = sum(f.stat().st_size for f in DIST_DIR.rglob("*") if f.is_file())
    print(f"\n构建完成：{exe}")
    print(f"目录总大小：{size / 1024 / 1024:.0f} MB")
    print("自检：dist\\LocalAudioFinder\\LocalAudioFinder.exe --selfcheck（需已配置 ffmpeg）")


if __name__ == "__main__":
    main()
