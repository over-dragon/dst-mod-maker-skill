# 兼容层：按实际依赖选择

默认不追加兼容层；用户提出或确认有实际冲突时按需处理。

## 先确认依赖和初始化时机

用实际目录名或 `workshop-<id>` 确认目标。区分本地、创意工坊和测试副本，记录双方版本、实际启用列表、执行入口与端别。

| 想确认什么 | 查哪里 |
|---|---|
| 是否启用 | `modindex.lua` 的 `KnownModIndex:IsModEnabled` 读已保存的启用标记，`IsModEnabledAny` 还考虑临时启停、强制启用。运行期对照 `ModManager:GetEnabledModNames()` 与加载日志 |
| 有无硬依赖 | `modinfo.lua` 的 `mod_dependencies`，结构查 `modindex.lua:LoadModInfo/BuildModPriorityList`。当前这条解析路径排除纯客户端模组。`KnownModIndex:GetModDependencies(modname, true)` 返回递归依赖名称列表 |
| 对方接口是否就绪 | 优先用对方公开接口。确需读取运行期环境时查 `mods.lua:LoadMods/GetMod`，`ModManager:GetMod(modname)` 可能返回 nil，也可能只建好 env、尚未执行对方入口。确认目标导出和可用时机 |

以上全局对象在未设读回退的 mod env 中用 `GLOBAL.` 访问。加载器先建环境，再按 `priority` 从高到低排序，最后逐个执行入口。声明依赖不能保证对方先完成注册。区分 `modimport` 与共享 `require` 缓存，可选依赖缺失才考虑 `pcall`，模块内部报错要保留原因。详见 `mod_structure.md` §2。

## 定位冲突并验证

1. 在隔离环境对照本模组单开、对方单开和共同开启，保留必需依赖。以首条相关报错或首次行为差异缩小范围，加载失败见 `troubleshooting.md`。
2. 追踪同一键或对象的注册、覆盖、最终读取。检查动作 ID、RPC 命名空间、组件和模块路径、翻译键、共享表与函数包装。翻译查 `LanguageTranslator:LoadPOFile`，UI 先确认实际加载的普通或 Redux 路径。
3. 优先事件与官方扩展接口，把适配限制在相关对象。必须包装时调用进入本层前的函数并保留参数和返回值。改上值前核对当前实现及调用方，避免全局替换 PostInit 或吞掉其它模组的错误。
4. 重跑单开与共存场景。按影响检查主机、远端、重载及移除后的行为，确认双方效果各一次、无残留。
