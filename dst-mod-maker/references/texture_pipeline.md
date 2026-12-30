# 图片与图集

## 从 PNG 打包

从 skill 根目录运行命令，将 `src/` 与 `out/` 换成独立的素材和输出目录。工具只新建文件，遇到重名先换一个输出位置。确认游戏里的引用后再把 XML 和 TEX 一起放入模组。

```powershell
python scripts/pack_texture.py src/logo.png -o out/modicon.xml --name modicon.tex
python scripts/pack_texture.py src/acorn.png src/acorn_full.png -o out/images/inventoryimages/items.xml
python scripts/pack_texture.py src/avatar_sprig.png -o out/images/avatars/avatar_sprig.xml --format rgba
python scripts/pack_texture.py src/panel.png -o out/images/ui/panel.xml --backend official
```

- 每次产出一份 XML 和一个同名 TEX。每个 PNG 的文件名去掉扩展名再加 `.tex` 就是元素名，单图可用 `--name` 覆盖。文件名不能含路径，不允许只有大小写不同的两个元素。推荐用模组前缀和小写英文。
- 像素处理需要 Pillow，建议使用带 BC3 编码器的新版。默认 `--backend auto --format bc3` 先用内置 KTEX 写入和 Pillow 压缩，缺少 BC3 编码时自动查找本机 Klei TextureConverter。`--backend builtin` 禁止调用外部程序，`--backend official` 强制在独立临时目录调用官方工具。可传 `--tools-root "<Don't Starve Mod Tools 目录>"`。两种后端共用图集布局与 XML 写入。
- BC3 适合大多数图标与动画页，有块压缩损失。小字、细线或半透明渐变出现色块时优先试 `--format rgba`，占用更多空间。两种格式都会预乘 Alpha，反复解包重打会积累舍入误差，保留原始 PNG。
- 保持原图尺寸与透明留白，画布按 2 的幂补齐，最大 8192×8192。布局放不下时拆成多个图集。元素 UV 采用左下角原点和默认半像素内缩，1 像素边改用 1/4 像素。多图默认每边向外复制 2 像素，单图默认 0。缩小时串色可尝试 `--padding 4` 或分图。
- 默认生成到 1×1 的完整 mip 链。仅在目标用途明确需要单层时传 `--no-mips`。输入为静态 PNG，APNG 应先拆成帧。动画的帧名、符号与时间轴另走动画工具。

## 拆图与验证

```powershell
python scripts/unpack_texture.py out/images/inventoryimages/items.xml --summary
python scripts/unpack_texture.py out/images/inventoryimages/items.xml -o review/sprites
python scripts/unpack_texture.py out/images/inventoryimages/items.tex -o review/page.png
python scripts/unpack_texture.py out/images/inventoryimages/items.tex --mip 1 -o review/half.png
```

`--summary` 只用 Python 标准库，检查 KTEX 头、各层尺寸、行距和长度。传入 XML 时还检查同目录纹理、元素重名与 UV，JSON 的元素框为 PNG 左上角起算的 `[左, 上, 右, 下]`，右、下边界不含在内。支持单页 UTF-8 XML 及 OpenGL 2D 的 BC1、BC2、BC3、RGB、RGBA。默认翻转回 PNG 方向并反预乘，仅已确认源纹理存直通 Alpha 时用 `--straight`。

## Lua 引用

| 用途 | 文件、元素与调用 |
| --- | --- |
| 模组列表图标 | 模组根目录放 `modicon.xml` 和 `modicon.tex`，元素也叫 `modicon.tex`。在 `modinfo.lua` 写 `icon_atlas = "modicon.xml"` 和 `icon = "modicon.tex"`。查 `modindex.lua` 对两个文件的检查。 |
| 物品和配方 | `images/inventoryimages/items.xml` 配 `items.tex`，元素可为 `acorn.tex` 与 `acorn_full.tex`。按 [anim_symbols.md](anim_symbols.md) 第 5 节注册字符串和 hash 两种键。 |
| 小地图 | 用 `AddMinimapAtlas("images/map_icons.xml")` 注册，在实体设置 `inst.MiniMapEntity:SetIcon("acorn.tex")`，核对 `modutil.lua` 以及相近 prefab 的组件创建。 |
| 角色 | `characterutil.lua` 中普通盾形画像用 `bigportraits/sprig.xml` 和 `sprig.tex`，皮肤另查 `_oval.tex`。头像看 `widgets/targetindicator.lua` 的 `avatar_sprig`、`avatar_ghost_sprig` 与状态后缀，默认路径 `images/avatars/`。自检按钮看 `widgets/inventorybar.lua` 中的 `self_inspect_sprig`。 |
| UI | `widgets/image.lua` 的 `Image("images/ui/panel.xml", "panel.tex")` 取 XML 元素名。根据界面尺寸检查拼接边、半透明底色与缩放后的可读性。 |

按现有工程组织，把实际使用的声明合并到已有的 `Assets`。以下示例包括一页物品图集和一张 UI 图。

```lua
table.insert(Assets, Asset("ATLAS", "images/inventoryimages/items.xml"))
table.insert(Assets, Asset("ATLAS", "images/ui/panel.xml"))
table.insert(Assets, Asset("IMAGE", "images/ui/panel.tex"))
```

检查新产物时先看拆出的 PNG 的上下方向、内容边界、颜色和透明边缘。客户端再核对首次加载、配方与背包图标、缩放及状态切换，记录实际观察结果。结构校验无法证明客户端的显示效果。
