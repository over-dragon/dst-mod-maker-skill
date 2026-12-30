# 技能树：注册、表现和生命周期

## 新角色与已有角色

- **新角色**可在 `main/skilltree.lua` 装配。按 `prefabs/skilltree_wilson.lua` 等定义准备节点和分组，先加载文本，再在界面和游戏逻辑首次读表前完成注册。`prefabs/skilltree_defs.lua:BuildAllData` 是局部函数，可参考其顺序。模组使用导出的 `CreateSkillTreeFor`，它先创建元数据再写入技能表。直接给 `SKILLTREE_DEFS` 的新角色键赋值可能在 `__newindex` 里访问空元数据。
- **扩展已有角色**先区分调整效果与修改拓扑。只调整效果时保留原回调及其它模组改动，按现有组织由 main 转发 postinit。增删节点或连线时核对原树、派生的前置条件、布局和 RPC 映射。重新构建会替换元数据，检查原先的背景与扩展字段是否保留。

以下是新角色装配片段，`character` 为角色 prefab 名，`data` 为已构建的完整定义。若沿用官方构造器形式，传入 `defs.FN` 生成 `data`。背景设置和自定义函数按需提供。

```lua
local defs = require("prefabs/skilltree_defs")
local function RegisterCharacterTree(character, data)
    defs.CreateSkillTreeFor(character, data.SKILLS)
    defs.SKILLTREE_ORDERS[character] = data.ORDERS
    if data.BACKGROUND_SETTINGS then
        defs.SKILLTREE_METAINFO[character].BACKGROUND_SETTINGS = data.BACKGROUND_SETTINGS
    end
    if data.CUSTOM_FUNCTIONS then
        defs.CUSTOM_FUNCTIONS[character] = data.CUSTOM_FUNCTIONS
    end
end
```

## 验证关键路径

- 装配文件用本模组的角色名和定义调用上面的函数。检查 `root`、唯一的 `defaultfocus`、每条 `connects` 与 `locks` 的引用、节点的 `group/pos/tags` 和 `ORDERS`。缺失的连接目标可能在生成反向关系时直接报错。界面查 `widgets/redux/skilltreebuilder.lua:CreatePanel/CreateTree` 与 `skilltreewidget.lua`，核对 `STRINGS.SKILLTREE.PANELS`、图标与背景。自建图集查 `RegisterSkilltreeIconsAtlas`、`RegisterSkilltreeBGForCharacter`。
- `CreateSkillTreeFor` 按 `orderedPairs` 分配 RPC ID，插入新键会影响后续编号。用 `skilltreedata.lua:GetSkillNameFromID/GetSkillIDFromName` 核对双端映射。接近容量时查 `SN_SKILLSELECTION` 注释和计数告警，只对分配 ID 的技能计数。初选同步、其他玩家查看与本地界面分别验证。
- 查 `components/skilltreeupdater.lua` 的 `ActivateSkill/DeactivateSkill`、`OnLoad/SendFromSkillTreeBlob`。服务端节点回调收到 `inst, fromload`，客户端另有激活和取消事件。运行期用 `IsActivated/GetActivatedSkills` 查询，经验与可用点数查 `GetSkillXP/GetAvailableSkillPoints`，不直接修改内部集合。
- 属性、倍率、配方和动作等效果按实际激活状态协调，保证重复激活/取消/读档不叠加、不误清理其它来源；属性变化核对组件 setter、当前值、replica 和 HUD。优先节点回调/已有事件，只有确认存在遗漏的变化路径才补定时核对。
