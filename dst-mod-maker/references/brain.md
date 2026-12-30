# 生物、大脑与行为

## 修改现有大脑的选型

先判断能否唯一定位需要改动的行为，再看改动范围。

| 情况 | 做法 |
|---|---|
| 改动少，能按节点名或父子结构定位 | 用 `AddBrainPostInit("<brain名>", fn)`，回调收到 Brain 实例，从 `brain.bt.root` 找目标 |
| 需要重排大量行为，或无法稳定定位 | 参考同类官方 Brain，在 `scripts/brains/<新名>.lua` 定义专用 Brain。通过目标 prefab 或它的服务端 PostInit 调用 `inst:SetBrain(require("brains/<新名>"))`，保留仍需的原行为 |

官方查 `modutil.lua:AddBrainPostInit`、`brain.lua:_Start_Internal`、`behaviourtree.lua:BehaviourNode`、`entityscript.lua:SetBrain`。注意三点：

- `behaviourtree.lua:WhileNode` 返回 `ParallelNode`，传入的名称落在内部 `ConditionNode` 上。修改条件与替换整个行为要选对层级。遇到重名节点用父子关系消歧，避免固定下标，检查其它模组插入节点后仍只命中预期位置。
- Brain 可能重启，检查 OnStart 和 postinit 的执行次数，防止重复插入节点。
- 替换 Brain 要核对旧 Brain 停止、新 Brain 初始化、原有依赖及其它 mod 对旧类的 hook。自建脑参考同类官方 brains/ 与 behaviours/；按当前源码选择相关节点。

**自定义生物行为的分工**：Brain/behaviour 选择目标、优先级、追逐/逃跑（如 `brains/pigbrain.lua`、`behaviours/runaway.lua`）；locomotor 执行移动请求；SG 处理站立/走跑/攻击等具体状态、动画、动作生效帧、状态打断和退出清理（`stategraphs/SGpig.lua`、`stategraphs/commonstates.lua`）。行为节点在结束追逐时也可调用 `locomotor:Stop()`；SG 内停止移动、锁定动作及退出恢复按状态契约处理。不要写一组仅转发一次调用的函数或另建循环来竞争现有 Brain/SG。冷却可交给 timer 或相关行为/组件，追击过程中持续检查目标和路径，撤退找不到可达位置时结束或重新选择，不强行向不可通行点移动。

## 随从、骑乘与宠物

- 服务端绑定随从用 `inst.components.follower:SetLeader(leader)`。双方都有相应组件时也可从主人端用 `leader.components.leader:AddFollower(inst)`。`components/follower.lua` 与 `components/leader.lua` 在内部维护双方记录，选一个入口即可。换主或解绑时查 `SetLeader(nil)`、`RemoveFollower` 与 `leaderchanged`，检查旧主人计数、回调与忠诚计时。
- **跟宠要先决定主人离线后宠物留在哪里。** 留在世界的随从查 `components/follower.lua:OnSave/OnLoad/CachePlayerLeader/OnPlayerJoined`，用已确认的 userid 匹配玩家。原版重连受距离和忠诚时间限制，永久归属需单独评估。跟主人存读或迁移的宠物查 `components/petleash.lua:OnSave/OnLoad` 和 `migrationpets` 的实际消费者，避免世界与玩家档各保存一只。玩家会话不能依赖世界的旧 GUID 找人，见 [引用恢复](component_system.md) §4。
- 骑乘查 `components/rideable.lua` 和 `components/rider.lua`，驯化查 `components/domesticatable.lua`，宠物的行为树在 `brains/`。
- 所有权/跟随 AI/骑乘/忠诚度/跨洞穴迁移/清理是**一条关系生命周期**，要一致设计；注意 `inst.Follower`（引擎 AddFollower 的视觉句柄）≠ `inst.components.follower`（跟随领导者组件），别混；按实际依赖确认同步、读档和首次接线；跨分片关系需验证。

生物数值（血量、移速、伤害）放 prefab 或组件初始化；冷却、目标、关系归对应组件或行为。新建 Brain 用 `scripts/brains/<名>.lua` + `SetBrain`，自定义节点放 `scripts/behaviours/`；官方 `brains/`、`behaviours/`、`braincommon.lua` 是首选参考。
