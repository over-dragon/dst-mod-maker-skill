# 配方、制作、烹饪与科技

## 制作栏与扣料

- 在 `main/recipe.lua` 组织配方，参考 `recipes.lua` 和 `recipe.lua:Recipe2`。核对产物 `product`、物品类 `Ingredient` 的真实 prefab ID 和图标。角色属性与科技材料另走 `IsCharacterIngredient/IsTechIngredient`。新增科技查配方的 `level` 与 `TUNING.PROTOTYPER_TREES` 的消费者。
- `modutil.lua:AddRecipe2` 第五参 `filters` 用分类名数组，如 `{"TOOLS"}`。普通新配方按用途明确指定。`AddRecipeToFilter` 按 `recipes_filter.lua` 的 `CRAFTING_FILTERS` 键精确查找，不存在时跳过。自建分类先用 `AddRecipeFilter` 注册，再用大写名关联。配方仍可能出现在默认 MODS 或制作站分类。
- 角色专用配方查 `AddCharacterRecipe` 及 `builder_tag/builder_skill`，改已有配方查 `AddRecipePostInit`。分类只控制展示，制作和扣料要追 `components/builder.lua:HasIngredients/GetIngredients/RemoveIngredients/DoBuild`。测试解锁条件不满足、材料刚好够、放置被取消等路径，核对成品和实际消耗。

## 烹饪与食物

- 烹饪锅查 `prefabs/cookpot.lua` → `components/stewer.lua` → `cooking.lua:CalculateRecipe`。单件烤制另查 `components/cooker.lua:CookItem` 与 `cookable`。成品可食属性查 `edible`。
- 用模组环境的 `AddIngredientValues`、`AddCookerRecipe`，核对适用锅具。`cooking.lua` 会为传入食材重建标签表，改原料先保留原有标签。`test(cooker, names, tags)` 筛出候选，取最高 `priority` 组，再按 `weight` 抽取。对照 `preparedfoods.lua`、`spicedfoods.lua` 检查重叠配方。
- `CalculateRecipe` 返回选中食谱的 `name`，普通烹饪锅用这个产物名生成 prefab。改名时同步核对成品、图标、锅内显示和食谱书。扩展已有食谱先检查共享表和原 `test`，避免影响其它锅具。

制作查询范围和组件扣料顺序见 `items_ui.md`。
