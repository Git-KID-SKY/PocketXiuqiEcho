# -*- coding: utf-8 -*-
"""设置页：左边开关列表（网格 + 集合绑定 xq_toggles，点击走原生 %xq_toggle），
右边三个数值（- 数值 +）和“召回身边”“恢复默认”。

设置项定义在 common/options.py；数据只读 view['sections']['settings']。
网易原生“模组设置”菜单在 client/native_settings.py，发的是同一个 settings.set。
"""
from ...common.options import NUMBERS

SET = 'settings.set'
NUMBER_BUTTONS = tuple('num_%s_%s' % (key, way) for key, _l, _a, _b, _c, _d in NUMBERS for way in ('down', 'up'))
BUTTONS = NUMBER_BUTTONS + ('settings_rescue', 'settings_reset')
REQUESTS = (SET, 'settings.reset', 'settings.rescue')


class SettingsPage(object):
    def __init__(self, screen):
        self.screen = screen

    @property
    def section(self):
        return (self.screen.view.get('sections') or {}).get('settings') or {}

    def busy(self):
        net = self.screen.system.net
        return any(net.busy(action) for action in REQUESTS)

    # ---- 开关列表 ----
    def toggle(self, index):
        toggles = self.section.get('toggles') or []
        return toggles[index] if 0 <= index < len(toggles) else None

    def toggle_label(self, index):
        entry = self.toggle(index)
        if entry is None:
            return u''
        return u'%s：%s' % (entry.get('label') or u'', u'开' if entry.get('on') else u'关')

    def toggle_on(self, index):
        entry = self.toggle(index)
        return bool(entry and entry.get('on'))

    def toggle_has(self, index):
        return self.toggle(index) is not None

    def tap_toggle(self, index):
        entry = self.toggle(index)
        if entry is not None and not self.busy():
            self.screen.system.request(SET, key=entry['key'], value=not entry.get('on'))

    # ---- 数值 ----
    def number(self, key):
        for entry in self.section.get('numbers') or []:
            if entry.get('key') == key:
                return entry
        return None

    def number_text(self, key):
        entry = self.number(key)
        return entry.get('text') if entry else u''

    def _next_number(self, name):
        key, way = name[len('num_'):].rsplit('_', 1)
        entry = self.number(key)
        if entry is None:
            return None
        value = entry['value'] + (entry['step'] if way == 'up' else -entry['step'])
        return None if value < entry['min'] or value > entry['max'] else (key, value)

    # ---- 按钮 ----
    def can(self, name):
        if self.busy() or not self.section:
            return False
        if name in NUMBER_BUTTONS:
            return self._next_number(name) is not None
        if name == 'settings_rescue':
            return bool(self.section.get('can_rescue'))
        if name == 'settings_reset':
            return not self.section.get('is_default')
        return False

    def press(self, name):
        if not self.can(name):
            return
        request = self.screen.system.request
        if name in NUMBER_BUTTONS:
            key, value = self._next_number(name)
            request(SET, key=key, value=value)
        elif name == 'settings_rescue':
            request('settings.rescue')
        elif name == 'settings_reset':
            request('settings.reset')

