# 音频检查、工程与打包

从 skill 根目录调用 `scripts/pack_audio.py`。需要成品时优先走 WAV 直编。要给美术留可修改工程时，单独生成 FDP。已有工程先核对来源、事件和波形文件，再决定是否交给本地编译器。所有子命令支持 `--json`。

## 1. 检查源音

```powershell
python -B scripts/pack_audio.py inspect src/hit.wav src/bell.wav --json
```

纯 Python 检查 RIFF/WAVE、采样率、通道数、位深、帧数、时长和跨通道峰值。峰值为线性满量程比例，0 表示全静音，接近 1 时检查是否削波。支持单声道、双声道整数 PCM 8、16、24、32 位。遇到浮点 WAV、MP3 或 OGG 先转为整数 PCM，保留源文件。

## 2. 新建事件及打包

```powershell
python -B scripts/pack_audio.py build src/hit.wav src/bell.wav --name mymod --group sfx -o work/mod
python -B scripts/pack_audio.py project src/hit.wav src/bell.wav --name mymod -o work/editor
```

- `build` 在输出根目录下生成 `sound/mymod.fev` 和 `sound/mymod.fsb`。每个 WAV 对应一个一次性播放的事件，示例为 `mymod/sfx/hit` 和 `mymod/sfx/bell`。默认组名为 `sfx`。请用不会和原版或其他模组冲突的工程名。
- `project` 内置生成 `work/editor/mymod.fdp` 和同目录 WAV 副本，离线可用。没有安装官方工具时可交付此步，说明仍缺 FEV 和 FSB。
- 工程名、组名和 WAV 文件名去扩展名后使用 1–63 个 ASCII 字母、数字、下划线或连字符。首字符不能是连字符，避开 Windows 设备名，同一批文件忽略大小写后须唯一。输入和输出父目录支持中文和空格。
- Designer 的 PCM 音频库要求同一个库使用相同位深，支持 8、16 或 24 位。混合位深或 32 位整数源可为 `project` 或 `build` 加 `--pcm16`。这会按原采样率、通道数把副本转成 16 位整数，丢弃高位深的低有效位和循环、标记等附加信息。检查报告记录源文件参数。Designer 编译时可能再自动优化采样率。
- 不覆盖已有目标。先在独立工作目录验证，确定替换范围后再按用户要求安装。只打包所需文件，保留工程、日志和测试材料在模组外。

## 3. 已有工程

```powershell
python -B scripts/pack_audio.py build work/editor/mymod.fdp --trust-project -o work/rebuilt
```

仅对自己创建或核实过来源和内容的工程使用 `--trust-project`。默认从 FDP 同目录查找 WAV，可用 `--wav-root <目录>` 指定素材根目录。支持自包含的 UTF-8 Designer 4 工程，要求普通 event、layer 和 sound 结构、明确的命名音频库、项目内相对 WAV 路径。支持多事件及嵌套事件组。工具拒绝绝对路径、上跳目录、外部脚本命令、带 DTD 的 XML 和 simpleevent 等不支持的结构。复杂音乐、模板、插件、特殊循环和多语言项目需要先在 Designer 核对并另存兼容版本。不要把 Studio 的 `.bank` 改名为 `.fsb`。

`build` 自动定位 Don't Starve Mod Tools 下的 `mod_tools/FMOD_Designer/fmod_designercl.exe`，也可传 `--tools-root <工具根目录>`。只在临时目录用工程副本和引用的 WAV 编译，启用 `-pc -k -K -p`，禁用工程的构建前后命令，检查官方报告中的事件、RIFF FEV 项目和字符串表、FSB5 样本数量与名称。编译器退出码为 0 时仍可能漏建文件，只有通过这些检查才写入目标。

## 4. 接入与验收

核对当前游戏 `prefabs/global.lua` 中的声音声明。把命令输出的条目合并到原有 `Assets` 表，保留其他资源。

```lua
Asset("SOUNDPACKAGE", "sound/mymod.fev"),
Asset("FILE", "sound/mymod.fsb"),
```

在已有 `SoundEmitter` 的实体上，于实际播放点调用 `inst.SoundEmitter:PlaySound("mymod/sfx/hit")`。区分同步音效与本地 UI 音效，检查同一动作会不会被服务端和客户端各播放一次。进入游戏后逐条触发，确认事件能找到、音量合适、单次音效能结束，查看日志是否缺失音频库或事件。离线格式校验无法替代客户端试听。

```powershell
python -B -m unittest discover -s scripts -p test_audio.py
$env:DST_TEST_OFFICIAL='1'
python -B -m unittest discover -s scripts -p test_audio.py
Remove-Item Env:DST_TEST_OFFICIAL
```

第一条默认使用自制测试音离线检查。设置环境变量后还会调用本机 Designer，测试双 WAV 直编、修改工程后重新编译、损坏文件和已有输出保护。
