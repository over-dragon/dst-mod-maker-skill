# 编辑已编译动画与导入 Spriter 工程

先确认原件位置和目标。已有成品 ZIP 做小改动时，优先用 `edit_anim.py`。有 Spriter 源文件时，在副本修改时间轴或 PNG 后重新编译。所有命令从 skill 根目录运行，输出必须是未占用的新路径。保留原包，先到独立目录验证，再按用户要求接入模组。

单个部件拆图、换图和 GIF、帧表、视频预览见 [动画制作与预览](animation_creation.md)。只有 ANIM 和附加文件的包拆分时，附件单放在 `attachments.zip`，不要将此附件包作为游戏资源注册。

## 1. 成品 ZIP 的基本操作

```bash
python -B scripts/unpack_anim.py work/source.zip --summary
python -B scripts/unpack_anim.py work/source.zip -o work/before.json
python -B scripts/edit_anim.py work/source.zip --plan work/changes.json -o work/result.zip
python -B scripts/unpack_anim.py work/result.zip -o work/after.json
```

`unpack_anim.py` 的 JSON 供查名、矩阵与帧号。编辑时直接传原 ZIP，保留 BILD 顶点、索引和 UV。编辑器支持根目录含 `anim.bin`（ANIM v4）、`build.bin`（BILD v6）之一或两者的普通包。遇到动态资产、同一包多个来源、重复的 bank + 动作名 + facing 或缺少同包图集，先定位实际源文件。只换动作曲线时，原有 build、图集和附加文件的内容保持不变。输出 ZIP 的压缩方式和时间戳可能不同。

以下示例假定 bank 为 `dots`，动作 `idle` 至少有 6 帧，`dot` 处于 `front` 层，另有 `back` 层和 `tile` 符号。用当前包的真实名称替换示例值。

```json
{
  "rename": {
    "banks": {"dots": "marbles"},
    "build": "marbles_build",
    "symbols": {"dot": "ball"},
    "layers": {"front": "lead"}
  },
  "operations": [
    {"op": "duplicate", "name": "idle", "new_name": "bounce"},
    {"op": "transform", "name": "bounce", "frames": [1, 4], "symbol": "ball",
     "translate": [0, -8], "rotate": 15, "scale": [1.1, 0.9]},
    {"op": "order", "name": "bounce", "layer": "lead", "position": {"after": "back"}},
    {"op": "replace", "name": "bounce", "frames": [3, 5], "layer": "lead",
     "symbol": "ball", "to": "tile", "to_number": 0},
    {"op": "copy", "name": "bounce", "frames": [5, 6], "times": 2},
    {"op": "timing", "name": "bounce", "seconds": 0.5}
  ],
  "keep": ["bounce"]
}
```

### 计划规则

- 用 UTF-8 JSON，键名不能重复。按 `merge` → `rename` → `operations` 数组顺序 → `keep` → `replace_pages` 执行。所有计划中的文件路径相对计划所在目录解析。
- `rename` 会同时更新同包的 build 符号和动画引用。只改某个层引用的贴图符号用 `replace`。只改某个动作名用 `{"op":"rename","name":"idle","new_name":"rest"}`。名字变化还需核对 Lua 中的 SetBank、SetBuild、OverrideSymbol、PlayAnimation 等调用。
- `operations` 的每条都要指定 `name`。同名动作默认覆盖各朝向，可加 `"bank":"marbles","facing":8` 精确选择。facing 用解包值，常见 8 下、2 上、5 左右、255 全向。涉及多朝向时，若某方向无目标符号或帧数不足，分别选中实际方向处理。
- `frames` 是当前时间轴上从 0 开始的左闭右开区间，省略则用全部帧。每次插删后重新计数。`symbol`、`layer`、`number` 同时填写时必须同时命中。`number` 选择贴图编号，不随动画序号自动递增。
- 坐标向右、向下为正。可写 `"pivot":[0,0]` 绕舞台原点旋转、缩放，默认绕每个元素自己的平移点。按舞台轴缩放，再顺时针旋转指定角度，最后平移。负缩放用于镜像。工具重算受影响帧的包围盒。
- `order` 的 `position` 可用 `"front"`、`"back"`、`{"before":"参照层"}` 或 `{"after":"参照层"}`。顺序按前到后排列，数值较小的 zIndex 在前，组内相对顺序保留。用实际预览确认遮挡。
- `timing` 二选一指定 `fps` 或 `seconds`，后者按当前帧数反算帧率。同包事件仍随帧走，需复核状态图里的定时事件和动作结束时机。
- `copy` 默认把选中帧复制到区间之后，可加 `at` 指定插入点，`times` 指定重复次数。复制包含原帧事件。`delete` 删掉区间，`slice` 仅保留该区间。`duplicate` 创建整段动作副本。
- 如有同包 build，会逐个核对 symbol 和编号覆盖区间。动画独立存放时，用顶层 `"builds":["base_build.zip","accessory.zip"]` 提供外部 build，只读验证，发生重名时同包优先、其余取第一份。运行时才绑定的缺失符号可用 `"external_symbols":["swap_marker"]` 明确列出。完全没有 build 的动画包也能改时间轴和矩阵，工具会报告未验证的引用，并按原整帧包围盒保守估算外部图层的范围。新增 `replace` 的目标必须在可用 build 内找到。
- 整页替换使用顶层 `"replace_pages":{"atlas-0.tex":"repaint/atlas-0.tex"}`。要求 KTEX 的尺寸、格式、mip 数一致。UV 和顶点都不会改变，新图排版必须与原页一致。单独改一张贴图时，先确认其实际覆盖范围、透明边缘和共享 UV。

