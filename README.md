# DST Mod Maker Skill

用 AI 编码助手开发《饥荒联机版》（Don't Starve Together，DST）模组。你可以描述一个玩法、交给它一份已有模组，或提供一段崩溃日志。它会按任务查阅当前游戏源码，编写或审查 Lua，制作资源，并核对代码里的引用。

**安装位置是 AI 助手的 Skills 目录。** 游戏的 `mods/` 目录用来放最终制作的模组。

[技能入口](dst-mod-maker/SKILL.md) · [功能索引](dst-mod-maker/references/feature_map.md) · [资源工具](dst-mod-maker/references/asset_tools.md) · [测试与验收](dst-mod-maker/references/testing.md)

## 快速开始

1. 克隆或下载仓库，解压后将整个 [dst-mod-maker/](dst-mod-maker/) 文件夹放入助手的 Skills 目录，保留 `SKILL.md`、`references/`、`scripts/` 和 `assets/` 的相对位置。
2. 若直接使用本地仓库，也可以在对话中指定 [SKILL.md](dst-mod-maker/SKILL.md) 的路径，让助手按入口和相关专题工作。
3. 告诉助手目标模组的位置、想要的效果和需要保留的行为。只想听取建议时，注明“只审查，先不修改文件”。

### 可以这样提需求

**新建模组**

> 使用 dst-mod-maker 做一个可制作的 16 格背包，沿用原版背包动画和图标，支持联机和中英文。核对配方、装备与卸下、存档重载。

**给现有模组增加交互**

> 给这件物品加一个右键充能动作，只有未充能时才显示。请检查主机和远端玩家的操作，确保动作被打断时不会扣除材料。

**制作和接入资源**

> 把这两张 PNG 做成共用的物品栏图集，把 hit.wav 打包成音效。补齐 Lua 注册，检查图标名和声音事件路径，保留原始素材。

**排查错误**

> 根据这次客户端日志和模组代码，找到第一条相关 Lua 错误。对照当前游戏源码解释触发条件，给出修复和复测步骤。

## 能做什么

| 任务 | 处理内容 | 参考 |
| --- | --- | --- |
| 开发与重构 | 新建、修改和审查模组，整理入口、配置、本地化与存档兼容 | [模组结构](dst-mod-maker/references/mod_structure.md) · [工作流程](dst-mod-maker/references/workflow.md) |
| 玩法与联机 | Prefab、组件、装备、容器、配方、角色、生物 AI、战斗、UI、世界生成，以及动作预测、netvar、RPC 和分片通信 | [动作](dst-mod-maker/references/actions.md) · [状态图](dst-mod-maker/references/stategraphs.md) · [联机 API](dst-mod-maker/references/api_patterns.md) |
| 图片 | PNG 与 TEX 转换、XML 图集制作与拆图、透明度和 mip 层检查 | [图片工具](dst-mod-maker/references/texture_pipeline.md) |
| 动画 | 解析和编辑动画 ZIP、导入 Spriter SCML、替换部件、调整图层和时序、用关键帧和双骨骼逆向运动学（IK）制作动作、导出预览 | [编辑已有动画](dst-mod-maker/references/animation_editing.md) · [制作新动画](dst-mod-maker/references/animation_creation.md) |
| 音频 | 检查 PCM WAV、生成 FMOD Designer 工程、编译 FEV 与 FSB、列出事件路径和 Lua 注册示例 | [音频工具](dst-mod-maker/references/audio_pipeline.md) |
| 检查与调试 | 对照 Lua 检查资源路径、图集元素、动画名与符号，定位日志中的错误和调用栈 | [资源联合检查](dst-mod-maker/references/asset_validation.md) · [静态检查](dst-mod-maker/references/verification.md) |

新建模组时，`modmain.lua` 按依赖顺序加载 `main/`。声明和装配放在 `main/`，Hook 集中放在 `postinit/`，自定义组件等实现放在 `scripts/`。例如新增右键动作时，可从 [动作注册](dst-mod-maker/assets/main/actions.lua) 追到 [候选动作收集](dst-mod-maker/assets/postinit/componentactions.lua) 和 [两端状态图](dst-mod-maker/assets/main/stategraphs.lua)。按功能选取模板即可。

## 开发环境

助手可以按需调用工具，也可以手动执行。推荐 Python 3.10 或更高版本。源码检索、静态检查、动画结构解析和音频工程生成只需 Python 标准库。

