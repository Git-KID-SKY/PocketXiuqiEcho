# 修齐模组新框架（BP/xiuqi）

旧代码在 `BP/companion/`，入口已改名为 `modMain.py.disabled`，不再加载，只作参考。
旧存档（`echo_companion_*`）不读取；新记录存在 `xq_record_*`。

## 目录

```
common/            两端共用
  config.py        所有 id、存档键、UI 名
  timing.py        所有时间（tick）和距离常数
  events.py        客户端<->服务端事件名
  states.py        伙伴状态机（唯一能改 form/behavior 的地方）
  errors.py        Refused：玩家可见的拒绝
server/
  system.py        事件接线，不写玩法
  store.py         记录读写、玩家持久身份
  record.py        记录结构、公仔物品
  router.py        所有操作的入口：节流、去重、事务（失败自动回滚）、回执
  snapshot.py      发给客户端的视图数据
  features/        玩法模块，一个模块一个文件
client/
  system.py        事件接线，保存最近一次视图
  net.py           发请求（带 op id）
  input.py         输入 -> 意图（每个意图只有一个入口）
  ui/              界面：screens 管理、panel 主面板、pages 页面表、touch 命令按钮
  render/bridge.py 模型/动画的唯一出口（现在全部留空）
```

布局在 `RP/ui/xiuqi_panel.json`，Python 不设置任何控件尺寸和坐标。

## 数据流

```
玩家点按钮 -> client.request('companion.recall')
  -> 服务端 Router：复制记录 -> handler 修改副本、登记撤销动作
     -> 成功：revision+1，写盘，推 Snapshot
     -> Refused：丢弃副本，执行撤销动作
  -> Result 回执（成功/失败文字）
客户端收到 Snapshot -> 面板 refresh、render.apply_snapshot
```

## 状态

- `form`：`stored` 公仔在背包 / `deployed` 实体在世界
- `behavior`：仅 deployed 时有值，`follow` / `wait` / `hand`
- `entity` 为 None 且 form 为 deployed：玩家不在线，回来时重新生成
- `activity`：工作、递物等临时活动，由各 feature 自己管

## 现在能用的

- 进世界自动发一个开局公仔（背包满会定期重试）
- 对地面上表面使用公仔：放出伙伴（落点规则照旧版移植，见 server/placement.py：脚下四角实心整块、排除危险方块、头顶 2 格、5 格内、视线不被挡、面朝主人）
- 按 P / 触屏手持公仔长按 / 交互伙伴：打开面板
- 关闭面板：关闭按钮 / Esc / 安卓返回键（JSON 把 button.menu_cancel 映射到 %xq_close）

## 界面交互约定（照 KID-CameraRevolution）