### 拼接和拆分

```json
{
  "merge": ["wave.zip"],
  "operations": [
    {"op":"slice","name":"idle","frames":[0,4]},
    {"op":"insert","name":"idle","source":{"name":"wave","facing":255},"frames":[0,3],"at":4},
    {"op":"delete","name":"idle","frames":[1,2]},
    {"op":"timing","name":"idle","fps":24}
  ],
  "keep": [{"name":"idle","facing":255}]
}
```

`merge` 引入其它包的动作，来源只含动画或与主包的 build 和贴图完全一致。`insert` 从唯一选中的来源动作复制区间，默认接到目标末尾，也支持 `times`。拼入的帧采用目标帧率，未做重采样。合并前先消除动作标识冲突。`keep` 单独用即可按动作筛出一个新包。

```bash
python -B scripts/edit_anim.py work/source.zip --split work/parts
```

每个动作独立写到 `clip_0000.zip` 等文件，共享 build 和对应图集集中在 `shared.zip`。以原始顺序编号，解包摘要可核对 bank、动作名、朝向。使用这些独立动作时需要加载对应 build。支持先 `--plan` 编辑后再 `--split`。

## 2. Spriter SCML 工程

需 Python 和 Pillow。保留 SCML 所在目录下的相对 PNG 路径和原图尺寸。可一步编译并同时保留便于检查的中间 ZIP。

```bash
python -B scripts/pack_anim.py work/demo.scml --fps 30 --source-out work/source_xml.zip -o work/demo.zip
python -B scripts/unpack_anim.py work/demo.zip --summary
```

只要中间 ZIP 时运行 `python -B scripts/import_scml.py work/demo.scml -o work/xml_only.zip`。其中有 `build.xml`、PNG 和工程有动作时的 `animation.xml`。选择官方编译后端时也先经过同一 SCML 解析步骤。

- SCML 1.0 的文件名主干作为 build，entity 名作为 bank，folder 名作为 symbol，timeline 名作为 layer。优先用 `名称-N.png` 的末尾数字作为贴图编号，没有数字后缀时取文件 id。每张图覆盖 1 个编号。动作名后缀按编译器方向规则转换，如 `turn_down` 得到 `turn` 和 facing 8。
- 支持 PNG、sprite、bone、父子骨骼、图层深度、逐帧轴心、缩放和镜像、spin 方向、linear 与 instant、循环和非循环采样。按帧率从 0 毫秒采到动画末端之前，每帧将骨骼姿态转换为平面矩阵。默认每秒 30 帧。成品只保留采样结果，保留原 SCML 方便继续编辑。
- 遇到贝塞尔等其它曲线、透明度动画、声音轨、事件轨、角色映射、非精灵对象或缺少 PNG，先在源工程副本烘焙或处理这些特性。避免把未转换的轨道当作已生效。选用官方打包后端不会扩展这里支持的 SCML 特性。
- 多方向、翻转、层级和动态换装要逐帧预览，在实际客户端检查动画与 Lua 的交互。解析成功并不代表在游戏中显示正确。