| 需要的功能 | 准备工作 |
| --- | --- |
| 查询当前游戏实现 | 允许助手读取本机 DST 安装目录。默认直接检索 `data/databundles/scripts.zip`，无需预先解包。找不到时可指定 `--game-root`、`--scripts-zip` 或 `--scripts-dir` |
| Lua 语法检查 | 安装 Lua 5.1 或 luac 5.1。缺少兼容解析器时仍可做词法扫描，报告会标明未完成语法解析 |
| 处理图片、制作动画、导出 PNG 或 GIF | 在运行脚本的 Python 环境中执行 `python -m pip install Pillow` |
| 编译音频、使用官方图片或动画编译器 | 在 Steam 安装 Windows 版 Don't Starve Mod Tools。工具会自动查找安装位置，也可指定 `--tools-root` 或设置 `DST_MOD_TOOLS` |
| 导出 MP4 | 准备 FFmpeg，可将其加入 PATH 或用 `FFMPEG_BINARY` 指定可执行文件 |

图片和动画默认优先使用内置实现。音频可以离线生成可编辑的 FDP 工程，最终编译 FEV 和 FSB 需要本机的 FMOD Designer 命令行工具。仓库不包含官方编译器。

## 试跑内置动画示例

![双节连杆通过两个关节伸向目标，再回到起点](dst-mod-maker/assets/templates/animation/test_linkage.gif)

这个双节连杆示例有 25 帧，帧率为 24 fps。Build 和 Bank 都叫 `test_linkage`，动作名为 `reach`。

| 文件 | 用法 |
| --- | --- |
| [test_linkage.zip](dst-mod-maker/assets/templates/animation/test_linkage.zip) | 想看完整动作时，在 DST Mod Tool 的“动画工具”中加载这个文件。包内有动画、部件和贴图 |
| [test_linkage.bank.json](dst-mod-maker/assets/templates/animation/test_linkage.bank.json) | 用于导入 Bank 时间轴。显示贴图需要匹配的 Build，帧事件保留在原工程和成品 ZIP 中 |
| [linkage.json](dst-mod-maker/assets/templates/animation/linkage.json) | 供本项目的 `pack_anim.py` 读取，包含骨骼、IK 目标和关键帧。直接作为 Bank 导入会提示缺少 `version` |

从仓库根目录进入 `dst-mod-maker/` 后，执行以下命令可以重新编译示例并生成 GIF。后续命令也在这个目录中执行。资源工具只新建文件，重复试跑时请更换输出路径。

```bash
cd dst-mod-maker
python -B scripts/pack_anim.py assets/templates/animation/linkage.json -o work/test_linkage.zip --bank-out work/test_linkage.bank.json
python -B scripts/preview_anim.py work/test_linkage.zip --name reach --scale 2 -o work/reach.gif
```

## 检查自己的模组

将 `<模组目录>` 和 `<日志文件>` 换成实际路径。新建或整体重构时可给 `check_mod.py` 加上 `--new-mod` 检查目录与注册约定。

```bash
# 定位游戏源码和可用的资源工具
python -B scripts/locate_scripts.py --json
python -B scripts/locate_tools.py --json

# 查找官方接口及调用位置
python -B scripts/grep_source.py "AddComponentAction" --file "modutil.lua" -C 3

# 分别检查 Lua、资源引用和本次运行日志
python -B scripts/check_mod.py "<模组目录>" --json
python -B scripts/check_assets.py "<模组目录>" --json
python -B scripts/parse_log.py "<日志文件>" --json
```

如果 `check_mod.py` 返回 `3`，说明部分文件未完成语法解析，详情见 `file_checks`。例如缺少 Lua 5.1 时，检查器只能做词法扫描。

静态检查不会执行模组 Lua。动态拼接的路径、运行时换装和外部资源可能需要人工核对。发布前请在游戏中验证动作表现、音效、主客机同步及存档重载。

## 维护与反馈

`scripts/test_*.py` 是工具的回归测试，日常调用不会自动执行。要运行测试，在 `dst-mod-maker/` 下执行以下命令。

```bash
python -B -m unittest discover -s scripts -p "test_*.py"
```

默认测试不启动官方编译器。已安装官方工具时，可按 [验证说明](dst-mod-maker/references/verification.md) 设置 `DST_TEST_OFFICIAL=1`，同时验证图片、动画和音频的实际编译流程。

欢迎通过 Issue 提交问题。请尽量附上游戏版本、复现步骤、预期和实际结果，以及第一条相关错误和完整调用栈。提交前请移除日志中的个人信息。

本项目是面向《饥荒联机版》模组作者的非官方社区工具。感谢 Klei Entertainment 开发游戏并提供模组开发工具。
