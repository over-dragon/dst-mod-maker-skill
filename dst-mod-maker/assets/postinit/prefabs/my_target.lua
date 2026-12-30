-- 仅用于给已有 prefab 接入交互。自建 prefab 优先在自己的构造函数中设置。
-- 将 my_target 替换为目标名并同步改文件名与转发路径。示例要求目标已有 inspectable。
AddPrefabPostInit("my_target", function(inst)
    -- 两端可读的固定标记。动态可用状态另用网络同步。
    inst:AddTag("my_mod_target")
    if not TheWorld.ismastersim then
        return
    end

    -- 配套实现见 scripts/components/my_mod_target.lua 的 TryActivate(doer)。
    if inst.components.my_mod_target == nil then
        inst:AddComponent("my_mod_target")
    end
end)
