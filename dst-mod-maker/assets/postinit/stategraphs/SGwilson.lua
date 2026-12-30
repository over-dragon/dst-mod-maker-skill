-- 服务端短动作。在状态的 PerformBufferedAction 时间点执行动作。
AddStategraphActionHandler("wilson", ActionHandler(ACTIONS.MY_ACTION, "doshortaction"))
