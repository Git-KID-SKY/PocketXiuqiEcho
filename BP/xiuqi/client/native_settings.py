# -*- coding: utf-8 -*-
"""网易原生“模组设置”菜单（RegisterSettingInst）。和面板设置页是同一份数据：

* 控件照 common/options.py 生成；改动发 settings.set（和面板一样走服务端事务）。
* 收到 Snapshot 时把服务端的值写回控件（SetToggleValue / SetSliderValue / SetText）。
* 滑动条拖动会连续回调：只记最新值，每隔 SEND_EVERY tick 且上一个请求回执后才发下一个。
* 写回控件时引擎也可能触发回调：值和服务端一致的回调直接忽略。
"""
import mod.client.extraClientApi as api
from ..common import config
from ..common.options import TOGGLES, NUMBERS, DEFAULTS
from ..common.util import native

Factory = api.GetEngineCompFactory()
SET = 'settings.set'
SEND_EVERY = 6
TITLE = u'小修齐'
ICON = 'textures/items/companion_doll'


def slider_of(key, value):
    for name, _label, low, _high, step, _fmt in NUMBERS:
        if name == key:
            return int(round(float(value - low) / step))
    return 0


def value_of(key, slider):
    for name, _label, low, high, step, _fmt in NUMBERS:
        if name == key:
            return max(low, min(high, low + int(slider) * step))
    return 0


class NativeSettings(object):
    def __init__(self, system):
        self.system = system
        self.inst = None
        self.values = dict(DEFAULTS)  # 服务端确认过的值
        self.queue = {}               # 玩家改了、还没发出去的值
        self._next_send = 0

    def register(self):
        """UiInitFinished 后调用；每个模组只能注册一个实例，重复注册返回同一个，所以先 Clear。"""
        comp = Factory.CreateNeteaseWindow(api.GetLevelId())
        inst = comp.RegisterSettingInst(config.NAMESPACE, native(TITLE), ICON)
        if not inst:
            return
        self.inst = inst
        clear = getattr(inst, 'Clear', None)
        if clear is not None:
            clear()
        inst.AddText('help', native(u'和面板“设置”页是同一份设置，改动会马上保存。'))
        for key, label in TOGGLES:
            inst.AddToggle(key, native(label), self.on_toggle, default=bool(self.values[key]))
        for key, label, low, high, step, _fmt in NUMBERS:
            inst.AddText(key + '_text', native(self.number_text(key)))
            inst.AddSlider(key, native(label), (high - low) // step, self.on_slider,
                           default=slider_of(key, self.values[key]))
        inst.AddButton('rescue', native(u'伙伴卡住或走丢了'), native(u'召回身边'), self.on_rescue)
        inst.AddButton('reset', native(u'全部设置'), native(u'恢复默认'), self.on_reset)

    @staticmethod
    def _fmt(key):
        for name, label, _low, _high, _step, fmt in NUMBERS:
            if name == key:
                return label, fmt
        return u'', u'%s'

    def number_text(self, key):
        label, fmt = self._fmt(key)
        return u'%s：%s' % (label, fmt % self.values.get(key, DEFAULTS[key]))

    # ---- 控件回调 ----
    def on_toggle(self, key, value):
        self._changed(key, bool(value))

    def on_slider(self, key, value):
        self._changed(key, value_of(key, value))
        if self.inst:
            label, fmt = self._fmt(key)
            self.inst.SetText(key + '_text', native(u'%s：%s' % (label, fmt % value_of(key, value))))

    def on_rescue(self, key, value):
        self.system.request('settings.rescue')

    def on_reset(self, key, value):
        self.queue.clear()
        self.system.request('settings.reset')

    def _changed(self, key, value):
        if key not in DEFAULTS:
            return
        if value == self.values.get(key) and key not in self.queue:
            return  # 写回控件触发的回调
        self.queue[key] = value

    # ---- 同步 ----
    def tick(self, ticks):
        if not self.queue or ticks < self._next_send or self.system.net.busy(SET):
            return
        key = sorted(self.queue)[0]
        value = self.queue.pop(key)
        self._next_send = ticks + SEND_EVERY
        if value != self.values.get(key):
            self.system.request(SET, key=key, value=value)

    def apply_snapshot(self, view):
        section = ((view or {}).get('sections') or {}).get('settings') or {}
        values = section.get('values')
        if not values:
            return
        self.values = dict(DEFAULTS)
        self.values.update(values)
        if not self.inst:
            return
        for key, _label in TOGGLES:
            if key not in self.queue:
                self.inst.SetToggleValue(key, bool(self.values[key]))
        for key, _label, _low, _high, _step, _fmt in NUMBERS:
            if key not in self.queue:
                self.inst.SetSliderValue(key, slider_of(key, self.values[key]))
                self.inst.SetText(key + '_text', native(self.number_text(key)))
