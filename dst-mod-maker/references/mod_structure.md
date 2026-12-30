# 模组结构与文件组织

目录、命名和转发方式是**本 skill 对新建与整体重构的约定**。局部修改保留已有结构，审查时区分风格偏差和实际加载错误。按功能查 `feature_map.md`，组件选型查 `component_system.md`，具体写法查 `code_style.md`。接口和执行顺序用当前源码核对。

## 1 组织方式怎么选（按功能与依赖复杂度，不照搬某个模组的目录）

目录结构由功能决定，按实际需要的子集取用：

| 功能规模 | 组织方式 |
|---|---|
| 只改官方对象、不新增 prefab | 极简：`main/` 清单 + `postinit/` 打补丁，无需 `scripts/` |
| 新增少量 prefab／组件 | 加上 `scripts/prefabs/`、`scripts/components/`，仍以 `main/` 为装配层 |
| 多系统或自有 brain/widget/screen（依赖复杂时） | 按职责细分 `scripts/` 各目录，`main/` 只做清单、`postinit/` 按对象平铺；重构按 `workflow.md` §3.1 分阶段 |

目录按需求选择；复杂系统的可选扩展见 §6，状态图端别见 `stategraphs.md`。

## 2 modmain.lua 只是入口清单

`modmain.lua` 只按依赖顺序 `modimport("main/...")`，由对应的 `main/*.lua` 转发到 postinit。`mods.lua:CreateEnvironment` 定义的 `env.modimport` 按模组根目录找文件，缺少 `.lua` 时自动补上。本 skill 约定省略后缀。

### 哪些文件共享环境

- `modimport` 用 `setfenv(result, env.env)` 执行文件，共享当前入口的环境，每次导入都会执行。跨文件共享的是 env 字段，各文件的 `local` 仍各自独立。`require` 按模块名缓存返回值，不能假定共享 mod env。自有模块用独特路径，依赖的配置或函数可显式传入。
- `CreateEnvironment` 已提供 `pairs`、`ipairs`、`type`、`tostring`、`string`、`math`、`table`、`require`、`Class`、`TUNING`、`GLOBAL` 等。`tonumber`、`assert`、`pcall`、`select`、`unpack` 等未直接注入。新建时在首个导入文件 `main/init.lua` 按模板设置元表，统一读回退到 `GLOBAL`。已有工程不用元表时按需写 `GLOBAL.X`。写入 env 字段与修改共享表的内容要分清，后者会影响其它消费者。
- `modutil.lua:InsertPostInitFunctions` 按执行环境注入 mod API，直接使用包装函数。检查 `isfrontend`、`isworldgen` 和提前返回位置。`modinfo.lua` 有单独的受限环境，见 §4。
- `mods.lua:LoadMods` 在同一 env 先执行 `modworldgenmain.lua`，非世界生成进程再执行 `modmain.lua`。`FrontendLoadMod` 给 `modservercreationmain.lua` 与 `modworldgenmain.lua` 分别建立环境。入口按各自执行路径初始化，不假定其它入口已补元表或提供运行期数据。

### 装配顺序

**顺序表达依赖**：`init` 最先；`language` 选择导入 `string_zh.lua` 或 `string_en.lua`，在动作、配方及使用文本的模块前加载。配置与组件注册早于其消费者；`AddAction` 用已加载的本地化值注册，早于动作收集和 SG handler。

按职责切分 `main/` 下的文件（按实际需要的子集取用，不硬凑）：

```
init / tuning / language / components / prefabs / actions / recipe / cooking /
stategraphs / stategraphs_client / rpc / widgets / screens / containers / writeable /
characters / skilltree / skins / brains / commands / patches
```

**新增右键动作时按需取下面的模板**。文件相对模组根目录，模板在 skill 的 `assets/` 下。若已有相同入口或 hook 文件，将内容合入原文件，避免重复导入。

| 文件 | 职责 |
|---|---|
| [modmain.lua](../assets/modmain.lua) | 先导入 `main/init`。需要完整示例时启用 `main/language`、`main/actions`、`main/prefabs`、`main/stategraphs` |
| [main/language.lua](../assets/main/language.lua) | 选择语言，在两个 `string_*.lua` 中启用同名动作文字 |
| [main/actions.lua](../assets/main/actions.lua) | 定义并注册动作，最后一次性转发到 [postinit/componentactions.lua](../assets/postinit/componentactions.lua)。只有动作候选变更时，可仅保留转发 |
| [main/prefabs.lua](../assets/main/prefabs.lua) | 转发 [postinit/prefabs/my_target.lua](../assets/postinit/prefabs/my_target.lua)，目标已有 inspectable 时添加共享标签和 [服务端组件](../assets/scripts/components/my_mod_target.lua)。自建目标可直接在自身构造中装配 |
| [main/stategraphs.lua](../assets/main/stategraphs.lua) | 转发 [服务端](../assets/postinit/stategraphs/SGwilson.lua) 与 [客户端](../assets/postinit/stategraphs/SGwilson_client.lua) 的处理器。两端示例复用 `doshortaction` |

