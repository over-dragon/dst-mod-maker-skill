-- 在 main/actions.lua 中注册动作后导入一次。候选收集在两端运行，只读可同步状态。
-- SCENE      点击场景目标      (inst, doer, actions, right)
-- USEITEM    拿物品点目标      (inst, doer, target, actions, right)
-- POINT      拿物品点位置      (inst, doer, pos, actions, right, target)
-- EQUIPPED   使用装备交互      (inst, doer, target, actions, right)
-- INVENTORY  操作物品本身      (inst, doer, actions, right)
-- 键为收集对象身上的组件名。同一入口和组件的多个动作写在同一个回调中。
local COMPONENT_ACTIONS = {
    SCENE = {
        inspectable = function(inst, doer, actions, right)
            if right and inst:HasTag("my_mod_target") then
                table.insert(actions, ACTIONS.MY_ACTION)
            end
        end,
    },

    USEITEM = {
    },

    POINT = {
    },

    EQUIPPED = {
    },

    INVENTORY = {
    },
}

-- 两端注册顺序必须一致。不要在注册循环外加主世界判断。
for atype, components in orderedPairs(COMPONENT_ACTIONS) do
    for component, fn in orderedPairs(components) do
        AddComponentAction(atype, component, fn)
    end
end
