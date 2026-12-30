# 静态自检与问题排查

## 1. 自检与交付

先核对当前运行副本、加载路径和游戏版本，再用适合的静态检查。开发任务按 `workflow.md` §5 和 [测试与验收](testing.md) 主动运行可用的项目回归和隔离测试。交付说明实际结果、运行环境、替身和未测边界。按用户要求只做审查时给出证据与修法，保留原文件。

## 2. 静态检查脚本

涉及资源时另跑 `python -B scripts/check_assets.py "<模组目录>" --json`。该命令的退出码、动态引用和外部资源边界见 [资源与 Lua 联合检查](asset_validation.md)。下表仅针对 `check_mod.py`。

```bash
python scripts/check_mod.py "<模组目录>" --json
python scripts/check_mod.py "<模组目录>" --new-mod --json
```

纯标准库，只读。自动查找 Lua 5.1 解析器。可用 `--luac <可执行文件>` 显式选择，或 `--no-luac` 只做词法扫描。解析使用 `luac -p` 或 `loadfile`，不执行模组代码。Lua 5.4 的检查不能代替 5.1。无兼容解析器时继续可完成的工作，如实说明限制。

| 退出码 | 如何解释 |
|---|---|
| 0 | 所有 Lua 由 5.1 解析器实际解析，未发现语法错误。仍需单独看资源和约定提示 |
| 1 | 语法错误或词法疑点，查 `SYNTAX_ERROR` 和 `SYNTAX_SUSPECT` 区分 |
| 2 | 参数、输入、显式指定的解析器或源码不可用 |
| 3 | 未全部实际解析。看 `file_checks.method` 中的 `heuristic_only`、`unreadable` 和 `syntax` 中的具体原因 |

- 非 UTF-8 文本标记 `ENCODING_FALLBACK`，替换字符只用于辅助扫描，5.1 解析器读取原文件。Lua 字节码跳过并标记 `LUA_BYTECODE_UNSUPPORTED`。词法检查通过不能证明语法有效。
- `assets` 核对常见字面量 Asset 路径及大小写，包括 SOUNDPACKAGE、动态动画、脚本和字体。`ASSET_UNRESOLVED` 还要回查原版和依赖资源。动态、转义、未知类型或按名称注册的资源标 `ASSET_UNCHECKED`。检查 XML 的 Texture filename 相对图集路径，区分 `ATLAS_TEXTURE_UNRESOLVED`、`ATLAS_TEXTURE_UNCHECKED` 和 `XML_UNCHECKED`。文件存在也要核对格式、图名、UV 和实际显示。
- 新建或整体重构用 `--new-mod`。`new_mod` 提示入口、装配层 hook、公共声明、手工注册、重复资源、配方分类和材料疑点。字面量 `modimport` 从模组根目录核对，自动补 .lua 后缀，区分 `MODIMPORT_MISSING` 和 `MODIMPORT_UNCHECKED`。普通局部修改按需使用，不用结构提示推断运行错误。
- 材料检查与 [源码检索](api_signatures.md) 共用选源规则，额外选源参数仅随 `--new-mod` 使用。`ingredient_source` 记录来源、版本、状态及 `matches` 命中位置。检查本地 `Prefab`、当前原版 `recipes.lua` 的 `Ingredient` 与 `prefabs/` 的 `Prefab` 字面量。仅有同名文件无法证明 ID 已注册。`INGREDIENT_UNVERIFIED` 表示在已查范围无直接依据，`INGREDIENT_UNCHECKED` 表示动态表达式或缺可用证据。继续检查工厂生成、依赖注册、物品能否入包及制作扣料，勿自动替换 ID。
- 资源和工程提示不影响语法退出码。工具无法完整验证 modinfo 执行环境、PrefabFiles 加载、语言键、回调参数、跨端顺序及运行时注册。仍要对照最终代码与调用方。

## 3. 崩溃与性能排查

[加载与运行排错](troubleshooting.md) 包含日志工具、入口与禁用流程。沿首条相关堆栈查根因，避免用无条件 nil 返回或大段 pcall 掩盖状态损坏。`workshop-<id>` 要结合实际启动路径和内容目录定位，不能仅凭同名文件认定加载副本。

性能问题先用同一可复现场景测量。区分服务端、网络和客户端，核对高频实体查找、更新任务、重复监听、RPC 数量、UI 刷新与清理。修改后用相同条件对照，并检查玩法结果。

## 4. 发布前检查与版本升级复核

发布前按影响复核 modinfo、配置、资源、生命周期、存档、界面、联机和本地化。角色名单和图标消费者查当前实现。保留现有 mod.manifest 和 Workshop 内容。发布、安装、打包按用户授权范围处理。

游戏更新后用 `locate_scripts.py --json` 确认源码版本，再查受影响 API 的调用方、时序和资源。维护 skill 工具时在 skill 根运行以下自包含回归，无需安装游戏。测试用例的模拟解析器仅覆盖调用和退出码逻辑。

```bash
python -B -m unittest discover -s scripts -p "test_*.py" -v
```

完整资源回归需 Pillow。默认回归不调用外部编译器。已安装 Windows 版 Mod Tools 时，可在当前 PowerShell 进程设置 `$env:DST_TEST_OFFICIAL="1"` 后再次执行上面的命令，另测官方图片、动画、音频编译和临时模组接入。完成后还原环境变量。

专题或路由变更按 `testing.md` §4 做相应独立任务。