将 `MY_ACTION`、`my_target`、`my_mod_target`、事件名和占位文案替换为实际标识，路径与文件名同步修改。目标模板仅演示右键触发一次近距离事件，按需求改写组件里的 `TryActivate`。用已有组件结算时省去示例组件和多余的 prefab hook。按 [动作系统](actions.md) 核实交互入口和执行端。未启用的示例和 `assets/templates/` 下的工具测试素材不复制到普通模组。

**本 skill 把 `PrefabFiles` 和公共 `Assets` 集中在 `main/init.lua`**。只声明确需全局加载、未由原版或 prefab 负责的资源，局部 assets/deps 保留在 `Prefab(...)`。`main/prefabs.lua` 只在有 prefab hook 时建，可仅转发一行。加载器实际在 `mods.lua:RegisterPrefabs` 读取 mod env 的声明，`PrefabFiles` 列的是 `scripts/prefabs/` 下的文件名，一个文件可返回多个 prefab。追查名称时看实际返回的 `Prefab`，不要只看文件名。

**两端职责分离是引擎要求；文件分开是推荐结构**：`stategraphs.lua` 与 `stategraphs_client.lua` 并列，`rpc` 单独成文件。依据见 `stategraphs.md`。

## 3 顶层目录按职责划分

| 目录 | 放什么 |
|---|---|
| `main/` | init 集中公共资源/PrefabFiles，其余为配置、语言、声明式注册和 postinit 转发；**不放 hook** |
| `postinit/` | 对官方对象的 hook 与包装按 `prefabs/`、`components/`、`stategraphs/`、`widgets/`、`screens/`、`brains/`、`map/` 分，一文件一对象。跨对象逻辑可平铺为 `actions.lua`、`componentactions.lua` 等 |
| `scripts/` | 模组自有资源：`components/` `prefabs/` `brains/` `stategraphs/` `widgets/` `screens/` `map/` |
| `anim/ images/ sound/` | 美术资源，按 `anim_symbols.md` 处理 |

三个入口按执行职责选择：

| 入口 | 职责 |
|---|---|
| `modmain.lua` | 游戏运行期 prefab、组件、动作、SG、UI、存档及旧档改造 |
| `modworldgenmain.lua` | 新世界生成、地皮定义、布局、room/task/level 和相关世界自定义注册；也会在前端/游戏加载，只有实际依赖 WorldSim 的部分才门控 |
| `modservercreationmain.lua` | 建服前端界面及其资源、配置交互 |

后两个仅有相应需求时建立。兼顾新世界和已存世界的地图功能，见 `worldgen.md`；入口按执行时机选择。

小模组不要照搬大型模组的 `levels/` `languages/dlc_strings/` `tools/` 这类目录。

## 4 modinfo.lua

| 字段 | 说明 |
|---|---|
| `all_clients_require_mod = true` | **本 skill 默认显式写 true**，让服务端和客机都启用。漏写时 `mods.lua:GetEnabledModsModInfoDetails` 按 false 处理。涉及自定义网络字段、双端动作注册或客机资源要核对端型 |
| `client_only_mod = true` | 仅客户端模组，与上一项互斥。确认全部功能可在客机实现时再用 |
| `client_only_mod = false` 且 `all_clients_require_mod = false` | 服务端运行、不强制客机安装；仅在客户端不依赖模组代码/资源/协议时采用 |
| `api_version` | 新建时按 `mods.lua:MOD_API_VERSION` 填写。`modindex.lua:InitializeModInfo` 优先采用已设置的 `api_version_dst`，过高会加载失败，过低会提示旧 API |
| `name` / `description` / `author` / `version` | 按当前 API 的 `InitializeModInfo` 必填校验填写。`version` 是模组自身版本 |
| `version_compatible` | 未指定时取 `version`。`LoadModInfo` 去首尾空白并转小写。`DoesModExist` 有兼容下限时以字符串比较，`"0.10"` 会排在 `"0.9"` 前。涉及协议变更应验证新旧客户端能否正确拒绝或加入 |
| `mod_dependencies` / `priority` | 依赖与加载顺序分开检查，见 `compatibility.md` |
| `game_modes` | 游戏模式在此声明，查 `modindex.lua:LoadModInfo`。`modutil.lua` 的 `env.AddGameMode` 只打印迁移提示 |

**modinfo 沙箱**。`modindex.lua:InitializeModInfo` 只预置 `folder_name`、`locale`、`ChooseTranslationTable`。`util.lua:RunInEnvironment` 直接设置环境，没有标准库全局回退。避免 `pairs`、`ipairs`、`table.insert`、`string.format`、`require`、`GLOBAL` 等，用数值 `for`、`#` 和局部函数。加载报错会标记失败，排查见 `troubleshooting.md`。

按 `assets/modinfo.lua` 用 `locale` 和 `LANGS` 选择双语元信息。运行期用 `LOC.GetLocaleCode()`（`code_style.md` §7）。配置项默认不加，使用者要求再加。

