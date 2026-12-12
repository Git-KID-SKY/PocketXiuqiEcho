# -*- coding: utf-8 -*-
"""补给页：发放方式、三种补给开关、食物偏好 / 饥饿阈值 / 补给间隔，以及备用装备。

所有设置都是 supply.set {key, value}；页面只读 view['sections']['supply']。
备用装备候选是网格 + 集合绑定 xq_backup，点击走原生 %xq_backup（collection_details）。
"""
SET = 'supply.set'

# 按钮命令 -> (设置键, 取值方式)
BUTTONS = (
    'supply_off', 'supply_auto', 'supply_drop', 'supply_hand',
    'supply_food', 'supply_tool', 'supply_block',
    'supply_choice_prev', 'supply_choice_next',
    'supply_hunger_down', 'supply_hunger_up',
    'supply_interval_down', 'supply_interval_up',
)
STEPPERS = {
    'supply_hunger_down': ('hunger', -1), 'supply_hunger_up': ('hunger', 1),
    'supply_interval_down': ('interval', -1), 'supply_interval_up': ('interval', 1),
}


class SupplyPage(object):
    def __init__(self, screen):
        self.screen = screen

    @property
    def section(self):
        return (self.screen.view.get('sections') or {}).get('supply') or {}

    def busy(self):
        return self.screen.system.net.busy(SET)

    # ---- 显示 ----
    def mode_is(self, mode):
        return self.section.get('mode') == mode

    def flag(self, key):
        return bool(self.section.get(key))

    def choice_text(self):
        return u'食物：' + (self.section.get('food_choice_label') or u'')

    def hunger_text(self):
        return u'饱食度低于 %s 时给' % self.section.get('hunger', u'')

    def interval_text(self):
        return u'至少隔 %s 秒' % self.section.get('interval', u'')

    def status(self):
        return self.section.get('status') or u''

    def backup_text(self):
        return self.section.get('backup_text') or u''

    def candidate(self, index):
        items = self.section.get('candidates') or []
        return items[index] if 0 <= index < len(items) else None

    def candidate_label(self, index):
        entry = self.candidate(index)
        return entry.get('label') if entry else u''

    def candidate_on(self, index):
        entry = self.candidate(index)
        return bool(entry and entry.get('backup'))

    def candidate_has(self, index):
        return self.candidate(index) is not None

    # ---- 操作 ----
    def _next_value(self, name):
        """按钮要发的 (键, 值)；按了不会有变化返回 None。"""
        section = self.section
        if not section:
            return None
        if name in ('supply_off', 'supply_auto', 'supply_drop', 'supply_hand'):
            mode = name.split('_', 1)[1]
            return None if section.get('mode') == mode else ('mode', mode)
        if name in ('supply_food', 'supply_tool', 'supply_block'):
            key = name.split('_', 1)[1]
            return key, not bool(section.get(key))
        if name in ('supply_choice_prev', 'supply_choice_next'):
            choices = section.get('food_choices') or []
            if not choices:
                return None
            current = section.get('food_choice')
            index = choices.index(current) if current in choices else 0
            delta = 1 if name.endswith('next') else -1
            return 'food_choice', choices[(index + delta) % len(choices)]
        if name in STEPPERS:
            key, direction = STEPPERS[name]
            low, high, step = section.get(key + '_range') or (0, 0, 1)
            value = section.get(key, low) + direction * step
            return None if value < low or value > high else (key, value)
        return None

    def can(self, name):
        return not self.busy() and self._next_value(name) is not None

    def press(self, name):
        change = self._next_value(name)
        if change is not None and not self.busy():
            self.screen.system.request(SET, key=change[0], value=change[1])

    def tap_backup(self, index):
        entry = self.candidate(index)
        if entry is None or self.busy():
            return
        self.screen.system.request(SET, key='backup', value=None if entry.get('backup') else entry.get('slot'))
