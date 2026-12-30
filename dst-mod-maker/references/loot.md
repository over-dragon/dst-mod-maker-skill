# 掉落、采集与收获

先查目标 prefab、状态图和组件中谁实际创建物品。普通掉落、采集、完工和入包可能发生在不同回调。只在权威端选一个位置改产出，避免在死亡事件、死亡动画和掉落函数各发一份。

## 从需求找入口

| 需求 | 第一处看什么 | 容易误判的地方 |
|---|---|---|
| 击杀加掉落 | 目标 prefab 的 `lootdropper`、死亡状态和 `DropLoot` 调用者 | 并非所有目标都自带该组件，添加组件本身也不会触发掉落 |
| 采矿、砍树、锤拆 | `components/workable.lua:WorkedBy_Internal` 与目标的 `onwork/onfinish` | `prefabs/rocks.lua:OnWork` 可在完工事件前掉落并移除目标。查 [连续劳作](actions.md) |
| 摘取植物 | `components/pickable.lua:Pick/SpawnProductLoot` | 可能直接掉到地面，也可能走库存。`picksomething` 中的 `loot` 可能是单个实体或列表，事件可早于 `GiveItem` |
| 累积产量后收获 | `components/harvestable.lua:Harvest` | 查拒绝条件、产量清零、`onharvestfn` 和默认产物循环，防止回调再发同一批 |

## 修改 lootdropper

- **给原版目标加一种概率掉落**。先查共用表和动态设置是否会覆盖改动。例如 `prefabs/deerclops.lua` 用 `SetSharedLootTable` 定义表，再用 `SetChanceLootTable` 按名引用。在本模组的 prefab PostInit 里改实例，避免改动同名共享表。下面只演示额外增加一次树枝判定，基础概率还可能受幸运值影响。

```lua
AddPrefabPostInit("deerclops", function(inst)
    if TheWorld.ismastersim then
        inst.components.lootdropper:AddChanceLoot("twigs", 0.25)
    end
end)
```

- **覆盖或组合掉落**。`components/lootdropper.lua:SetLoot` 会清掉实例的 `chanceloot/randomloot/numrandomloot`，仍保留 `chanceloottable` 引用。`AddChanceLoot` 逐项判定，`AddRandomLoot` 设置相对权重，还要核对抽取次数 `numrandomloot`。动态设置查 `SetLootSetupFn`，每次 `GenerateLoot` 都会调用，注意重复追加。归属和概率修正查 `GetLuckyUser/GetChance`。
- **只结算一次**。`GenerateLoot` 计算列表，可能调用设置函数、随机抽取并触发事件。`DropLoot(pt)` 默认再计算一次，已有本次列表可用 `DropLoot(pt, prefabs)`。燃烧分支可能改写传入列表，勿传共享表。`SpawnLootPrefab` 已调用 `FlingItem`，无需再抛一次。

## 验收

先用必掉项验证原掉落仍在、额外物品只生成一次、同类其它目标不受影响，再验证概率或权重。采集分别检查空包、满包与合堆，记录地面物品和库存增量。涉及持续进度时补测中断、保存重载和多人同时操作同一目标。
