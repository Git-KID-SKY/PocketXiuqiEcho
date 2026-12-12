# -*- coding: utf-8 -*-
"""主面板，交互照 KID-CameraRevolution 的预设库页（LibraryScreen）：

* 布局全在 RP/ui/xiuqi_panel.json；屏幕继承 common.base_screen（安全区适配）。
* 显示数据走 ViewBinder 绑定（#xq_*），数据变了只标记 _dirty，下一帧 UpdateScreen(True)。
* 按钮由 TouchButtons 绑定按下/抬起/取消，命令推迟到 Update 执行。
* Esc / 安卓返回键：JSON 把 button.menu_cancel 映射到 %xq_close，和关闭按钮走同一个 close()。
* 关闭只用 PopScreen（引擎恢复鼠标锁定和视角）；被拒绝时保持可用并提示。
* 生命周期标记：_ready（已创建未关闭）、_active（没被别的界面盖住）、_closing（等下一帧出栈）。
* Destroy 时调用打开方传入的 closed 回调，由 ScreenManager 通知服务端结束会话。
"""
import mod.client.extraClientApi as api
from ...common import config
from ...common.util import native
from .pages import PAGE_KEYS, ACTIONS, ACTION_REQUESTS, action_allowed
from .touch import TouchButtons, log
from .bag import BagPage, BUTTONS as BAG_BUTTONS, collection_index
from .overview import OverviewPage
from .work import WorkPage
from .supply import SupplyPage, BUTTONS as SUPPLY_BUTTONS
from .appearance import AppearancePage, BUTTONS as APPEARANCE_BUTTONS
from .settings import SettingsPage, BUTTONS as SETTINGS_BUTTONS

Screen = api.GetScreenNodeCls()
Binder = api.GetViewBinderCls()
Request = api.GetViewViewRequestCls()

# common.base_screen 的安全区画布（同 CameraRevolution Paths.SAFE_CONTENT）
SAFE_CONTENT = ('/variables_button_mappings_and_controls/safezone_screen_matrix/inner_matrix'
                '/safezone_screen_panel/root_screen_panel')
ROOT = SAFE_CONTENT + '/window'
ROOTS = (ROOT, '/window')
# JSON 里按钮的位置（相对 window），扫描不到 cmd_ 标记时也能按路径直接绑定
KNOWN_BUTTONS = {'header/cmd_close': 'close'}
for _key in PAGE_KEYS:
    KNOWN_BUTTONS['tabs/cmd_tab_' + _key] = 'tab_' + _key
for _name, _action in ACTIONS:
    KNOWN_BUTTONS['content/overview/actions/cmd_' + _name] = _name
for _name, _action in BAG_BUTTONS:
    KNOWN_BUTTONS['content/bag/layout/side/cmd_' + _name] = _name
SUPPLY_ROWS = {'supply_off': 'r_mode', 'supply_auto': 'r_mode', 'supply_drop': 'r_mode', 'supply_hand': 'r_mode',
               'supply_food': 'r_kind', 'supply_tool': 'r_kind', 'supply_block': 'r_kind',
               'supply_choice_prev': 'r_choice', 'supply_choice_next': 'r_choice',
               'supply_hunger_down': 'r_hunger', 'supply_hunger_up': 'r_hunger',
               'supply_interval_down': 'r_interval', 'supply_interval_up': 'r_interval'}
for _name in SUPPLY_BUTTONS:
    KNOWN_BUTTONS['content/supply/layout/left/%s/cmd_%s' % (SUPPLY_ROWS[_name], _name)] = _name
for _name in SETTINGS_BUTTONS:
    _row = 'actions' if _name.startswith('settings_') else 'r_' + _name[len('num_'):].rsplit('_', 1)[0]
    KNOWN_BUTTONS['content/settings/layout/right/%s/cmd_%s' % (_row, _name)] = _name


