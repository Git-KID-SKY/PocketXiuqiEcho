# -*- coding: utf-8 -*-
"""工作页：左边 8 个模式（网格 + 集合绑定 xq_modes），右边是看中的模式的说明和“切换”按钮。

点模式格子只是“看”（%xq_mode，原生 collection_details）：右侧显示说明和不能用的原因；
点“切换到这个模式”（cmd_work_start）才发请求。当前模式高亮，不能用的模式盖一层灰。
"""
START = 'work.mode'


class WorkPage(object):
    def __init__(self, screen):
        self.screen = screen
        self.focus = None  # 看中的模式 key；None 表示看当前模式

    @property
    def section(self):
        return (self.screen.view.get('sections') or {}).get('work') or {}

    def modes(self):
        return self.section.get('modes') or []

    def current(self):
        return self.section.get('mode') or 'follow'

    def entry(self, index):
        modes = self.modes()
        return modes[index] if 0 <= index < len(modes) else {}

    def focused(self):
        key = self.focus or self.current()
        for entry in self.modes():
            if entry.get('key') == key:
                return entry
        return {}

    # ---- 集合绑定 ----
    def label(self, index):
        return self.entry(index).get('label') or u''

    def is_current(self, index):
        return self.entry(index).get('key') == self.current()

    def is_focused(self, index):
        key = self.entry(index).get('key')
        return key is not None and key == (self.focus or self.current())

    def is_blocked(self, index):
        return bool(self.entry(index).get('problem'))

    # ---- 右侧 ----
    def title(self):
        return self.focused().get('label') or u''

    def hint(self):
        return self.focused().get('hint') or u''

    def problem(self):
        entry = self.focused()
        if entry.get('key') == self.current():
            paused = self.section.get('paused')
            return (u'§e当前模式 · 暂停：' + paused) if paused else u'§a当前模式'
        return (u'§c' + entry['problem']) if entry.get('problem') else u''

    def can_start(self):
        entry = self.focused()
        return (bool(entry) and entry.get('key') != self.current() and not entry.get('problem')
                and not self.screen.system.net.busy(START))

    # ---- 操作 ----
    def tap(self, index):
        key = self.entry(index).get('key')
        if key is not None:
            self.focus = key

    def start(self):
        if self.can_start():
            self.screen.system.request(START, mode=self.focused()['key'])

    def clear(self):
        self.focus = None
