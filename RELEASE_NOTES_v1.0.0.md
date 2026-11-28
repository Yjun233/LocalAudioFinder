# LocalAudioFinder v1.0.0

首个公开版本：本地音频指纹识别桌面工具，建库与识别全部在本机完成，不联网、不上传音频。

## 下载

- Windows x64：[`LocalAudioFinder-v1.0.0-win64.zip`](https://github.com/Yjun233/LocalAudioFinder/releases/download/v1.0.0/LocalAudioFinder-v1.0.0-win64.zip)（约 92.9 MB）
- SHA-256：`3B7A76C4CE35DED6036DBF6CDC41750DBD85A60CE51C72AC9576A21F75B52E4D`

## 安装与运行

1. 解压 zip，得到 `LocalAudioFinder-win64` 文件夹（**exe 与 `_internal` 必须放在一起**）。
2. 双击 `LocalAudioFinder.exe`。
3. 程序不内置 ffmpeg：
   - 已安装 ffmpeg 并加入系统 `PATH` 可直接使用；
   - 否则启动时会提示选择 `ffmpeg.exe`（或它所在的 `bin` 目录），路径会保存到程序目录的 `config.json`。
4. 首次打开没有项目：点「新建项目…」，选择保存位置并添加音乐文件夹，然后在「建库」页开始建库。

## 功能

- 多项目管理：一个项目对应一个 `.db` 指纹库，可在顶部随时切换。
- 一个项目可挂多个音频文件夹，重建时以并集为准，自动清理失效记录、去重、补录新增文件。
- 增量建库与重建预检（残留 / 重复 / 新增）。
- 文件识别：歌曲名、输入匹配度、库覆盖度、匹配哈希数、偏移秒数。
- 识别结果条数可配置（每个项目独立设置，默认 10 条）。
- 识别结果表按 `Ctrl+C` 只复制歌名，多行按行分隔。
- 系统声音识别（听）：录制指定秒数的 WASAPI 回环声音后自动识别。
- 识别结果支持 `Ctrl+C`、`Ctrl+A` 与右键复制。
- 支持导入已有 DejaVu SQLite 数据库（带复制进度）。
- 关于对话框显示版本与项目主页。

## 系统要求

- Windows 10 / 11（64 位）
- ffmpeg（未随包分发）
- 音频格式：`.mp3` `.flac` `.wav` `.m4a` `.ogg`（另可选 `.aac` `.wma`）

## 数据说明

- 数据库、录音、日志与 `config.json` 都在程序目录下，**发布包不包含这些内容**。
- 数据库只保存歌名、文件 SHA1 与指纹，不保存音频本身。
- 整个程序目录可以整体搬移，相对路径会跟随程序目录解析。

## 已知限制

- 仅支持 Windows。
- 建库/重建运行中不支持中途取消，期间会禁用切换项目与重复操作。
- 程序未做代码签名，首次运行可能出现 SmartScreen 提示（选择「更多信息 → 仍要运行」）。

## 许可与致谢

- 本项目：[MIT License](https://github.com/Yjun233/LocalAudioFinder/blob/main/LICENSE)
- 音频指纹核心：[DejaVu](https://github.com/worldveil/dejavu)（MIT），已内嵌于 `vendor/dejavu`
- 界面：PySide6 / Qt（LGPLv3）
- 依赖：numpy、scipy、matplotlib、pydub、tqdm、PyAudioWPatch 等，遵循各自开源许可

仅用于识别你有权访问的音频内容。