class MainPanel(Screen):
    def __init__(self, namespace, name, param):
        Screen.__init__(self, namespace, name, param)
        self.params = dict(param or {})
        self.system = api.GetSystem(config.NAMESPACE, config.CLIENT)
        self.page = PAGE_KEYS[0]
        self.message = u''
        self.message_ok = True
        self._ready = False
        self._active = True
        self._closing = False
        self._dirty = True
        commands = {'close': lambda screen: screen.close()}
        for key in PAGE_KEYS:
            commands['tab_' + key] = self._tab_command(key)
        for name, _action in ACTIONS:
            commands[name] = self._action_command(name)
        self.bag = BagPage(self)
        for name, _action in BAG_BUTTONS:
            commands[name] = self._bag_command(name)
        self.overview = OverviewPage(self)
        self.work = WorkPage(self)
        self.supply = SupplyPage(self)
        self.appearance = AppearancePage(self)
        self.settings = SettingsPage(self)
        for name in SETTINGS_BUTTONS:
            commands[name] = self._settings_command(name)
        for name in APPEARANCE_BUTTONS:
            commands[name] = self._appearance_command(name)
        for name in SUPPLY_BUTTONS:
            commands[name] = self._supply_command(name)
        self.buttons = TouchButtons(self, commands, ROOTS, self.can_run, KNOWN_BUTTONS)
        self._frames = 0

    @staticmethod
    def _tab_command(key):
        return lambda screen: screen.show_page(key)

    @staticmethod
    def _action_command(name):
        return lambda screen: screen.run_action(name)

    @staticmethod
    def _settings_command(name):
        return lambda screen: screen.settings.press(name)

    @staticmethod
    def _appearance_command(name):
        return lambda screen: screen.appearance.press(name)

    @staticmethod
    def _supply_command(name):
        return lambda screen: screen.supply.press(name)

    @staticmethod
    def _bag_command(name):
        return lambda screen: screen.bag.press(name)

    # ---- 生命周期 ----
    def Create(self):
        self._ready = True
        self.system.screens.attached(self)
        self.refresh()
        self.buttons.scan(force=True)

    def OnDeactive(self):
        log('OnDeactive')
        self._active = False
        self.buttons.release()

    def OnActive(self):
        self._active = True
        self.refresh()

    def Update(self):
        if self._frames < 1:
            log('first Update ready=%s active=%s' % (self._ready, self._active))
        self._frames += 1
        if not self._ready or not self._active:
            return
        if self._closing:
            self._pop_now()
            return
        self.buttons.flush()
        if not self._ready or not self._active:
            return  # 这一帧的命令把界面关了或盖住了
        if self._closing:
            self._pop_now()
            return
        self.buttons.scan()
        if self._dirty:
            self._dirty = False
            self.bag.validate()
            self.bag.stale = True
            self.overview.stale = True
            self.UpdateScreen(True)
        self.bag.draw(self.buttons.root)
        self.overview.draw(self.buttons.root)

    def Destroy(self):
        self._ready = self._active = False
        self.buttons.close()
        callback = self.params.pop('closed', None)
        if callback is not None:
            callback(self)

    def interactive(self):
        return self._ready and self._active and not self._closing

    # ---- 关闭 ----
    def close(self):
        """关闭按钮、Esc、返回键、服务端超时都走这里；下一帧出栈。
        被别的界面盖住时先记下，回到栈顶后的第一帧再出栈。"""
        if self._ready and not self._closing:
            self._closing = True
            self.buttons.release()

    def _pop_now(self):
        self._ready = False
        if api.PopScreen() is False:
            # 引擎拒绝：保持可用，别卡死
            self._ready = True
            self._closing = False
            self.show_message(u'返回游戏失败，请再点一次关闭。', False)
            print('[xiuqi] panel PopScreen refused')

    # ---- 命令 ----
    def can_run(self, event):
        if event in ACTION_REQUESTS:
            return self.action_enabled(event)
        if event in self.bag_buttons:
            return self.bag.can(event)
        if event in SUPPLY_BUTTONS:
            return self.supply.can(event)
        if event in APPEARANCE_BUTTONS:
            return self.appearance.can(event)
        if event in SETTINGS_BUTTONS:
            return self.settings.can(event)
        return True

    bag_buttons = frozenset(name for name, _action in BAG_BUTTONS)

    def show_page(self, key):
        if key in PAGE_KEYS and key != self.page:
            self.page = key
            self.bag.clear()
            self.work.clear()
            self._dirty = True

    def run_action(self, name):
        self.system.request(ACTION_REQUESTS[name])

    # ---- 数据 ----
    @property
    def view(self):
        return self.system.view or {}

    def refresh(self):
        """服务端视图或请求状态变了：下一帧重新读取所有绑定。"""
        self._dirty = True

    def show_message(self, text, ok=True):
        self.message = text or u''
        self.message_ok = ok
        self._dirty = True

    def action_enabled(self, name):
        return action_allowed(self.view, name) and not self.system.net.busy(ACTION_REQUESTS[name])

    # ---- 原生绑定 ----
    @Binder.binding(Binder.BF_ButtonClickUp, '%xq_close')
    def bindClose(self, _args):
        # button.menu_cancel（Esc / 安卓返回键）映射到这里
        self.close()
        return Request.Nothing

    @Binder.binding(Binder.BF_BindString, '#xq_title')
    def bindTitle(self):
        return native(self.view.get('name') or config.DEFAULT_NAME)

    @Binder.binding(Binder.BF_BindString, '#xq_status')
    def bindStatus(self):
        return native(self.view.get('status') or u'')

    @Binder.binding(Binder.BF_BindString, '#xq_message')
    def bindMessage(self):
        return native(self.message if self.message_ok else u'§c' + self.message)

    # 页面显隐（同一个绑定也控制页签的选中底）
    @Binder.binding(Binder.BF_BindBool, '#xq_page_overview')
    def bindPageOverview(self):
        return self.page == 'overview'

    @Binder.binding(Binder.BF_BindBool, '#xq_page_bag')
    def bindPageBag(self):
        return self.page == 'bag'

    @Binder.binding(Binder.BF_BindBool, '#xq_page_work')
    def bindPageWork(self):
        return self.page == 'work'

    @Binder.binding(Binder.BF_BindBool, '#xq_page_supply')
    def bindPageSupply(self):
        return self.page == 'supply'

    @Binder.binding(Binder.BF_BindBool, '#xq_page_appearance')
    def bindPageAppearance(self):
        return self.page == 'appearance'

    @Binder.binding(Binder.BF_BindBool, '#xq_page_settings')
    def bindPageSettings(self):
        return self.page == 'settings'

    # 概览页按钮可用状态（JSON 里覆盖为 #enabled）
    @Binder.binding(Binder.BF_BindBool, '#xq_can_deploy')
    def bindCanDeploy(self):
        return self.action_enabled('deploy')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_recall')
    def bindCanRecall(self):
        return self.action_enabled('recall')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_follow')
    def bindCanFollow(self):
        return self.action_enabled('follow')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_wait')
    def bindCanWait(self):
        return self.action_enabled('wait')

    # ---- 概览页 ----
    @Binder.binding(Binder.BF_BindString, '#xq_ov_health')
    def bindOvHealth(self):
        return native(self.overview.health())

    @Binder.binding(Binder.BF_BindString, '#xq_ov_work')
    def bindOvWork(self):
        return native(self.overview.work())

    @Binder.binding(Binder.BF_BindString, '#xq_ov_bag')
    def bindOvBag(self):
        return native(self.overview.bag())

    @Binder.binding(Binder.BF_BindString, '#xq_ov_supply')
    def bindOvSupply(self):
        return native(self.overview.supply())

    @Binder.binding(Binder.BF_BindBool, '#xq_ov_equip_0')
    def bindOvEquip0(self):
        return self.overview.has(0)

    @Binder.binding(Binder.BF_BindBool, '#xq_ov_equip_1')
    def bindOvEquip1(self):
        return self.overview.has(1)

    @Binder.binding(Binder.BF_BindBool, '#xq_ov_equip_2')
    def bindOvEquip2(self):
        return self.overview.has(2)

    @Binder.binding(Binder.BF_BindBool, '#xq_ov_equip_3')
    def bindOvEquip3(self):
        return self.overview.has(3)

    @Binder.binding(Binder.BF_BindBool, '#xq_ov_equip_4')
    def bindOvEquip4(self):
        return self.overview.has(4)

    @Binder.binding(Binder.BF_BindBool, '#xq_ov_equip_5')
    def bindOvEquip5(self):
        return self.overview.has(5)

    # ---- 工作页 ----
    @Binder.binding(Binder.BF_ButtonClickUp, '%xq_mode')
    def bindModeTap(self, args):
        if self.interactive():
            self.work.tap(collection_index(args))
            self._dirty = True
        return Request.Nothing

    @Binder.binding_collection(Binder.BF_BindString, 'xq_modes', '#xq_mode_label')
    def bindModeLabel(self, index):
        return native(self.work.label(index))

    @Binder.binding_collection(Binder.BF_BindBool, 'xq_modes', '#xq_mode_current')
    def bindModeCurrent(self, index):
        return self.work.is_current(index)

    @Binder.binding_collection(Binder.BF_BindBool, 'xq_modes', '#xq_mode_focus')
    def bindModeFocus(self, index):
        return self.work.is_focused(index)

    @Binder.binding_collection(Binder.BF_BindBool, 'xq_modes', '#xq_mode_blocked')
    def bindModeBlocked(self, index):
        return self.work.is_blocked(index)

    @Binder.binding(Binder.BF_BindString, '#xq_work_title')
    def bindWorkTitle(self):
        return native(self.work.title())

    @Binder.binding(Binder.BF_BindString, '#xq_work_hint')
    def bindWorkHint(self):
        return native(self.work.hint())

    @Binder.binding(Binder.BF_BindString, '#xq_work_problem')
    def bindWorkProblem(self):
        return native(self.work.problem())

    # ---- 补给页 ----
    @Binder.binding(Binder.BF_ButtonClickUp, '%xq_backup')
    def bindBackupTap(self, args):
        if self.interactive():
            self.supply.tap_backup(collection_index(args))
            self._dirty = True
        return Request.Nothing

    @Binder.binding(Binder.BF_BindBool, '#xq_supply_mode_off')
    def bindSupplyModeOff(self):
        return self.supply.mode_is('off')

    @Binder.binding(Binder.BF_BindBool, '#xq_supply_mode_auto')
    def bindSupplyModeAuto(self):
        return self.supply.mode_is('auto')

    @Binder.binding(Binder.BF_BindBool, '#xq_supply_mode_drop')
    def bindSupplyModeDrop(self):
        return self.supply.mode_is('drop')

    @Binder.binding(Binder.BF_BindBool, '#xq_supply_mode_hand')
    def bindSupplyModeHand(self):
        return self.supply.mode_is('hand')

    @Binder.binding(Binder.BF_BindBool, '#xq_supply_food')
    def bindSupplyFood(self):
        return self.supply.flag('food')

    @Binder.binding(Binder.BF_BindBool, '#xq_supply_tool')
    def bindSupplyTool(self):
        return self.supply.flag('tool')

    @Binder.binding(Binder.BF_BindBool, '#xq_supply_block')
    def bindSupplyBlock(self):
        return self.supply.flag('block')

    @Binder.binding(Binder.BF_BindString, '#xq_supply_choice')
    def bindSupplyChoice(self):
        return native(self.supply.choice_text())

    @Binder.binding(Binder.BF_BindString, '#xq_supply_hunger')
    def bindSupplyHunger(self):
        return native(self.supply.hunger_text())

    @Binder.binding(Binder.BF_BindString, '#xq_supply_interval')
    def bindSupplyInterval(self):
        return native(self.supply.interval_text())

    @Binder.binding(Binder.BF_BindString, '#xq_supply_status')
    def bindSupplyStatus(self):
        return native(self.supply.status())

    @Binder.binding(Binder.BF_BindString, '#xq_supply_backup_text')
    def bindSupplyBackupText(self):
        return native(self.supply.backup_text())

    @Binder.binding(Binder.BF_BindBool, '#xq_can_supply_hunger_down')
    def bindCanHungerDown(self):
        return self.supply.can('supply_hunger_down')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_supply_hunger_up')
    def bindCanHungerUp(self):
        return self.supply.can('supply_hunger_up')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_supply_interval_down')
    def bindCanIntervalDown(self):
        return self.supply.can('supply_interval_down')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_supply_interval_up')
    def bindCanIntervalUp(self):
        return self.supply.can('supply_interval_up')

    @Binder.binding_collection(Binder.BF_BindString, 'xq_backup', '#xq_backup_label')
    def bindBackupLabel(self, index):
        return native(self.supply.candidate_label(index))

    @Binder.binding_collection(Binder.BF_BindBool, 'xq_backup', '#xq_backup_on')
    def bindBackupOn(self, index):
        return self.supply.candidate_on(index)

    @Binder.binding_collection(Binder.BF_BindBool, 'xq_backup', '#xq_backup_has')
    def bindBackupHas(self, index):
        return self.supply.candidate_has(index)

    # ---- 外观页 ----
    def open_rename(self):
        """在 Update 里由按钮命令调用：PushScreen 改名二级界面，确认后发请求。"""
        self.buttons.release()
        params = {'name': self.view.get('name') or config.DEFAULT_NAME, 'confirm': self._rename}
        if api.PushScreen(config.UI_NAMESPACE, config.UI_RENAME_KEY, params) is None:
            self.show_message(u'改名界面没能打开，请重试。', False)

    def _rename(self, name):
        self.system.request('appearance.rename', name=native(name))

    @Binder.binding(Binder.BF_ButtonClickUp, '%xq_acc')
    def bindAccTap(self, args):
        if self.interactive():
            self.appearance.tap(collection_index(args))
            self._dirty = True
        return Request.Nothing

    @Binder.binding(Binder.BF_BindBool, '#xq_skin_0')
    def bindSkin0(self):
        return self.appearance.skin_is(0)

    @Binder.binding(Binder.BF_BindBool, '#xq_skin_1')
    def bindSkin1(self):
        return self.appearance.skin_is(1)

    @Binder.binding(Binder.BF_BindBool, '#xq_cat_hat')
    def bindCatHat(self):
        return self.appearance.category_is('hat')

    @Binder.binding(Binder.BF_BindBool, '#xq_cat_glasses')
    def bindCatGlasses(self):
        return self.appearance.category_is('glasses')

    @Binder.binding(Binder.BF_BindBool, '#xq_cat_backpack')
    def bindCatBackpack(self):
        return self.appearance.category_is('backpack')

    @Binder.binding(Binder.BF_BindBool, '#xq_cat_waist')
    def bindCatWaist(self):
        return self.appearance.category_is('waist')

    @Binder.binding(Binder.BF_BindBool, '#xq_cat_charm')
    def bindCatCharm(self):
        return self.appearance.category_is('charm')

    @Binder.binding(Binder.BF_BindString, '#xq_appearance_name')
    def bindAppearanceName(self):
        return native(self.appearance.name_text())

    @Binder.binding(Binder.BF_BindString, '#xq_acc_page')
    def bindAccPage(self):
        return native(self.appearance.page_text())

    @Binder.binding(Binder.BF_BindBool, '#xq_can_acc_prev')
    def bindCanAccPrev(self):
        return self.appearance.can('acc_prev')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_acc_next')
    def bindCanAccNext(self):
        return self.appearance.can('acc_next')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_acc_off')
    def bindCanAccOff(self):
        return self.appearance.can('acc_off')

    @Binder.binding_collection(Binder.BF_BindString, 'xq_acc', '#xq_acc_label')
    def bindAccLabel(self, index):
        return native(self.appearance.label(index))

    @Binder.binding_collection(Binder.BF_BindBool, 'xq_acc', '#xq_acc_on')
    def bindAccOn(self, index):
        return self.appearance.is_worn(index)

    @Binder.binding_collection(Binder.BF_BindBool, 'xq_acc', '#xq_acc_has')
    def bindAccHas(self, index):
        return self.appearance.has(index)

    # ---- 设置页 ----
    @Binder.binding(Binder.BF_ButtonClickUp, '%xq_toggle')
    def bindToggleTap(self, args):
        if self.interactive():
            self.settings.tap_toggle(collection_index(args))
            self._dirty = True
        return Request.Nothing

    @Binder.binding_collection(Binder.BF_BindString, 'xq_toggles', '#xq_toggle_label')
    def bindToggleLabel(self, index):
        return native(self.settings.toggle_label(index))

    @Binder.binding_collection(Binder.BF_BindBool, 'xq_toggles', '#xq_toggle_on')
    def bindToggleOn(self, index):
        return self.settings.toggle_on(index)

    @Binder.binding_collection(Binder.BF_BindBool, 'xq_toggles', '#xq_toggle_has')
    def bindToggleHas(self, index):
        return self.settings.toggle_has(index)

    @Binder.binding(Binder.BF_BindString, '#xq_num_carry_scale')
    def bindNumCarryScale(self):
        return native(self.settings.number_text('carry_scale'))

    @Binder.binding(Binder.BF_BindString, '#xq_num_speech_offset_x')
    def bindNumSpeechX(self):
        return native(self.settings.number_text('speech_offset_x'))

    @Binder.binding(Binder.BF_BindString, '#xq_num_speech_offset_y')
    def bindNumSpeechY(self):
        return native(self.settings.number_text('speech_offset_y'))

    @Binder.binding(Binder.BF_BindBool, '#xq_can_num_carry_scale_down')
    def bindCanCarryDown(self):
        return self.settings.can('num_carry_scale_down')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_num_carry_scale_up')
    def bindCanCarryUp(self):
        return self.settings.can('num_carry_scale_up')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_num_speech_offset_x_down')
    def bindCanSpeechXDown(self):
        return self.settings.can('num_speech_offset_x_down')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_num_speech_offset_x_up')
    def bindCanSpeechXUp(self):
        return self.settings.can('num_speech_offset_x_up')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_num_speech_offset_y_down')
    def bindCanSpeechYDown(self):
        return self.settings.can('num_speech_offset_y_down')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_num_speech_offset_y_up')
    def bindCanSpeechYUp(self):
        return self.settings.can('num_speech_offset_y_up')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_settings_rescue')
    def bindCanRescue(self):
        return self.settings.can('settings_rescue')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_settings_reset')
    def bindCanReset(self):
        return self.settings.can('settings_reset')

    # ---- 背包页 ----
    def tap_slot(self, collection, args):
        if self.interactive():
            self.bag.tap(collection, collection_index(args))
            self._dirty = True
        return Request.Nothing

    # 格子按钮：原生 collection_details 映射，引擎给出 #collection_index
    @Binder.binding(Binder.BF_ButtonClickUp, '%xq_slot_bag')
    def bindSlotBag(self, args):
        return self.tap_slot('bag', args)

    @Binder.binding(Binder.BF_ButtonClickUp, '%xq_slot_inv')
    def bindSlotInv(self, args):
        return self.tap_slot('inv', args)

    @Binder.binding(Binder.BF_ButtonClickUp, '%xq_slot_hot')
    def bindSlotHot(self, args):
        return self.tap_slot('hot', args)

    @Binder.binding(Binder.BF_ButtonClickUp, '%xq_slot_equip')
    def bindSlotEquip(self, args):
        return self.tap_slot('equip', args)

    @Binder.binding(Binder.BF_BindString, '#xq_bag_pick')
    def bindBagPick(self):
        return native(self.bag.pick_text())

    @Binder.binding(Binder.BF_BindBool, '#xq_can_deposit')
    def bindCanDeposit(self):
        return self.bag.can('deposit')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_withdraw')
    def bindCanWithdraw(self):
        return self.bag.can('withdraw')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_equip')
    def bindCanEquip(self):
        return self.bag.can('equip')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_unequip')
    def bindCanUnequip(self):
        return self.bag.can('unequip')

    @Binder.binding(Binder.BF_BindBool, '#xq_can_sort')
    def bindCanSort(self):
        return self.bag.can('sort')

    # 集合绑定：每个网格三项（数量、有物品 -> 图标显隐、选中框）
    @Binder.binding_collection(Binder.BF_BindString, 'xq_bag', '#xq_bag_count')
    def bindBagCount(self, index):
        return self.bag.count_text('bag', index)

    @Binder.binding_collection(Binder.BF_BindBool, 'xq_bag', '#xq_bag_has')
    def bindBagHas(self, index):
        return self.bag.has('bag', index)

    @Binder.binding_collection(Binder.BF_BindBool, 'xq_bag', '#xq_bag_selected')
    def bindBagSelected(self, index):
        return self.bag.is_selected('bag', index)

    @Binder.binding_collection(Binder.BF_BindString, 'xq_inv', '#xq_inv_count')
    def bindInvCount(self, index):
        return self.bag.count_text('inv', index)

    @Binder.binding_collection(Binder.BF_BindBool, 'xq_inv', '#xq_inv_has')
    def bindInvHas(self, index):
        return self.bag.has('inv', index)

    @Binder.binding_collection(Binder.BF_BindBool, 'xq_inv', '#xq_inv_selected')
    def bindInvSelected(self, index):
        return self.bag.is_selected('inv', index)

    @Binder.binding_collection(Binder.BF_BindString, 'xq_hot', '#xq_hot_count')
    def bindHotCount(self, index):
        return self.bag.count_text('hot', index)

    @Binder.binding_collection(Binder.BF_BindBool, 'xq_hot', '#xq_hot_has')
    def bindHotHas(self, index):
        return self.bag.has('hot', index)

    @Binder.binding_collection(Binder.BF_BindBool, 'xq_hot', '#xq_hot_selected')
    def bindHotSelected(self, index):
        return self.bag.is_selected('hot', index)

    @Binder.binding_collection(Binder.BF_BindString, 'xq_equip', '#xq_equip_count')
    def bindEquipCount(self, index):
        return self.bag.count_text('equip', index)

    @Binder.binding_collection(Binder.BF_BindBool, 'xq_equip', '#xq_equip_has')
    def bindEquipHas(self, index):
        return self.bag.has('equip', index)

    @Binder.binding_collection(Binder.BF_BindBool, 'xq_equip', '#xq_equip_selected')
    def bindEquipSelected(self, index):
        return self.bag.is_selected('equip', index)

    @Binder.binding_collection(Binder.BF_BindString, 'xq_equip', '#xq_equip_hint')
    def bindEquipHint(self, index):
        return native(self.bag.equip_hint(index))
