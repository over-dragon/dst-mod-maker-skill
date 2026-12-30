---
name: dst-mod-maker
description: 制作、修改、优化、审查和调试《饥荒联机版》（Don't Starve Together / DST）Lua 模组，解释 Mod API，定位崩溃与联机差异。支持 PNG 与 TEX 图集打包拆图、Spriter SCML、动画 ZIP 修改与预览、骨骼 IK 和关键帧制作、WAV 与 FMOD 音频工程打包、Lua 与资源联合检查。按需核实当前游戏源码。不用于普通游戏攻略。
---

# 饥荒联机版模组制作

按用户目标交付。开发任务逐项落实功能，主动验证能在本地复现的行为。审查、解释或只要求定位原因时保持只读。先确认实际工作副本、运行副本和用户已做的改动。

## 阅读与执行

先选任务，再按所涉及的功能补读专题。**匹配后实际读取相应章节，查当前原版实现及调用方。** 同一阶段已读、仍在上下文的证据可以复用。新子系统、方案变化、用户纠正或上下文压缩后补读受影响部分。多阶段工作简要说明当前参考依据与重点。

### 任务路线

文件相对 `references/`。工程组织是本 skill 的约定，特定项目约束和明确需求优先。

| 任务 | 阅读和执行 |
|---|---|
| 新建模组 | `mod_structure.md` §1–5、`code_style.md`、`workflow.md` §1–2。按需取 `assets/` 骨架，默认在 `<game_root>/mods/` 下建不重名目录 |
| 局部修改或优化 | 读相关 `code_style.md` 章节、`workflow.md` §1 和 §4 相关项。沿原调用链改动，保留无关结构和功能 |
| 整体优化或重构（含「优化这个模组」） | 读 `mod_structure.md`、`code_style.md`、`workflow.md` §3.1/§4。按依赖分阶段采用本 skill 结构，逐项核对原行为、配置、公开接口和旧档 |
| 审查 | 按范围读专题与 `workflow.md` §4，结构审查另读结构与风格。可检查模组目录时按 `verification.md` §2 做相关静态检查。按影响列出触发条件、位置、证据、后果与修法，区分已证实问题、待验证风险和风格偏好 |
| 解释或 API 查询 | 读相关专题和 `api_signatures.md`。用当前源码回答实际端别、参数、调用时机或限制，不展开无关开发流程 |
| 调试、加载失败、性能 | 读 `verification.md` §3、`troubleshooting.md`。取第一条相关错误、前置警告和完整堆栈，按加载阶段定位 |
| 兼容与冲突 | 读 `compatibility.md`。查加载顺序、同一写入点和调用结果，必要时用隔离环境做单开、合开对照 |
| 测试与验收 | 读 `workflow.md` §5、`testing.md`，按功能选已有回归、离线、隔离专服或真实客户端 |
| 发布前或游戏更新 | 读 `verification.md` §4、`workflow.md` §6。按影响复核，不自动发布 |

### 功能路线

多个功能可组合。读对应部分和官方入口。未列功能通过 `feature_map.md` 定位邻近机制。

| 功能 | 入口 |
|---|---|
| 配置、数值、语言、入口、modinfo | `mod_structure.md` §2/§4、`code_style.md` §1/§7 |
| prefab、实体、组件、replica | `component_system.md`、`api_patterns.md` §1。构造与休眠另查 `engine_invariants.md` |
| 事件、任务、休眠、存档与恢复 | `component_system.md`、`engine_invariants.md`、`api_patterns.md` §3 |
| 动作、地图右键 | `actions.md`，从 `assets/main/actions.lua` 注册、转发到 `assets/postinit/componentactions.lua`。涉及状态或预测补读 `stategraphs.md` |
| 状态图、移动预测 | `stategraphs.md` |
| netvar、RPC、分片通信、客户端上报 | `api_patterns.md` §2–4，预测另读 `stategraphs.md` |
| 物品、装备、库存、容器 | `items_ui.md`，图标读 `anim_symbols.md` §5 |
| HUD、弹窗、Screen、控件、按键和焦点 | `ui_screens.md`，动态物品显示另读 `items_ui.md` |
| 战利品、掉落、采集与额外产出 | `loot.md`，连续劳作另读 `actions.md` |
| 配方、科技、制作、食物与烹饪 | `crafting.md`，图标读 `anim_symbols.md` §5 |
| 生物、AI、brain、随从、宠物、坐骑 | `brain.md`，行为状态另读 `stategraphs.md` |
| 新角色、已有角色属性、出生物品、角色资源 | `characters.md`，按需组合技能树与资源专题 |
| 战斗、游戏内武器、投射物、范围效果、buff、生存状态 | `combat.md`，按实际组件查源码 |
| 角色技能树 | `skilltree.md` |
| 轮盘、施法、选点、角色或物品指令 | `spellwheel.md` |
| 世界、地图、地皮、旧档改造、事件、建筑、部署、农耕、海洋、船、钓鱼、洞穴、迁移、场景 | `worldgen.md`，涉及入口读 `mod_structure.md` §2–3 |
| 动画、symbol、皮肤、特效、贴图、shader、音频、相机的运行时行为 | `anim_symbols.md` 对应章节 |
| 制作、转换、打包、预览或检查资源 | 先读 [资源工具](references/asset_tools.md)，再按任务选图片、动画编辑、骨骼制作、音频或联合检查专题。处理现有包先回读真实名称。DST Mod Tool 使用成品 ZIP 或 Bank JSON，区分骨骼工程 JSON |
| 控制台、用户命令与调试 | `troubleshooting.md`、`testing.md` 对应章节 |
| 多系统组织或兼容层 | `mod_structure.md` §6、`compatibility.md`，按需选择 |
| 签名、拼写、枚举、未知 API | `api_signatures.md`，优先当前源码 |

