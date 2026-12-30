# 资源与 Lua 联合检查

在模组副本里放好运行资源，保留原始 PNG、WAV、SCML 和中间 ZIP 到另一个工作目录。先跑 [静态自检](verification.md) 的 Lua 检查，再从 skill 根目录运行下列命令。工具只读文件，使用 Python 标准库，不执行模组 Lua，不调用编译器。

```powershell
python -B scripts/check_assets.py "<模组目录>" --json
python -B scripts/check_assets.py "<模组目录>" --game-root "<游戏安装根目录>" --strict
```

- 未指定 `--game-root` 时沿用游戏自动定位逻辑。传入的游戏根目录应含 `data/`。不会搜索其他模组或创意工坊。
- `summary` 统计 Lua、图集、独立 TEX、动画 ZIP、FEV、FSB 和各级发现。`findings` 含 `file`、`line`、`level`、`kind`、`detail`。资源级问题的行号为 0。
- 默认存在 `error` 时返回 1，只有 `warning` 或 `info` 时返回 0。`--strict` 把警告也计入退出码。参数错误返回 2。先看具体发现，动态注册和外部资源可能产生预期警告。
- 检查范围覆盖模组目录中的文件，跳过 `_ai_work`、`_backup*`、`.git`、`__pycache__` 及指向目录外文件的链接。先确认多余旧包、实验文件和备份不会混入本次结果。

## 按报告排查

| 发现 | 复核步骤 |
| --- | --- |
| `PATH_CASE`、`ASSET_TYPE`、`MISSING_FILE` | 核对 `Asset` 的字面类型和模组相对路径，注意大小写及扩展名。工具查本地文件，再查游戏 `data/` 与部分官方 databundles。缺少游戏目录时，未找到的外部路径标为 `UNRESOLVED_PATH`。跨模组资源、平台差异或损坏的官方包需要另查加载路径。 |
| `INVALID_RESOURCE`、`MISSING_PAGE` | 按具体报错查损坏、截断、格式版本或当前解码器不支持的布局。运行时动画 ZIP 根目录应有 `anim.bin` 或 `build.bin`，不能把源 ZIP 当成成品。BILD 引用的贴图页应随包提供，动态资源需另查运行时来源。 |
| `MISSING_ELEMENT`、`NOT_ATLAS` | 对照 [图集文档](texture_pipeline.md) 核查 XML 同目录页文件、KTEX 各级尺寸与字节数、单页 XML 的元素名和 UV。`RegisterInventoryItemAtlas` 的第二个参数匹配 `Element.name`，可识别单层 `hash("dot.tex")` 和首参 `resolvefilepath("images/icons.xml")`。`AddMinimapAtlas` 仅检查图集路径和注册。 |
| `MISSING_ANIMATION`、`MISSING_SOURCE_SYMBOL` | [解包动作](animation_editing.md) 查实际 bank、build 和 symbol。仅在相同接收者的直线代码内，用最近可见的 `SetBank` 对照 `PlayAnimation` 或 `PushAnimation`。`OverrideSymbol` 查第二参指定的来源 build 和第三参指定的来源 symbol。 |
| `UNRESOLVED_SYMBOLS` | 同包有 ANIM 和 BILD 时，对照 `[number, number + duration)`，报告去重后的未匹配数量和最多六条例子。先查其他 build、换装和动态替换，再决定是否补图或改编号。 |
| `NO_LITERAL_*_ASSET`、`DYNAMIC`、`UNKNOWN_BANK`、`EXTERNAL_OR_UNKNOWN` | 沿实际入口核实注册表、变量拼接、分支和原版资源。静态检查只看能识别的字面调用。看见声明也无法证明它实际生效。无法完整分析别名、局部同名函数、跨函数调用和全部控制流。 |
| `EVENT_FRAGMENTS_ONLY`、`UNVERIFIED_EVENT`、`NO_LOCAL_FSB`、`NO_LITERAL_FSB_ASSET` | 核对音频库的文件声明。检查 Designer 的 RIFF FEV 和 FSB5 结构。`PlaySound` 匹配本地工程名和事件路径片段，字符串表无法证明层级顺序和每个音频库的对应关系。用 [音频打包](audio_pipeline.md) 的官方事件报告复核完整路径，进入实际环境逐条触发。 |

修复后复跑相同命令。核对运行副本中的图标、各朝向动作和音效，检查客户端与服务端日志。交付时分别说明已通过的离线检查、尚未解析的引用及实际游戏验收结果。

离线回归可运行 `python -B -m unittest discover -s scripts -p test_assets.py`。测试使用合成资源，仅覆盖结构及引用诊断。
