# 动画制作、编译与预览

已有 ZIP 小改、合并拆分和 Spriter 导入见 [动画编辑](animation_editing.md)。需要新动作时，先按动作意图确定接触点、蓄力、释放与收势，选择最少的独立图层和骨骼。给原画准备分层 PNG，确认各部件轴心、重叠区、前后遮挡和方向，别把整张合成图当成一套骨骼。

## 1. 从可运行示例开始

**在 DST Mod Tool 里看示例，优先用“动画工具 → 加载文件”加载 [test_linkage.zip](../assets/templates/animation/test_linkage.zip)**。选择 Build 和 Bank `test_linkage`，再选 Animation `reach`。若仅需要动作时间轴，可加载 [test_linkage.bank.json](../assets/templates/animation/test_linkage.bank.json)。同名动作只导入一份，缺图时核对是否有相应 Build。

| 文件 | 内容与用途 |
|---|---|
| [linkage.json](../assets/templates/animation/linkage.json) | 本 skill 的骨骼、IK、关键帧源工程，交给 `pack_anim.py` 或 `create_anim.py`。直接交给 DST Mod Tool 会提示缺少 `version`，只补该字段仍缺少烘焙后的 `banks` 等数据 |
| `test_linkage.bank.json` | DST Mod Tool 的 Anim v4 数据，按 bank 分组，方向转动作名后缀，逐帧记录部件变换。没有贴图、骨骼约束或事件，保留源工程与成品 ZIP |
| [test_linkage.gif](../assets/templates/animation/test_linkage.gif) | 从成品渲染的预览，可直接对照连杆动作 |
| `test_linkage.zip` | 编译后的 `anim.bin`、`build.bin` 和贴图页，包含动作、部件与帧事件。模组引用这个 ZIP |
| `--source-out` 生成的 ZIP | XML 和 PNG 中间文件，只用于后续编译 |

`linkage` 指双节连杆。示例自带纯色几何部件，24 fps、25 帧，末端在第 12 帧触达目标并发出 `contact` 事件。帧号从 0 开始。实际工作先复制工程并改名。

```powershell
python -B scripts/pack_anim.py assets/templates/animation/linkage.json --source-out work/src/linkage.zip --bank-out work/review/test_linkage.bank.json -o work/mod/anim/test_linkage.zip
python -B scripts/unpack_anim.py work/mod/anim/test_linkage.zip --summary
python -B scripts/preview_anim.py work/mod/anim/test_linkage.zip --name reach -o work/review/reach.gif
python -B scripts/preview_anim.py work/mod/anim/test_linkage.zip --range 8 16 --columns 4 --scale 2 -o work/review/contact.png
```

`work/src/linkage.zip` 是含 XML 和 PNG 的可编辑中间包。`work/mod/anim/test_linkage.zip` 是游戏读取的成品，包含 ANIM v4、BILD v6 和 KTEX 图集。要仅输出中间包，用 `python -B scripts/create_anim.py rig.json -o work/src/rig.zip`。

已有编译包或单独的 `anim.bin` 可用 `python -B scripts/export_bank.py work/mod/anim/test_linkage.zip -o work/review/extracted.bank.json` 导出动作。使用 `unpack_anim.py -o` 得到的是诊断数据，不能直接充当动画工具的 Bank。方向掩码无法精确表达、名称缺失或方向重名时停止导出，先检查原动画。带事件的动作导出时会提示事件未写入 Bank JSON。遇到哈希表里只有大小写不同的重复拼写，导出、预览和联合检查采用最后登记的名称。成品编辑仍要求原始字节可无损回写，遇到这类包先回到源工程。

## 2. 编写 JSON

