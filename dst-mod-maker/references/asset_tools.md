# 模组资源工具

先确认用户希望交付可编辑工程、预览、游戏成品还是接入模组。检查已有资源与注册位置，保存源稿和现有成品。新建工程可从下表选择最短路径。以 skill 根目录为命令起点，实际项目路径可用绝对路径。

| 目标 | 读取与执行 |
|---|---|
| 确认本机可用能力 | `python -B scripts/locate_tools.py --json`。查当前游戏和 Lua 源码另用 `locate_scripts.py` |
| 物品图标、地图图标、UI、拆图、图集 | [图片打包与解包](texture_pipeline.md)，`pack_texture.py`、`unpack_texture.py` |
| 动画 ZIP 改名、裁剪、复制、插帧、层级、矩阵、合并拆分，导入 SCML | [动画编辑](animation_editing.md)，`unpack_anim.py`、`edit_anim.py`、`import_scml.py` |
| DST Mod Tool 加载、导出 Bank JSON、排查 missing field version | [示例与格式区别](animation_creation.md)，`export_bank.py` 或 `pack_anim.py --bank-out` |
| 从 PNG 做动画、骨骼、IK、关键帧、局部换图、重打包和预览 | [动画制作与预览](animation_creation.md)，`create_anim.py`、`pack_anim.py`、`symbol_image.py`、`preview_anim.py` |
| WAV 检查、工程生成、编译 FEV/FSB 和事件注册 | [音频打包](audio_pipeline.md)，`pack_audio.py` |
| 模组集成与验收 | [Lua 与资源联合检查](asset_validation.md)，`check_assets.py`。另看 [运行时约定](anim_symbols.md) 和 [验证范围](verification.md) |

## 环境与选择

- 推荐 Python 3.10 以上。格式检查、二进制动画编辑、音频工程生成使用标准库。PNG 处理、解码像素、动画制作和预览需要 Pillow。用 `python -c "from PIL import Image; print(Image.__version__)"` 核对当前解释器。缺少依赖时优先用本机已有解释器，在项目环境安装 Pillow 后再做像素处理。
- 图片、动画默认 `--backend auto`，优先内置。图片默认 BC3，动画默认 RGBA。指定 BC3 时若 Pillow 不支持编码，会尝试本机官方工具。强制内置用 `--backend builtin`。需要验证官方兼容性时传 `--backend official`，图片调用 TextureConverter，动画通过官方自带 Python 2.7 运行 buildanimation.py。继续用 Python 3 启动本 skill 的脚本。
- 音频的最终编译需要本机 FMOD Designer 命令行程序。未安装时仍可用 `pack_audio.py project` 交付工程，明确说明缺少的成品。工程来源不明时不要启用 `--trust-project`。
- Windows 官方工具按 `--tools-root`、环境变量 `DST_MOD_TOOLS`、游戏相邻目录、Steam 安装位置与 `libraryfolders.vdf` 定位。可传 `Don't Starve Mod Tools` 或其 `mod_tools` 子目录。显式指定无效目录时直接报错。找不到时检查 Steam 库中的工具安装位置，也可通过 `STEAM_ROOT` 或 `DST_GAME_ROOT` 定位。只选择可信安装目录，不下载、捆绑或替换官方程序。检测为缺失的可选项不影响其他独立功能。
- MP4 额外使用 FFmpeg，可由 `FFMPEG_BINARY` 指定可执行文件绝对路径，或自动查 PATH 和当前 Python 的 imageio-ffmpeg。PNG 帧表、序列与 GIF 可直接生成。

## 输出与交付

1. 源稿、中间 ZIP、预览和模组运行文件分开放。可在项目旁新建 `work/src`、`work/review`、`work/mod`。不要把 skill 内的动画模板当作模组必需文件。脚本只新建输出，不覆盖旧文件，不自动安装或上传。
2. 运行官方工具时用独立工作目录，只传素材副本。不要对游戏或模组根目录运行全局自动编译。检查退出码，也要回读产物和报告。崩溃时记录工具名、错误码、输入格式和可复现步骤，修正输入后再试。
3. 根据产物真实名称补全原有 Lua 注册，保留其他条目。用 `check_mod.py` 检查 Lua，再运行 `python -B scripts/check_assets.py "<模组目录>" --json`。区分本包、另一个 build、基础游戏、动态绑定的资源。对照实际日志核查未解析引用。
4. 交付时说明后端、源文件、输出位置、关键名称、已测内容和仍需实机验证的效果。可编辑工程有重打包价值，和模组目录分开保留。
