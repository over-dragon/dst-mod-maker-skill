# 从名称查到实际调用

## 1 选择证据

先定位 `python scripts/locate_scripts.py --json`。检索工具和材料检查可用相同的 `--game-root`、`--scripts-zip` 或 `--scripts-dir` 参数。选定一套源码核对本次问题。

| source_kind | 判断 |
|---|---|
| `installed_zip` | 优先使用。`source_version` 取该安装的 version.txt。检查运行程序和安装目录是否对应 |
| `explicit_zip` | 按指定 ZIP 搜索。若并非本机同一安装包，`source_version` 留空，另核对来源 |
| `unverified_snapshot` | 缺 ZIP 时可用解包目录，或通过 `--scripts-dir <目录> --snapshot` 明确选定。可能混有已删除文件或额外脚本 |
| `none` | 没有可用的官方 Lua。继续核对模组代码、资源和日志，说明哪些行为和调用时机还没核实。确实影响结论时再索取安装路径或源码 |

`version` 是本机安装版本，`source_version` 是当前所选源码能确认的版本。后者为空时不要套用本机版本。

## 2 按问题选入口

```bash
python scripts/grep_source.py "env.AddComponentAction" --literal --file modutil.lua -C 3
python scripts/grep_source.py "function AddComponentAction" --literal --file componentactions.lua -C 12
python scripts/grep_source.py "LoadPostPass" --file entityscript.lua --file components/trap.lua -C 4
```

- mod API 先看 `mods.lua:CreateEnvironment` 和 `modutil.lua:InsertPostInitFunctions`，再读转发目标。环境可能注入 modname、改返回值或只打印废弃提示。组件回调查实际调用者，例如 `entityscript.lua:AddComponent`。
- 组件/replica 查 `components/<名称>.lua` 和对应 `_replica.lua`。网络查 `netvars.lua`、`networkclientrpc.lua`。入口按 `feature_map.md` 选择。UI 顺着当前打开页面的 require 链区分普通界面和 Redux。
- 名称查声明与使用两侧。`prefablist.lua` 列出加载文件，`Prefab(...)` 才给注册名。同文件可返回多个实体，工厂可动态生成名字。材料另核对 `recipes.lua`、物品入包及实际制作路径。
- 引擎方法可能只有 Lua 调用。核对同版本原版参数组合和效果，必要时实测。搜索默认正则，精确字符串用 `--literal`。遇 `truncated` 缩小范围或调 `--limit`，无命中检查拼写和范围。无命中与截断都可能退出 0。
