# 动作系统与地图交互

新增可点击的玩家动作时，分别核对定义、文本、状态与候选收集。排查时先区分没显示、点击后没进入状态和执行时被拒绝。

| 段 | 落点 | 现场查（官方／符号） |
|---|---|---|
| ① 定义 | `main/actions.lua` | `actions.lua:Action`、`modutil.lua:AddAction` 查字段与签名 |
| ② 文本 | `main/language.lua` 选择独立语言文件，早于 `main/actions.lua` 加载 | 用已本地化的 `STRINGS.ACTIONS.<ID>` 调 `AddAction(ID, str, fn)`，或赋给 Action 对象 `.str` 后注册（变体表用对象形式，`strfn` 返回对应子键）。见 `modutil.lua` 的赋值契约 |
| ③ 状态 | `postinit/stategraphs/SGwilson.lua`、`SGwilson_client.lua` | `AddStategraphActionHandler("wilson" \| "wilson_client", ActionHandler(ACTIONS.X, state或deststate函数))`；`deststate` 按实际端别读权威组件、replica 或已确认存在的共享组件 |
| ④ 收集 | `postinit/componentactions.lua`（由 `main/actions.lua` 转发） | `AddComponentAction` 的类型由实际交互决定，先查 `components/playeractionpicker.lua` 的点击路由及 `componentactions.lua` 各段回调形参，见下表 |

### 定义、注册与拒绝

- `modutil.lua:AddAction` 的三参形式要求 `str` 为字符串，返回已注册的动作对象，可接着设置 `priority`、`distance` 等字段。需要构造器处理关联字段时用 `Action{...}`，再赋 `id/str/fn` 并调用 `AddAction(action)`。两种形式都会写入 `STRINGS.ACTIONS[id]`，按注册顺序分配模组动作编号，各参与端保持同序。
- `entityscript.lua:PushBufferedAction` 先检查 `TestForStart`。除特殊动作外，`action.instant` 或本次 `bufferedaction.options.instant` 为真时直接调用 `Do()`。普通非即时玩家动作在 `wilson` 注册服务端状态，涉及预测时核对 `wilson_client` 的对应状态。客户端缺少 handler 时可能走 `previewaction`，不会自动获得自定义表现。
- `stategraph.lua:StartAction/PreviewAction` 先查 `ActionHandler(action, state, condition)` 的可选 `condition(inst)`。条件拒绝或 `deststate(inst, act)` 返回 nil 时不会进入目标状态。排查执行结果和中断见 [状态图](stategraphs.md)。

### 连续劳作与完工事件

- 区分单击生效、可再次发起动作和目标完工。对照 `SGwilson` 中 `CHOP`、`MINE` 的 `ActionHandler` 和各自的 `PerformBufferedAction` 时间点。成功回调触发时，状态图可能仍有 `prechop`、`premine` 等标签。重发前核对当前角色的动作入口，保留原目标，避免把恢复期的拒绝记成路径或目标失败。
- 查 `components/workable.lua` 中 `working`、`worked`、`onwork`、`workfinished`、`finishedwork` 的先后。普通岩石在 `prefabs/rocks.lua` 的 `OnWork` 中移除，目标自己的完工监听可能已被清理。可在劳作者上听 `finishedwork`，按 `data.target` 和 `data.action` 关联原任务。涉及掉落或采集数量时另查 [产出和实际入包数](loot.md)。
- 回归时逐击记录目标 GUID、剩余工作量、手持工具和失败原因。首击后加入更近的目标，中途让工具耗尽，分别验证续作、换工具和目标失效后的重新选择。

### 组件动作收集：先选交互入口，再定表结构

| 类型 | 玩家如何触发／收集对象 |
|---|---|
| `SCENE` | 直接点击场景目标；收集目标实体的组件 |
| `USEITEM` | 游标持有物品再点目标；收集 active item 的组件 |
| `EQUIPPED` | 装备物品对目标操作；常见鼠标入口收集手部装备组件 |
| `POINT` | 世界坐标，可能有场景 target |
| `INVENTORY` | 物品栏或装备格内的物品操作 |