- 只在 UI 初始化完成、栈顶是 HUD、面板没开着时 PushScreen；关闭只用 PopScreen（恢复鼠标锁定），在面板下一帧 Update 里执行。
- 屏幕继承 common.base_screen，内容在安全区画布 `.../root_screen_panel/window` 下。
- 显示数据全部走 ViewBinder 绑定（`#xq_*`），数据变化只标记 `_dirty`，下一帧 `UpdateScreen(True)`；Python 不直接改控件文字和显隐。
- 按钮 `button_mappings` 为空，名字以 `cmd_` 开头，由 `ui/touch.py` 绑定按下/抬起/取消；命令推迟到 Update 执行，抬起时再检查可用状态。
- 面板被盖住（OnDeactive）时丢弃按压；Destroy 时回调 `closed`，由 ScreenManager 通知服务端结束会话。
- 新增按钮：JSON 里加 `cmd_<事件>@xiuqi.button`，在 panel.py 的 commands 里加同名命令；需要置灰就加 `#xq_can_<事件>` 绑定覆盖 `#enabled`。
- 面板概览页：放出、收回、跟随、等候
- 玩家下线时回收实体，上线后在身边重新生成
- 面板背包页（server/features/inventory.py、client/ui/bag.py）：伙伴背包 27 格、装备 6 格、玩家背包 36 格；点一格选中、再点一格移动/叠加/交换；存入、取出、装备（自动选槽）、卸下、整理。格子是网格 + 集合绑定，点击走原生 collection_details（%xq_slot_*），物品图标是唯一用 Python 设置的控件（SetUiItem）
- 面板工作页（server/features/work.py、client/ui/work.py）：8 个工作模式（跟随陪伴、保护主人、主动攻击、狩猎生物、散步、开凿、种田、剪羊毛），按装备检查能不能选，记在 record['work']['mode']
- 面板补给页（server/features/supply.py、client/ui/supply.py）：食物/工具/方块补给，放进主人背包或丢到面前；伙伴放出且 6 格内，或公仔在主人背包里才补给；设置存在 record['supply']。server/system.py 转发 ItemDurabilityChangedServerEvent、EntityPlaceBlockAfterServerEvent 给它
- 面板外观页（server/features/appearance.py、client/ui/appearance.py、common/catalog.py）：皮肤 0 默认公仔 / 1 修齐（render/bridge.py 读 sections.appearance.skin）；饰品每类一件，存在 record['appearance']['outfit']，显示待模型会话接；改名走二级界面 client/ui/rename.py（xiuqi.rename，PushScreen + createParams 回调）
- 面板设置页（server/features/settings.py、client/ui/settings.py、common/options.py）：6 个开关 + 背负大小/气泡位置 + 召回身边 + 恢复默认；同一份设置也注册进网易原生“模组设置”菜单（client/native_settings.py）。除召回外目前只存数据：TODO(render) / TODO(health) / TODO(speech)
- 寻路与干活（server/features/behavior.py 调度，server/work/ 下 rules 规则、combat 战斗、mining 开凿、utility 种田/剪羊毛；照旧版移植）：跟随（1.8–2.8 格停，>5 格加速，>12 格 3 秒后传送，主人换维度后带过去）、等候、面板开着时暂停；保护/主动攻击/狩猎（近战、射箭、盾牌挡伤害）、散步、开凿（借工具给主人原生破坏方块、砍树补种、挖台阶）、种田、剪羊毛。对记录的修改走 router.apply 事务
- 交互伙伴（server/features/interact.py）：潜行+木棍收回；木棍切换跟随/散步/等候；空手打开面板或接过递来的东西；拿工具/武器/盔甲/盾牌直接装备；食物喂食；带名字的命名牌改名
- 血量与倒下（server/features/health.py）：record['health']/['fallen']；盾牌和盔甲减伤并扣耐久；致命伤害时倒下不死，空手交互并待在旁边 3 秒救起；喂食回血；设置里的“自己吃东西回血”已生效
- 补给新增“递到面前”：伙伴走到主人跟前，空手交互接过，15 秒没接或走远就作罢

## 留空的位置（搜 `TODO(`）

| 标记 | 内容 |
|---|---|
| `TODO(presentation)` | 放出/收回的动作、特效、音效 |
| `TODO(input)` | 牵手等新输入 |
| `TODO(render)` | 外观、饰品、手持姿态、动画相位、干活动作和手持物显示、倒地/救治/吃东西/递物动作 |
| `features/placeholders.py` | 携带方式 |

## 重做一个功能的步骤

1. 在 `server/features/` 新建模块，实现 `register`（登记操作）和 `view`（给页面的数据），从 `placeholders.py` 删掉对应占位类，加到 `features/__init__.py`。
2. 在 `RP/ui/xiuqi_panel.json` 里把该页的 `placeholder_page` 换成真正的控件。
3. 在 `client/ui/pages.py` 把 `PlaceholderPage` 换成新的页面类：`bind` 绑按钮发请求，`render` 只读 `view`。
4. 涉及模型/动画的部分只调用 `client/render/bridge.py`，先留空实现。
