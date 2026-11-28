# LocalAudioFinder

版本 **v1.0.0**

本地音频指纹识别桌面工具：给本地音乐库建立指纹数据库，然后用一段音频（文件或系统正在播放的声音）快速识别出它对应哪首歌。

基于 [DejaVu](https://github.com/worldveil/dejavu) 的音频指纹算法，界面使用 PySide6，全部计算在本机完成，不联网、不上传音频。

## 功能

- **多项目管理**：一个项目对应一个 `.db` 指纹库，项目之间可随时切换。
- **多文件夹建库**：同一个项目可以挂多个音频文件夹；重建时以这些文件夹的并集为准，自动清理失效记录、去重、补录新增文件。
- **增量建库 / 重建**：建库只处理新文件；重建会先预检（残留 / 重复 / 新增），确认后执行。
- **文件识别**：选择本地音频文件，输出歌曲名、输入匹配度、库覆盖度、匹配哈希数、偏移秒数。
- **结果条数可配置**：每个项目可设返回条数（默认 10），调大只会增加展示行，不会重复查询。
- **系统声音识别（听）**：录制指定秒数的系统回环声音（WASAPI）后自动识别，适合识别网页/播放器里正在放的音乐。
- **结果可复制**：结果表支持 `Ctrl+C`、`Ctrl+A`，右键可复制歌曲名 / 选中行 / 全部。
- **导入已有数据库**：选择现成的 DejaVu SQLite 库即可创建项目，复制过程带字节级进度。
- **ffmpeg 路径可配置**：程序不内置 ffmpeg，优先使用配置路径，其次系统 `PATH`；找不到时弹窗让用户手动选择并记住。

## 系统要求

- Windows 10 / 11（64 位）
- 源码运行：Python 3.12（已在 3.12.7 上验证）
- 解码音频需要 **ffmpeg**（mp3/flac/m4a 等）：
  - 推荐把 ffmpeg 加入系统 `PATH`；
  - 或在程序里点顶部「ffmpeg…」手动选择 `ffmpeg.exe`，路径会写入 `config.json`。

支持的音频格式：`.mp3` `.flac` `.wav` `.m4a` `.ogg`（另可选 `.aac` `.wma`）。

## 快速开始（源码运行）

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -r requirements.txt
.\.venv\Scripts\python main.py
```

> `requirements.txt` 固定了 `PySide6-Essentials 6.8.x`：Qt 6.12 在 Windows 10 上会出现 `DLL load failed`。

## 使用流程

1. **新建项目**：填写项目名、`.db` 保存位置（默认 `data/databases/`），添加一个或多个音频文件夹，选择扩展名与并行进程数。
2. **建库**：进入「建库」页执行增量建库；文件多时建议并行进程数不超过 CPU 核心数。
3. **识别**：在「识别」页选择音频文件，或在「听」页录制系统声音，结果直接显示在表格中。
4. **切换项目**：顶部下拉框切换，识别与建库都只作用于当前项目。
5. **修改 ffmpeg**：顶部「ffmpeg…」随时可改路径；状态栏会显示「可用 / 未配置」。

建库/重建/识别运行期间会禁用切换项目与重复操作；当前版本不支持中途取消。

## 数据与配置

以下内容均在**程序所在目录**（源码运行时为项目根目录），已被 `.gitignore` 排除：

```
config.json          # 项目列表、当前项目、ffmpeg 路径、录音秒数
data/databases/      # 指纹数据库
data/captures/       # 系统声音录制的临时 wav
data/logs/app.log    # 打包版运行日志（窗口无控制台时用于排错）
```

- 数据库只保存「歌名 + 文件 SHA1 + 指纹」，不保存音频本身。
- 整个程序目录可以整体搬移；配置里的相对路径会相对程序目录解析。
- 分享程序时不要把 `data/` 和 `config.json` 一起发出去。

## 打包 Windows 可执行程序

```powershell
.\.venv\Scripts\python -m pip install pyinstaller
.\.venv\Scripts\python build_exe.py
```

产物：

```
dist/LocalAudioFinder/LocalAudioFinder.exe          # 双击运行（onedir，需带 _internal）
dist/LocalAudioFinder-v1.0.0-win64.zip              # 分享包（解压后顶层为 LocalAudioFinder-win64\）
```

构建脚本会：

- 构建前把 `dist` 里的 `data/`、`config.json` 移到 `.userdata_backup`，构建后恢复，避免重建覆盖用户数据；
- 生成分享 zip（排除数据库、配置和日志）；
- 不打包 ffmpeg（由使用者的系统提供或首次启动时选择）。

打包后自检（会验证 DejaVu、多进程建库、ffmpeg 解码、系统声音库）：

```powershell
.\dist\LocalAudioFinder\LocalAudioFinder.exe --selfcheck
```

结果写入 exe 旁的 `selftest.log`，退出码 0 表示通过。

## 目录结构

```
LocalAudioFinder/
├─ main.py                # 入口（含 --selfcheck）
├─ build_exe.py           # PyInstaller 打包 + 分享 zip
├─ requirements.txt
├─ app/
│  ├─ paths.py            # 路径解析、ffmpeg 定位、打包/源码差异处理
│  ├─ config.py           # 项目与配置模型（config.json v2）
│  ├─ engine.py           # 建库 / 重建 / 识别 / 听
│  ├─ progress.py         # 把 DejaVu 进度转发给界面
│  ├─ capture.py          # WASAPI 系统回环录音
│  ├─ fileops.py          # 带进度的文件复制
│  ├─ tasks.py            # 后台线程与事件派发
│  └─ ui/                 # 主窗口与各功能页
├─ vendor/dejavu/         # 内嵌的 DejaVu（MIT）
└─ data/                  # 运行期数据（不提交）
```

## 第三方组件与许可

- **[DejaVu](vendor/dejavu/LICENSE.md)** —— 音频指纹核心，MIT，已内嵌于 `vendor/dejavu`（仅新增 `topn` 配置支持，算法与全局常量保持原样）。
- **PySide6 / Qt** —— LGPLv3。
- **ffmpeg** —— 不随本项目分发，由使用者自行安装；其许可取决于所安装的构建（LGPL / GPL）。
- numpy、scipy、matplotlib、pydub、tqdm、PyAudioWPatch 等依赖遵循各自的开源许可。

本项目仅用于识别**你有权访问**的音频内容。

## License

[MIT](LICENSE) © 2026 LocalAudioFinder contributors