模组环境用 `AddComponentAction(actiontype, component, fn)`，`modutil.lua` 自动补 `modname`。上表是五类收集入口，参数读 `componentactions.lua` 对应段。另有 `ISVALID`，由 `EntityScript:IsActionValid` 调 `fn(inst, action, right)`。任一匹配返回 true 即通过，模组返回 false 无法否决已通过的原版判断。

`components/playeractionpicker.lua:GetRightClickActions` 先处理 override、操舵等特殊交互，再区分容器界面、游标持物和手部装备。拖材料点普通目标多走 `USEITEM`，点自己查 `INVENTORY`，点地面查 `POINT`。游标空着右键普通场景目标，先看 `EQUIPPED`，没有候选时通常回到 `SCENE`。要临时过滤动作，查 `PushActionFilter/PopActionFilter`，用同一函数解除。过滤栈只选当前生效的一项，注意与其它过滤器的优先级。

收集阶段用两端可读的状态决定是否展示。`bufferedaction.lua:IsValid` 的实例 `validfn` 可在两端运行，`action.validfn` 只在 mastersim 检查。服务端 `Action.fn` 在消耗和发放前仍要核对装备、目标、材料与权限，覆盖排队期间换装或目标失效。

可直接复制 [动作注册](../assets/main/actions.lua) 和 [候选收集](../assets/postinit/componentactions.lua)。入口顺序和配套文件见 [模组结构](mod_structure.md) §2。使用现有动作时只需转发收集文件，避免重复 AddAction 或重复挂状态。把示例的 SCENE.inspectable 换成实际收集对象与组件，保留其它已注册的候选。

若需要从现有候选中移除多个动作，从末尾向前遍历。正序删除会让原本相邻的下一项前移，可能漏掉它。以下片段只能过滤当前回调执行时已经在列表中的候选。核实实际执行顺序，不能把隐藏候选当作服务端权限检查。

```lua
for i = #actions, 1, -1 do
    local action = actions[i]
    if action == ACTIONS.GIVETOPLAYER or action == ACTIONS.GIVEALLTOPLAYER then
        table.remove(actions, i)
    end
end
```

下面是收集表片段。假设 `ACTIONS.MY_ACTION` 已注册，目标有 `inspectable`，且两端都能读到所需标签。按实际交互替换标签和条件。

```lua
local COMPONENT_ACTIONS = {
    SCENE = {
        inspectable = function(inst, doer, actions, right)
            if right and inst:HasTag("my_mod_target") then
                table.insert(actions, ACTIONS.MY_ACTION)
            end
        end,
    },
    USEITEM = {}, POINT = {}, EQUIPPED = {}, INVENTORY = {},
}
for atype, v in orderedPairs(COMPONENT_ACTIONS) do
    for component, fn in orderedPairs(v) do
        AddComponentAction(atype, component, fn)
    end
end
```

**同一 (actiontype, component) 只注册一个收集回调**，多个动作在其内部统一处理。`componentactions.lua:AddComponentAction/RemapComponentActions` 的回调存储与名称表 ID 分配并非同一操作，重复注册会导致覆盖、重复名称与映射问题。两端用确定顺序注册；`pairs` 顺序无保证，字符串 key 用官方 `util.lua:orderedPairs`（`stringidsorter`），不在遍历中修改表。

### 地图界面右键动作：走官方通道，不要自己发 RPC

按当前官方函数追踪完整链：
 
1. `screens/mapscreen.lua:UpdateMapActions` → `components/playercontroller.lua:UpdateActionsToMapActions/GetMapActions/RemapMapAction`。先读官方 map action（如 `actions.lua:BLINK_MAP`）的字段与对应 POINT 收集；地图关闭和输入由官方处理。
2. 自定义地图动作核对 `ACTIONS_MAP_REMAP` 的映射或 `map_only` 的匹配条件。普通收集成功仍可能无法在地图显示，不能只注册 AddAction。
3. 查 `PlayerController:OnMapAction`、`RPC.DoActionOnMap` 与 `networkclientrpc.lua`。优先复用官方主机/客机、预测和 mod action 的分流，无需另写地图右键 RPC 或劫持 MapScreen。
4. ActionHandler 按 instant 与实际预测路径选择，目标坐标、落点、玩家形态、技能与冷却由服务端实际结算入口重新校验。

动作多时按定义、官方包装、收集表和状态图分类组织；小功能复用相近的官方状态和动作链。
