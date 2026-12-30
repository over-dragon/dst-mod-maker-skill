# 界面、弹窗、焦点与按键

## 选择入口

| 需求 | 当前源码入口 | 设计要点 |
|---|---|---|
| 常驻状态、按钮或小面板 | `widgets/controls.lua`、`screens/playerhud.lua`、`widgets/widget.lua` | 在目标控件构造后用 `AddClassPostConstruct` 和 `AddChild` 接入。库存与容器另见 [物品与 UI](items_ui.md) |
| 标题、正文、确认或取消 | `screens/redux/popupdialog.lua`、`widgets/redux/templates.lua` | 复用现成弹窗，核对按钮、取消与手柄的回调 |
| 独立交互界面 | `widgets/screen.lua`、`frontend.lua:PushScreen/PopScreen` | 从 `Screen` 派生，初始化 `Screen._ctor`。参照 `TEMPLATES.ScreenRoot` 的缩放与锚点，设置 `default_focus` |

游戏内 HUD 只在本地玩家与 HUD 就绪后操作。用 `TheNet:IsDedicated()` 排除专服，非专用主机也有画面。前端菜单可能没有玩家。只为本地玩家创建界面，避免在每个联网玩家的 PostInit 注册全局按键。`SetModHUDFocus`、`AddClassPostConstruct` 等模组环境函数若在独立 `require` 模块中需要，可从装配层传入回调。

## 打开、输入与关闭

1. 用 `TheFrontEnd:PushScreen(screen)` 进入独立界面，保存自己的实例。重复打开时检查已有实例；关闭时用 `TheFrontEnd:PopScreen(screen)` 指定对象，避免异步回调弹掉上层界面。按需在 `OnBecomeInactive` 暂停交互，`OnBecomeActive` 恢复，保留基类的焦点处理。
2. 在 `OnControl(control, down)` 先让基类和聚焦的子控件处理。命中后返回 true，确认或取消只在选定的按下或释放阶段执行一次。原始键盘输入查 `OnRawKey`。手柄检查默认焦点、控件间跳转和返回路径。
3. `screens/playerhud.lua:HasInputFocus` 会检查顶层界面、文本输入等。独立界面压在 HUD 上时已有相应判断。若 HUD 内嵌控件需要独占输入，打开时调 `SetModHUDFocus(focusid, true)`，关闭或隐藏时用同一 ID 传 false。`SetModFocus` 按模组名和 ID 记录布尔值，同时存在的控件要能分别释放。
4. 只有需要跨界面的快捷键才接 `TheInput:AddKeyDownHandler` 等全局监听。玩法快捷键触发前检查当前界面和 HUD 输入焦点，避免打字、开地图或另一个面板时误触。保存返回的句柄，按所属对象生命周期调用 `handle:Remove()`，查 `input.lua` 和 `events.lua`。
5. `Screen:OnDestroy` 默认调 `Kill`。被覆盖的界面可直接销毁，不能只依赖失焦回调清理。覆盖销毁函数时保留基类处理，另行取消全局监听、外部定时任务和本控件的焦点。`Widget:Hide` 可再次显示，需按需停更并在重开时刷新。

## 同步与验证

打开和重连时先读取当前 replica 或 netvar，再监听变化。按钮只提交请求，实际权限、目标、材料和冷却在服务端核对，见 [联机与 RPC](api_patterns.md)。请求返回时确认原界面仍有效，避免旧结果更新新窗口。

分别检查主机和远端客机的首次打开、连续开关、聊天时按键、弹窗覆盖后返回、请求途中关闭、拒绝后的按钮恢复。专服只验逻辑与加载，显示、输入和手柄要在对应客户端观察。
