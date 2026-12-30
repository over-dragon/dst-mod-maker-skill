# 状态图、动作表现与移动预测

需要新增或改动作时同时读 `actions.md`；SG 的网络端别按实际构造路径决定。按符号检索定义、调用方及相近的原版状态。

## 先选接入与组织方式

| 需求 | 落点与检索入口 |
|---|---|
| 修改原版已有状态/事件/动作路由 | `postinit/stategraphs/<对象>.lua`，用 AddStategraphPostInit 包装相应 onenter/onexit、timeline 或 handler.fn；保留原契约 |
| 给现有图增加状态、图级事件或动作 | `AddStategraphState`、`AddStategraphEvent`、`AddStategraphActionHandler` 分别传图名与 `State{...}`、`EventHandler(name, fn)`、`ActionHandler(action, state, condition)` 实例。普通表无法通过 `stategraph.lua:StateGraph` 的类型检查 |
| 新建生物/自有实体 SG | `scripts/stategraphs/SG<名称>.lua`，定义 states/events/actionhandlers，返回 StateGraph(实际图名, states, events, 默认状态, actionhandlers)，prefab 中 SetStateGraph("SG<名称>") |
| 大量相似技能、攻击或移动状态 | 从多个真实状态中提取共有生命周期和变体参数的构造函数，按系统集中管理；服务端与客户端各有对应的生成/装配方式 |

- 生物 SG 首先查官方同类 prefab、`stategraphs/SGpig.lua`、`SGspider.lua`，复用 `require("stategraphs/commonstates")` 所提供的 CommonStates 与 CommonHandlers。如 AddIdle、AddWalkStates、AddRunStates、AddSleepStates、OnAttacked、OnDeath。按实际动画、组件、标签、状态名及参数选择，不机械加整套状态；复用 handler 同时确认它跳转的状态存在。
- 如果默认状态、走跑、休眠、受击与死亡机制已有通用范式，优先调用官方构造函数。复杂同类状态可统一 onenter 的移动停止、攻击准备、目标和超时，timeline 保留每种动画的生效帧，onexit 统一释放锁、清除临时目标和取消未提交动作。只有多个状态实际共享契约时才提取公共函数，变体的特殊中断和清理仍需保留。
- Brain 决定意图，SG 消费移动/攻击指令和管理状态；locomotor 负责移动执行。主动 AI 的目标、追逐和逃跑详见 `brain.md`。

## 状态的组成与生效时机

按实际行为设计 State，而非先复制某个官方完整 SG：

| 字段 | 职责 |
|---|---|
| name / tags | 状态身份、busy/attack/moving 等标记及实际消费者 |
| onenter(inst, params) | 进入时初始化 statemem、处理移动或动画，并设置需要的超时 |
| timeline / onupdate | TimeEvent(n * FRAMES, fn) 对应动画时机；连续更新才用 onupdate |
| events / ontimeout | 动画结束、输入、受击或超时后的状态转换；同时应考虑异常中断 |
| onexit(inst, nextstate) | 离开旧状态时清理其音效、动画覆盖、移动/攻击锁、任务、临时标记等 |

- 【源码】`stategraph.lua:State` 将 tags、events 组装为映射，构造时对 timeline 按时间排序。追加或替换 timeline 项要保持时间顺序，尽量在图级 PostInit 中完成，避免修改正在执行的共享定义。
- 【源码】当前状态的事件优先：`State:HandleEvent` 调用该状态的 handler，若返回非真值，`StateGraphInstance:HandleEvent` 仍可调用图级 handler；仅需要拦住图级默认行为的回调才返回 true。包装原 handler 时保留其返回值。
- 自定义状态标签用 `inst.sg:HasStateTag` 查询。`stategraph.lua:SGTagsToEntTags` 只把指定标签按端别映射到实体，不能假定 `inst:HasTag` 也看得到。

### 动作成功、拒绝与中断

- 复用官方状态时先查它在哪里提交动作，避免重复提交。自建玩家状态在服务端生效帧调用 `inst:PerformBufferedAction()`。`entityscript.lua` 先发 `performaction`，再执行 `bufferedaction:Do()`，只有成功才返回 true。失败或没有待执行动作时返回 nil。成功后续效果以返回值或对应成功回调为准，不能靠事件名或动画结束推断。直接攻击等另查 combat 的实际结算。
- 若提交后还要继续切态，先保存本次 `statemem`，回调返回后按下节检查状态归属。仍在原状态且动作失败时走失败收尾，跳过成功奖励。中断时只清理本次尚未提交的动作，避免清掉后来排入的动作。
- 回归时分别让目标在生效前失效、角色在生效前后受击或取消。核对失败时不误扣料或发放，成功后不重复结算，各路径能恢复输入、移动、临时动画和音效。

## 状态图与生命周期

- 【源码】hook key 是图名而非文件名；查 `modutil.lua:AddStategraphPostInit` 与 `stategraph.lua:StateGraph` 的装配顺序。PostInit 在 mod actionhandlers、events、states 合并之后执行，同名注册可能覆盖旧定义；按现有对象包裹，不直接替换无关状态。
- `StateGraphInstance:GoToState` 不替调用者决定 busy 是否允许切态。有效切态先调用旧 onexit，再初始化新的 statemem；即使同名重入也重建 statemem。跨态数据用 sg.mem，持续性玩法数据放对应组件。
- **同步回调可能已经切态**。业务调用返回后确认实体有效、`inst.sg` 仍存在且 `inst.sg.statemem` 仍是先前保存的表，仅比较状态名或 `sg.mem` 不够。`entityscript.lua:PushEvent_Internal` 可同步执行普通监听，给 SG 的普通事件则按监听条件排队，`PushEventImmediate` 直接分发给 SG。追时序时查 `stategraph.lua:HandleEvents/GoToState`。
- 动作变速先分清 SG 的 dt、调度任务、绝对冷却和 AnimState 动画倍率；它们不必共用时钟。按 UpdateState、scheduler 及实际表现调用逐项核对。
- 提交前允许取消、提交后可按需求自然收尾；受击、死亡等硬中断仍应清理。按实际状态设计，不为等尾音阻塞必要中断。

## 玩家状态与移动预测

- 从 `prefabs/player_common.lua:SetStateGraph/EnableMovementPrediction` 确认图名和构建端；查 `stategraphs/SGwilson.lua` / SGwilson_client.lua 的同类 ActionHandler 与 State。服务端处理真实结算；客户端只补需要预测或本地播放的状态，调用 PerformPreviewBufferedAction 而非重复业务结算。
- `server_states`、ServerStateMatches、FlattenMovementPrediction 与超时按当前官方同类动作查（如 `SGwilson_client.lua` 中 chop_start）；客户端不是把服务端状态全部复制一遍，延迟补偿也不由模组自创二选一机制。
- 预测开关从 `screens/redux/optionsscreen.lua` 追到 `prefabs/player_common.lua:EnableMovementPrediction` 和 `enablemovementprediction` 事件。自定义移动接管查 `components/playercontroller.lua` 的 DoPredictWalking/DoDirectWalking、RemotePredictOverrideLocomote，参考 `SGwx78_common.lua` 与 `SGwilson_client.lua` 的设备操控状态，按实际 tags 与退出路径恢复预测。
- 移动速度、走跑和停止直接查 `components/locomotor.lua` 的 WalkForward、RunForward、Stop 及其调用者；状态自己的进入/退出与 Brain 的移动意图相协调（`brain.md`）。
- 预测位置可能早于服务器权威位置；预测和非预测路径应汇合到同一权威动作入口，避免重复结算。
