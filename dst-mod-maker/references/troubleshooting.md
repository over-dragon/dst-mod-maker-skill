# 从启动到进世界的排错

先找**对应本次运行、正确端、正确副本**的日志。记录游戏版本、分片、模组文件夹名与改动时间。用 `workflow.md` §5 定位日志，优先看报错前发生了什么。只读取与问题相关的段落，分享时隐去账号、地址、聊天和令牌。

```bash
python scripts/parse_log.py "<日志>" --before 8 --after 60 --json
```

脚本只读一份日志，检查常见加载、Lua 错误、启动失败和 QA_FAIL 标记，按行序截取首个候选。多次运行共存时从本次起始行加 `--start N`。`first_issue.line` 为原文件行号，`more_lines` 表示后方还有内容。栈未完整显示就加大 `--after`。退出 1 表示找到线索，0 仅表示未命中，2 表示参数或读取失败。没有标记也要看退出原因、进程状态、警告和预期效果。若首条与问题无关，沿时间线继续。不同端按事件关联，不能只按日志文件名、行号或同名角色归因。

## 1 模组没有加载

| 现象 | 定位路径 |
|---|---|
| 列表看不到、配置面板打不开、`Error loading mod:` | `modindex.lua:InitializeModInfo` → `util.lua:RunInEnvironment`。先查 modinfo.lua 编译与求值，区分缺少文件和代码报错。核对该环境实际注入的变量、配置结构、`api_version_dst` 和 `api_version` |
| `Old API!` 或版本不匹配 | 核对当前 `mods.lua:MOD_API_VERSION`、前端和服务器游戏版本、两端真实模组版本与依赖。先核实变更的 API，别只改版本数字 |
| `Mod had no ... Skipping.` | `mods.lua:InitializeModMain` 允许部分入口不存在。按功能查该跑的入口是否真的被调用、运行阶段是否正确 |
| `Error loading mod!` 或 `Error in modimport:` | 追第一条加载文件及内层报错。`modimport` 相对模组根目录，按原版补后缀。`require` 另查包路径、同名模块与返回值。检查大小写、导入顺序及误用其他阶段的环境。静态辅助用 `check_mod.py --new-mod` |
| 重启后被停用 | 查 `modindex.lua:DisableBecauseBad`、`mods.lua:RemoveBadMod/DisplayBadMods` 及前一次失败的日志。区分不兼容、异常禁用、服端 modoverrides 和实际启用列表。在隔离副本重现，保留玩家存档和原配置 |
| 启动失败且无 Lua 栈 | 先查二进制与数据包是否配套、目录和权限、分片配置、端口占用和前置错误。未进入世界不能判定玩法失败 |

只在需要时查 `modindex.lua` 的 `modsettings.lua` 开发开关。全局强制启用、取消自动禁用或吞掉异常会改变复现条件，不用作修复。

## 2 已加载，运行期异常

- 按堆栈找到首次偏离契约的位置。若是 nil，核对定义与消费时机、实体是否已移除、组件所处端、初始化和卸载路径。若是读档，检查旧字段、引用恢复阶段与目标是否同批加载。
- 主机成功、远端失效时分别跟踪候选、预测、请求、服务端校验、同步、界面首次读取。界面只有重开才正确时先查首次赋值和 dirty 到达的相对时机。仅专服异常优先查本地玩家、输入和渲染依赖。
- 怀疑冲突读 `compatibility.md`。一次只改变一个影响因素。修复后重跑原失败路径和正常路径，记录实际结果。

## 3 命令与诊断入口

- 调试控制台查 `consolecommands.lua`。`ConsoleCommandPlayer()` 可回退到所选玩家、ThePlayer 或 AllPlayers[1]，空专服可能无人。验证多人行为按目标 userid 明确取人，记录请求者及实际作用对象。`c_spawn`、`c_give` 等会改变世界，只在可丢弃测试环境操作。
- 游戏内用户命令从 `modutil.lua:env.AddUserCommand` 进入 `usercommands.lua:AddModUserCommand`，查 `builtinusercommands.lua` 的对应命令、数据字段、参数、权限检查和执行端。投票另查 `env.AddVoteCommand`。改变玩法的操作在服务端验证权限与目标，测试无权限、目标离线和重复请求。