### 模组配置怎么组织（使用者要求加配置项时）

模板 `assets/modinfo.lua` 已含完整生成循环，按它的形状扩展即可。

- `LANGS[cur].config` 每项为 `{key, label, hover, default, {{描述, data}, ...}}`。两种语言只换文本，保持键、默认值和选项数据一致。模板将 `{描述, data}` 转成 `{description=..., data=...}`。共享选项表放在 `LANGS` 外。
- 单元素 `{"分组标题"}` 经模板生成唯一的空描述选项，`screens/redux/modconfigurationscreen.lua` 将它识别为 `is_header` 并隐藏选择器。旧界面路径不同，确认实际入口再改。
- 键加 `modid.."_xxx"` 前缀。在 `main/tuning.lua` 集中读取到本模组的 `TUNING` 命名空间。`modinfo.lua` 的局部变量不会传到运行期。`false` 是有效值，按覆盖值、模组配置、默认值的顺序只对 `nil` 回退。两处都有默认值时保持一致。例如在已取得覆盖值的阶段调用下列函数。

```lua
local function ReadEnabled(override)
    if override ~= nil then return override end
    local value = GetModConfigData("my_mod_enabled")
    if value == nil then return true end
    return value
end
```

- 至少验证未设置、显式关闭、世界覆盖为 `false` 三种情况。查 `modutil.lua` 的 env 包装和全局 `GetModConfigData` 如何选择服务端或本地设置。
- **端与作用域**：客户端本地配置与主机世界 overrides 是不同来源。查实际配置读取、TheWorld.topology.overrides 的初始化时机及前端语言 API；不直接跨入口假定 locale 或世界对象存在。
- 更大规模的做法：按全局、开发、客户端配置分组，只在开发版加载调试配置；如果需要识别发布版本，核对模组自己的目录和发布约定。
- 【源码】世界设置经 `worldsettings_overrides.lua:OverrideTuningVariables` 等函数修改 TUNING，官方模块可能在文件顶部缓存 TUNING 值，晚改不一定影响消费者。世界设置与配置项的区别及入口见 `worldgen.md`。

其它字段（图标、依赖、优先级、分类标签）按当前源码复核后再写，**不凭记忆列字段**。端型判定见 `workflow.md` 第 2 节。

## 5 写入规则

1. 新建模组默认在 `<game_root>/mods/` 下创建不重名目录；修改既有模组先定位实际副本并保持原有架构，优化/重构按需求采用本节约定。
2. 复制 `assets/modinfo.lua`、`assets/modmain.lua`、`assets/main/init.lua` 作骨架，按功能增删 `modimport("main/...")` 行，确保每个启用的 import 都有实际文件。
3. 对照对应功能专题确定文件与依赖，按 §2–3 装配。配方及本地化可按 `assets/main/recipe.lua`、`assets/main/language.lua` 与 `assets/main/string_zh.lua`、`assets/main/string_en.lua` 骨架填写。
4. 美术资源按 `anim_symbols.md` 第 6 节处理：可用工具时接受使用者提供的 png 打包图集、或解包改造官方动画；否则索取素材，不臆造资源文件。
5. 不建空目录、不建无内容的转发文件；目录按实际功能取子集。

## 6 多系统或大型模组的可选组织

按依赖复杂度而非文件数扩展。保持入口和装配清单为单一导入点，内容模块通过 require 复用纯模块；公共数据不散落在各处，整体重构按 `workflow.md` §3.1 分阶段。此节不要求小模组增加目录。

| 目录或职责 | 何时有价值 |
|---|---|
| `main/` | 按系统拆装配清单；配方、烹饪、皮肤、角色、RPC、用户命令等按依赖有序装配，共用 init 与本地化入口 |
| `postinit/<类型>/` | 单对象 patch，有清晰的原对象名；跨对象的系统级包装可在 postinit 平铺 |
| `scripts/datadefs/` | 复杂配置、地皮、物品、皮肤、配方及布局的数据与注册逻辑分离 |
| `scripts/behaviours/` + `scripts/brains/` | 复用 BehaviourNode 和组合行为；具体选型读 `brain.md` |
| `scripts/tools/` | 模组运行期共享模块，由实际需要者 require；开发期资源转换工具及发布文档不要进入运行链 |
| `languages/` | 大量台词与多类翻译的模块；Lua 字符串表与 .po 翻译映射分别管理，.pot 为生成模板；统一合并时点，兼容需求见 `compatibility.md` |
| `levels/` | 世界地皮的美术资源；布局数据在 `scripts/map/` |

世界生成与运行期地图的装配按 `worldgen.md`；前端建服资源按 modservercreationmain 的 FrontEndAssets/ReloadFrontEndAssets 机制核对。世界级系统可各自作为组件挂在实际 world prefab，见世界专题。阅读已有大型模组先追三个入口的实际加载链，再按功能下钻 postinit、scripts 及数据定义。
