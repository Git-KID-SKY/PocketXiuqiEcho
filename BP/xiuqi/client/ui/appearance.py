# -*- coding: utf-8 -*-
"""外观页：皮肤（默认公仔 / 修齐）、名字（改名走二级界面 rename.py）、饰品搭配。

饰品按分类分页显示：网格 4×4 + 集合绑定 xq_acc，点击走原生 %xq_acc（collection_details）。
点一件戴上（同类替换），点正戴着的那件或“取下”就摘掉。饰品目录在 common/catalog.py。
"""
from ...common import catalog

PER_PAGE = 16
SKIN_BUTTONS = tuple('skin_%d' % index for index in range(len(catalog.SKINS)))
CATEGORY_BUTTONS = tuple('cat_' + key for key in catalog.CATEGORY_KEYS)
BUTTONS = SKIN_BUTTONS + CATEGORY_BUTTONS + ('acc_prev', 'acc_next', 'acc_off', 'rename')
REQUESTS = ('appearance.skin', 'appearance.outfit', 'appearance.rename')


class AppearancePage(object):
    def __init__(self, screen):
        self.screen = screen
        self.category = catalog.CATEGORY_KEYS[0]
        self.page = 0

    @property
    def section(self):
        return (self.screen.view.get('sections') or {}).get('appearance') or {}

    def busy(self):
        net = self.screen.system.net
        return any(net.busy(action) for action in REQUESTS)

    # ---- 数据 ----
    def skin(self):
        return self.section.get('skin', 0)

    def worn(self):
        return (self.section.get('outfit') or {}).get(self.category)

    def entries(self):
        return catalog.in_category(self.category)

    def pages(self):
        return max(1, (len(self.entries()) + PER_PAGE - 1) // PER_PAGE)

    def entry(self, index):
        entries = self.entries()
        position = self.page * PER_PAGE + index
        return entries[position] if 0 <= index < PER_PAGE and position < len(entries) else None

    # ---- 绑定 ----
    def skin_is(self, index):
        return self.skin() == index

    def category_is(self, key):
        return self.category == key

    def name_text(self):
        return u'名字：' + (self.screen.view.get('name') or u'')

    def page_text(self):
        worn = catalog.BY_ID.get(self.worn())
        text = u'%d/%d 页' % (self.page + 1, self.pages())
        return text + (u' · 戴着：' + worn[2] if worn else u' · 没戴')

    def label(self, index):
        entry = self.entry(index)
        return entry[2] if entry else u''

    def has(self, index):
        return self.entry(index) is not None

    def is_worn(self, index):
        entry = self.entry(index)
        return entry is not None and entry[0] == self.worn()

    # ---- 按钮 ----
    def can(self, name):
        if name in CATEGORY_BUTTONS or name == 'rename':
            return True
        if self.busy() or not self.section:
            return False
        if name in SKIN_BUTTONS:
            return self.skin() != SKIN_BUTTONS.index(name)
        if name == 'acc_prev':
            return self.page > 0
        if name == 'acc_next':
            return self.page + 1 < self.pages()
        if name == 'acc_off':
            return self.worn() is not None
        return False

    def press(self, name):
        if not self.can(name):
            return
        request = self.screen.system.request
        if name in SKIN_BUTTONS:
            request('appearance.skin', skin=SKIN_BUTTONS.index(name))
        elif name in CATEGORY_BUTTONS:
            key = name[len('cat_'):]
            if key != self.category:
                self.category = key
                self.page = self._page_of(self.worn())
        elif name == 'acc_prev':
            self.page -= 1
        elif name == 'acc_next':
            self.page += 1
        elif name == 'acc_off':
            request('appearance.outfit', category=self.category, accessory=None)
        elif name == 'rename':
            self.screen.open_rename()

    def _page_of(self, accessory):
        """切换分类时翻到戴着的那件所在的页。"""
        for position, entry in enumerate(self.entries()):
            if entry[0] == accessory:
                return position // PER_PAGE
        return 0

    def tap(self, index):
        entry = self.entry(index)
        if entry is None or self.busy():
            return
        accessory = None if entry[0] == self.worn() else entry[0]
        self.screen.system.request('appearance.outfit', category=self.category, accessory=accessory)
