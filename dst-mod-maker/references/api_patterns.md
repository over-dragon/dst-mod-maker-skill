# API 选型与组合范式

原则：**有合适事件时先监听；否则优先官方扩展 API，确实不足再改类或覆盖**。使用者未提出兼容要求时不主动加兼容层。

先查 `modutil.lua:InsertPostInitFunctions` 在当前入口注入的接口，再追实际实现与消费者。区分 mod 包装和同名全局函数，例如 `AddComponentAction(type, component, fn)` 由包装层补上 `modname`。组件选型见 `component_system.md`。

## 1 hook 清单（检索方向）

| API | 定义位置 | 用途 |
|---|---|---|
| `AddPrefabPostInit` | `modutil.lua`；执行时机在 `mainfunctions.lua` | 对指定 prefab 追加初始化，fn 在 `prefab.fn` 之后跑 |
| `AddPrefabPostInitAny` | `modutil.lua` | 对所有 prefab |
| `AddPlayerPostInit` | `modutil.lua` | 每个玩家生效 |
| `AddClassPostConstruct` / `AddGlobalClassPostConstruct` | `modutil.lua` | 前者取模块返回的类，后者加载模块后先按类名查全局。两者包装 `_ctor`，在原构造后执行。普通表无构造函数时查实际引用者，见 `code_style.md` §2 |
| `AddStategraphPostInit` | `modutil.lua` | 图名作 key；装完后跑，可改 events / actionhandlers / states。按图实际构造端判断，不机械加 `ismastersim`（`code_style.md` §3） |
| `AddStategraphState` / `AddStategraphEvent` / `AddStategraphActionHandler` | `modutil.lua`、`stategraph.lua` | 分别传 `State`、`EventHandler`、`ActionHandler` 实例。状态和事件按名称、动作路由按 action 对象写入图，重复键会覆盖，别依赖不同模组的覆盖顺序 |
| `AddComponentPostInit` | `modutil.lua` | 改官方组件：加字段／方法、包装现有方法；见 `component_system.md` 第 2 节 |
| `AddReplicableComponent` | `modutil.lua` | 声明自定义组件有 replica |
| `AddBrainPostInit` | `modutil.lua` | 小改且目标节点**有名字**时按 `node.name` 定位；改动多就复制官方 brain 新建再 `SetBrain` 替换，见 `brain.md` |
| `AddTile` / `AddLevelPreInitAny` / `AddRoomPreInit` | `modutil.lua` | 世界生成侧 env 入口，见 `worldgen.md` |
| `AddSimPostInit` | `modutil.lua` | 游戏初始化后执行；用于确实依赖该时机的逻辑，现场核对调用者及世界对象是否已就绪 |
| mod RPC | `networkclientrpc.lua`、`modutil.lua` | 玩家、客户端和分片的收发配对见 §4 |
| `AddMinimapAtlas` / `RegisterInventoryItemAtlas` | `modutil.lua` | 注册小地图／物品栏图集，见 `anim_symbols.md` 第 5 节 |

覆盖前先查目标行为成功时是否已有事件、回调或对应注册 API；改组件实例优先 `AddComponentPostInit`，改动作/状态图优先专用 API。只有需要全局类影响、更早时序或没有合适扩展点才直接改类/模块。

**按生效范围选 hook**：

- 每个玩家都要生效 → `AddPlayerPostInit`；某个角色生效 → `AddPrefabPostInit` 加该角色 prefab 名（如 `wilson`）；`AddPrefabPostInitAny` 对所有预制体都跑，一般用不到。
- 实现背景：`AddPlayerPostInit` 是 `AddPrefabPostInitAny` 外套 `HasTag("player")`（`modutil.lua`）。知道即可，别因此回避 `AddPlayerPostInit`。
- **改单个角色不要用 `AddPlayerPostInit` 挂 `playeractivated` 再筛 `prefab`**：全体玩家都会被挂一遍，直接 `AddPrefabPostInit("<角色名>")`（`code_style.md` §5）。

包装官方方法时应保留原契约：直接 `return old(...)` 会转发全部返回值；后置处理时按当前源码接收并返回全部已知返回值。若需捕获可变数量的返回，Lua 5.1 用 `select("#", ...)` 保存数量及 `{...}`、`unpack(values, 1, n)` 保留中间的 nil，不假定存在新版 Lua 的 `table.pack`。调用参数仍按签名决定，签名可能变化的包装用 `...` 转发（`code_style.md` §4）。

## 2 netvar 选型与同步契约

按当前 `netvars.lua` 的定义、位数与调用者选择最小够用的类型。自定义 prefab 在 SetPristine 与 mastersim 分支前完成双端一致的声明；现有 prefab PostInit 按实际初始化路径处理。

