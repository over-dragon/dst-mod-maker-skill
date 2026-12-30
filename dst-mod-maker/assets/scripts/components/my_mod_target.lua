-- 服务端目标组件示例。已有合适组件时直接调用它，省去本文件与对应的 AddComponent。
local MyModTarget = Class(function(self, inst)
    self.inst = inst
end)

function MyModTarget:TryActivate(doer)
    -- 示例对近距离交互发出事件。按实际玩法补充权限、冷却、材料与结算逻辑。
    if not doer:IsNear(self.inst, 3) then
        return false
    end
    self.inst:PushEvent("my_mod_activated", { doer = doer })
    return true
end

return MyModTarget