- `build`、`bank`、动作、骨骼、部件和图层名用英文字母、数字、下划线、短横线。动作名方向后缀会转为朝向掩码，如 `reach_down` 在 Lua 中用 `reach`。默认 30 fps，可在顶层或每个动作指定整数 `fps`。
- `bones` 按父在前、子在后排列。每个骨骼有唯一 `name`，可设 `parent`、局部 `x`、`y`、顺时针角度 `angle`、正数等比缩放 `scale`。坐标以像素计，向右向下为正。子骨骼继承父骨骼的移动、旋转和缩放。普通父子连接需要指定子骨骼的局部偏移。
- `sprites` 从前到后排列。每个部件自带唯一 `name`、挂载 `bone`、可选 `layer` 和局部变换。素材二选一，用 `"png":"parts/hand.png"` 引用工程目录内的静态 PNG，或用 `"solid":[宽,高,"#颜色"]` 放占位块。`pivot` 是相对图片左上角的像素坐标，默认中心。每边不超过 2048，所有素材总计不超过 3200 万像素。可复用同一 PNG，给各实例不同名称。
- `clips` 内每个动作写 `name`、`frames`（1 到 3600）、可选 `tracks`、`ik`、`events`。`tracks` 按骨骼名列关键帧。每个通道单独插值，初值来自骨骼，最后一个关键帧后保持不变。键按 `frame` 严格升序。`ease` 控制从该键到下一键，可选 `linear`、`hold`、`in`、`out`、`smooth`。旋转角度连续，想转一圈就从 0 写到 360。环形播放要检查最后一帧到首帧是否停顿或跳变。
- 需要手脚抵达指定位置时用双骨骼解析 IK。`upper` 和 `lower` 必须是直接父子且都有正的 `length`。下段起点固定在上段末端。`target` 是世界坐标关键帧，第一键同时给 x 和 y。`bend` 为 1 或 -1，决定弯曲侧。超出可达范围会伸到最近可达位置。不要把同一骨骼分给两个 IK，也不要另给受控角度和下段起点打键。需要固定接触点时给目标连续相同坐标，再移动身体。
- `events` 用 `{"frame":12,"name":"contact"}`。事件随动画帧写入。伤害、物品消耗等仍按实际服务端状态图时机结算。变速后复核 `TimeEvent`、动作队列和结束条件。

下面的部件以距左边 6 像素的点为旋转中心，挂在工程已有的 arm 骨骼上。

```json
{"name":"upper","bone":"arm","png":"parts/upper.png","pivot":[6,12],"layer":"near_arm"}
```

## 3. 重新打包和单部件换图

```powershell
python -B scripts/pack_anim.py work/src/linkage.zip --backend official -o work/official/test_linkage.zip
python -B scripts/symbol_image.py work/mod/anim/test_linkage.zip --symbol tip --number 0 -o work/review/tip.png
python -B scripts/symbol_image.py work/mod/anim/test_linkage.zip --symbol tip --number 0 --replace work/src/new_tip.png -o work/review/variant.zip
```

- 中间 ZIP 根目录接受 `build.xml`（Build / Symbol / Frame 和各自的 PNG）、`animation.xml`（Anims / anim / frame / element、event），或二者。用示例输出查看完整字段。帧的 x、y 表示矩形中心，元素矩阵按 `(a*x+c*y+tx, b*x+d*y+ty)` 应用。build 的 image 字段省略 .png，宽高匹配原图。编译器按官方规则去掉 build 名的最后一个扩展名。
- 默认内置 RGBA，可选 `--format bc3`，官方编译用 BC3。编译前后核对符号、编号区间和图集。缺少本包符号时按警告检查外部 build。同名符号存在但编号不在任何有效区间时应先修正。
- `symbol_image.py` 不指定 symbol 时输出整个 build 的分部件 PNG，按符号哈希和起始编号命名，终端列出对应关系。换图要求相同尺寸，重定向整个编号区间到一张新图集，原图集保留，其他部件不受影响。批量修改或改变轴心时回到源工程重打包，避免连续增添图集。

## 4. 核对预览与接入

- `preview_anim.py` 可以把 `-o` 指向 PNG 帧表、GIF 或 MP4。`--frames -o work/review/frames` 导出透明 PNG 序列。GIF 和 MP4 可设 `--background "#eeeeee"`。`--range START STOP` 左闭右开。固定画布覆盖所选帧的运动范围。存在同名动作时用 `--bank`、`--name` 和 `--facing` 唯一选中。
- 另包贴图用一个或多个 `--build 路径.zip`，按列出顺序优先于同包，缺符号时默认失败。`--allow-missing` 仅供检查其余图层，会报告跳过的引用。`--hide 图层名` 可重复。预览支持标准矩形 BILD 图块和常见的透明区域分块，不模拟运行时换装、光效、shader 或动态资产。
- 对照首、末、接触和反向关键帧，检查关节断裂、穿插、图层、运动范围与脚滑。确认输出动画 ZIP 名称后合入原有 `Assets`，例如 `Asset("ANIM", "anim/test_linkage.zip")`。在对应 prefab 的 AnimState 上调用 `SetBank("test_linkage")`、`SetBuild("test_linkage")`、`PlayAnimation("reach")`。分包时也要声明依赖的 build。
- 运行 [联合检查](asset_validation.md)，再按 [测试与验收](testing.md) 选择实际客户端观察方向、播放时机、预测和联机效果。