## 事实与源码

- 用 `scripts/locate_scripts.py --json` 定位游戏和源码。默认查当前 `data/databundles/scripts.zip`。外部 ZIP、解包快照按其实际来源确认版本，不能套用本机版本。无源码时说明未核实的行为，继续可完成的静态分析。
- **沿真正生效的路径查证。** 从 mod 可调用入口追到实现、调用方和结果消费者。分清环境包装与内部函数、旧界面与 Redux、实体与组件、专服与有画面的主机。检查同名空实现、废弃警告、注册顺序和回调实参。
- **区分尝试和成功。** 找出权威结算点、成功条件及拒绝路径。事件、动画和进入状态各自证明了什么，要查触发顺序。异步返回时复核对象、状态和本次请求仍有效。包装保留原参数、多返回值及副作用。
- 引擎侧没有 Lua 定义时，核对同版本原版用例、资源与可复现结果。结论给本次核实的文件、符号及必要行号，区分源码、资源证据、经验和推断。
- 不编造 API、资源或 bank/build/symbol。不主动检索订阅库。点名参考模组只提取机制与组织线索，再用原版实现核实。维护专题保留检索入口和易错契约，避免固定源码行号、版本统计和重复 API 表。

## 开发与交付

1. 拆解功能、触发、允许和拒绝条件、装备槽、消耗、状态归属、存档、端别与资源。只问实质改变方案的问题。新建默认写 `all_clients_require_mod = true`，按需求和可行性调整。不主动加配置、兼容层或美术。
2. 附加行为先找成功后的事件，再评估扩展 API、实例包装或改类。共享声明与注册顺序两端一致，结算由服务端校验。按实际构造端和阶段设置守卫。
3. 新建或整体重构时 `modmain` 按序导入 `main`，先 `init`。集中声明 PrefabFiles 和公共 Assets。自建 prefab 正常注册并声明局部资源。`main/` 负责声明和转发，hook 实现统一放 `postinit/`。独立中英文文件与 modinfo 语言覆盖一致。三个入口按职责选择。
4. 以最终代码按 `workflow.md` §4 回查受影响功能、官方调用点和资源。运行 `check_mod.py`，新建及整体重构加 `--new-mod`。区分词法扫描、5.1 解析、资源提示与游戏运行。
5. 按 `workflow.md` §5、`testing.md` 主动执行适用验证。核对实际加载版本、成功结果与关键失败路径。交付说明改动位置、可复现证据和未测边界，分开说明模拟玩家、真实客户端与外部服务。只把确需用户判断或操作的部分交给用户。

## 辅助工具

以下在 skill 根目录运行，也可用脚本绝对路径。源码与静态检查使用 Python 标准库。像素处理和动画制作需要 Pillow，音频编译自动查找本机官方工具。资源脚本先输出到独立目录并回读，按用户目标决定是否接入模组。

```bash
python scripts/locate_scripts.py --json
python scripts/grep_source.py "符号名" --file "components/*.lua" -C 3
python scripts/check_mod.py "<模组目录>" --new-mod --json
python scripts/parse_log.py "<本次日志>" --json
python scripts/locate_tools.py --json
python scripts/check_assets.py "<模组目录>" --json
python scripts/unpack_anim.py "<game_root>/data/anim/<名字>.zip" --summary
```

源码选择见 `api_signatures.md`。检查范围、退出码及工具回归见 `verification.md`。解包器 `-o` 仅新建 JSON 文件。