- 具体范围查 `netvars.lua` 和 `GetIdealUnsignedNetVarForCount`。当前 `net_bytearray`、`net_smallbytearray`、`net_ushortarray` 最多各 31 项，避免高频整组改写。
- 开关/持久状态用 net_bool 等状态类型，一次性通知用 net_event；按 `netvars.lua` 的 push/set/set_local 区分事件与状态，新客户端重建不能依靠历史一次性事件。
- 两端声明和顺序必须一致。服务端 `set(x)` 通常在值变化时触发两端 dirty。`set_local(x)` 本身不触发同步或 dirty，服务端调用后下一次 `set` 可强制同步，查 `netvars.lua` 的注释和 `net_event:push`。
- 声明后按业务需要读写：服务端需要同步初值或状态变化时 `set(x)`，消费者需要当前值时 `value()` 或调用 replica getter。若后来创建的 UI 要立即呈现已有状态，可在绑定监听时读取当前值，例如 `widgets/statusdisplays.lua:OnSetPlayerMode` 用 `GetPercent()` 设置血量。

## 3 事件与同步

- 【源码】`PushEvent` 是本地事件派发，不自动跨网络（`entityscript.lua` 的 `PushEvent_Internal`）。
- UI 可通过 netvar dirty → 本地 PushEvent → widget 监听更新。参考 `widgets/itemtile.lua`，处理首次打开和重绑，见 `ui_screens.md`。
- `ListenForEvent` 的回调首参是事件源。跨实体监听时核对来源和解绑，见 `engine_invariants.md` §1。

## 4 RPC 方向

在 `main/rpc.lua` 用稳定的 modid 作命名空间。三个注册函数都收 `(namespace, name, fn)`，表中 `id` 是按相同 `(namespace, name)` 查到的 ID 表。各参与端保持注册名称和顺序一致，发送时再按端分流。

| 方向 | 注册 / 查询 | 调用方式 | 接收回调 |
|---|---|---|---|
| 客户端 → 服务端 | `AddModRPCHandler` / `GetModRPC` | `SendModRPCToServer(id, ...)` | 默认 `fn(player, ...)` |
| 服务端 → 客户端 | `AddClientModRPCHandler` / `GetClientModRPC` | `SendModRPCToClient(id, users, ...)` | `fn(...)`，无 player 前缀 |
| 分片 → 分片 | `AddShardModRPCHandler` / `GetShardModRPC` | `SendModRPCToShard(id, shards, ...)` | `fn(peer, ...)`，peer 是来源分片 |

- `users`、`shards` 分别传 userid、分片 ID 或相应 ID 列表。`nil` 表示向本分片已连接的客户端或已连接分片广播。**定向回复前确认目标存在**，避免查不到用户后误广播。例 `SendModRPCToClient(GetClientModRPC(modid, "result"), userid, request_id, ok)`，客户端接收 `function(request_id, ok)`。
- 服务端以发送者身份为准。注册后显式调用 `MarkUserIDRPC(namespace, name)` 的特殊路径可收到 userid，不能直接访问玩家组件。离线、同名和换角色见 `engine_invariants.md` §3。
- 查 `modutil.lua` 的 env 包装与 `networkclientrpc.lua` 的 `SendModRPCTo*`、`HandleModRPC`、`HandleClientModRPC`、`HandleShardModRPC`、`HandleRPCQueue`。Lua 发送包装把目标和数据一并转给引擎，目标语义对照 `SendRPCToClient` / `SendRPCToShard` 注释，实测定向和广播。

**客户端持续上报**（鼠标坐标、朝向等）：由本地 ThePlayer 周期任务取 TheInput 数据并 SendModRPCToServer；按需用 AddClientModRPCHandler 开关。不要为每个远端玩家挂本机输入任务，停止时清理任务。地图右键优先走官方动作链（`actions.md`）。

**接收端的权威校验**：客户端只发送操作意图和必要参数，服务器用其自己的实体与组件状态判断目标是否存在、类型和数值是否有效、距离/拥有权/权限/冷却是否满足、请求是否仍合法；不可相信客户端的结算金额、伤害、目标状态或重复请求。业务结算集中在服务端入口，预测只做可恢复表现。身份查 handler 实际传入参数，不自行信任 payload 中的玩家标识。GUID 是本地实体表索引，不把一端的 GUID 传到另一端再用 `Ents[guid]` 当作跨端身份；带实体参数的 RPC 要按当前官方序列化契约核对。

**分片与失败路径**。分片 RPC 用于世界进程间通信，明确由哪一分片最终结算。核对来源、目标、世界状态和存档恢复。`HandleRPCQueue` 可忽略失效发送者，同帧递归向本分片发消息也可能丢失。客户端上报按变化合并、限频，`RPC_QUEUE_RATE_LIMIT` 限制发送者待处理队列，不能当作每秒配额。

**验收**。发送调用结束不能证明业务成功。涉及物品、扣费或异步结果时，验证正常请求只结算一次，越权、重复、过期或目标已移除时不误结算。需回执时按请求者与请求 ID 匹配，超时清理等待状态，检查断线、迁移、迟到回复和无关玩家是否收到消息。

## 5 相关专题与自检

- 动作与地图右键见 `actions.md`，预测与相机控制见 `stategraphs.md`，轮盘见 `spellwheel.md`。
- 组件端别见 `component_system.md`，物品栏和 UI 见 `items_ui.md`，视觉跟随见 `anim_symbols.md`。
- 回调参数、同步及结构自检统一按 `workflow.md` §4。
