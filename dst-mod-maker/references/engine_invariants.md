# 实体生命周期与 Lua 契约

这些是容易误读的机制。具体回调时机和参数回当前源码核对。

## 1 实体、休眠、查找

- 休眠会停用 Brain/SG 等更新，但不要假定周期任务也会自动暂停。读 `mainfunctions.lua:OnEntitySleep/OnEntityWake`、`entityscript.lua:DoPeriodicTask/DoTaskInTime` 与官方 `components/health.lua:StartRegen`。需休眠停更时按实际逻辑处理 IsAsleep 或暂停任务，唤醒时恢复。
- 任务回调首参是所属实体。`self.inst:DoPeriodicTask(1, Tick, 1, self)` 对应 `Tick(inst, self)`。保留任务句柄，业务停止时 `task:Cancel()` 并清空引用，避免重复启动。
- 普通任务按模拟时间推进。需要暂停期间仍运行时查 `DoStaticTaskInTime` / `DoStaticPeriodicTask`、`scheduler.lua` 和 `update.lua:StaticUpdate`。静态任务与组件的 `OnStaticUpdate(0)` 分开，后者只在服务器暂停分支里调用。
- 查找目标用 `simutil.lua:FindEntity` 与 TheSim:FindEntities 的实际调用；优先用 tags/canttags 筛选，核对距离排序、可见性及过滤回调参数（如 FindEntity 的 fn(目标, 自身)）。不要遗漏 INLIMBO/FX 等真实排除条件。Lua 无法确定的边界由真实游戏验证。
- 朝向、世界与平台坐标查 entityscript.lua 的 GetRotation/方向向量调用；传送查 `components/blinkstaff.lua` 的 Physics:Teleport 及前后处理。
- 需要逐帧推进的组件查 EntityScript:StartUpdatingComponent/StopUpdatingComponent 与 OnUpdate；能由事件或有限任务触发的逻辑按需选择。
- `RemoveFromScene` 进入 limbo，可用 `ReturnToScene` 返回。对玩家或持久实体不要用它做普通视觉隐藏。延时回调访问其它实体前重新检查引用、`IsValid()` 及当前可交互条件。
- `PushEvent` 只在本地派发。`listener:ListenForEvent(event, fn, source)` 回调收到 `fn(source, data)`，省略 source 时才默认使用 listener。取消时用同一个函数和来源调用 `RemoveEventCallback`。`PushEvent_Internal` 会先复制回调列表，不依赖跨实体顺序或本轮中途解除监听来阻止结算。
- AddPrefabPostInit 的执行在 prefab 构造之后，实际下钻 `mainfunctions.lua:SpawnPrefabFromSim` 与 modutil.lua；两端构造的普通网络实体按 `code_style.md` §3 分权威逻辑和共享逻辑。

### 清理时先确定谁被移除

| `entityscript.lua` 路径 | 组件会收到什么 | 应做的清理 |
|---|---|---|
| `inst:RemoveComponent(name)` | `cmp:OnRemoveFromEntity()`，此时 `inst.components[name]` 已清空 | 宿主仍在。取消本组件挂在宿主上的任务、监听和外部注册，保留别人的任务 |
| `inst:Remove()` | `onremove` 后清理本实体监听、取消其 pending tasks，再调 `cmp:OnRemoveEntity()` | 解除仍在其它对象上的引用、效果和任务，不等拆组件回调 |

两条路径都要释放同一资源时，可共用一个可重复调用的清理函数，参考 `components/container.lua`。分别测试拆除再挂回、直接销毁，检查任务与监听数量。

## 2 Lua 陷阱

- 多返回值在参数列表中间只展开一个，最后一个表达式或直接 return 才可完整传递；配合 select/unpack 保留 nil。
- `inst.F = LocalF` 只是复制函数引用；改 inst.F 影响运行时表查找，不影响文件内直接调用 LocalF 的位置。改函数前同时查定义与调用者。

## 3 执行端与玩家身份

- 本分片权威判定用 `TheWorld.ismastersim`，洞穴服同样为真。仅主分片负责的逻辑用 `TheWorld.ismastershard`，查 `prefabs/world.lua`。本地表现先排除专服 `TheNet:IsDedicated()`，再看玩家和 HUD 是否已就绪。带画面的主机也会执行权威逻辑。
- 即时操作从服务端 RPC 的发送者或动作的 `act.doer` 确认请求者。`ThePlayer` 只代表本机玩家。多人同名、距离变化时，显示名、最近玩家和 `AllPlayers` 下标均不能用作归属。
- `prefabs/player_common.lua:OnSetOwner` 设置 `userid`，构造期可能是空串。跨重连只保存已确认的非空 `userid`，执行时用 `networking.lua:LookupPlayerInstByUserID(userid)` 在当前 `AllPlayers` 里重新找。人已离线、换分片或实例已替换时，按业务取消或等待重新接入。延迟回执还要核对原请求是否仍有效。
- `GUID` 用于当前进程实体查找或本次存档的引用映射。跨端 RPC 见 `api_patterns.md` §4，存档与玩家会话的不同路径见 `component_system.md` §4。
