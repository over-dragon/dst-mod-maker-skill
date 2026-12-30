-- 示例动作。把 MY_ACTION、my_mod_target 和组件方法换成实际名称。
-- 先在两个语言文件中启用对应文字，再从 modmain.lua 导入本文件。
local function ActivateTarget(act)
    local target = act.target
    local doer = act.doer
    if not TheWorld.ismastersim
        or not (doer and doer:IsValid())
        or not (target and target:IsValid() and target:HasTag("my_mod_target")) then
        return false
    end

    -- 实际组件在服务端复核权限、距离和冷却，完成结算后返回成功与否。
    local component = target.components.my_mod_target
    if component == nil then
        return false
    end
    return component:TryActivate(doer)
end

local MY_ACTION = AddAction("MY_ACTION", STRINGS.ACTIONS.MY_ACTION, ActivateTarget)
MY_ACTION.rmb = true

-- 所有被引用的动作定义完成后，再统一导入收集钩子。
modimport("postinit/componentactions")
