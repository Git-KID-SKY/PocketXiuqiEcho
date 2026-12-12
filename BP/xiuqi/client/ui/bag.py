# -*- coding: utf-8 -*-
"""背包页：伙伴背包 27 格、装备 6 格、玩家背包 27 格 + 快捷栏 9 格。

交互：点一个有物品的格子选中，再点另一个格子移动（空格移过去、同种叠上去、不同交换）；
再点一次同一格取消选中。选中后右侧按钮：存入、取出、装备、卸下；整理只管伙伴背包。

四个网格各是一个集合（collection），格子按钮用原生 collection_details 映射到
%xq_slot_<集合>，引擎在回调参数里给 #collection_index。
显示数据（数量、选中框、空槽提示、图标显隐）全部走集合绑定；
只有物品图标用 ItemRenderer.SetUiItem（JSON 绑定做不到自定义物品图标），且只在图标变化时设置。
"""
from ...common.util import native
from .touch import log

EQUIP_SLOTS = ('main', 'off', 'head', 'chest', 'legs', 'feet')

# 集合名 -> (服务端区域, 集合下标 -> 格子) ；集合名同时是 JSON 里的 collection_name 后缀
COLLECTIONS = {
    'bag': ('bag', lambda i: i),
    'inv': ('player', lambda i: 9 + i),    # 玩家背包 9-35
    'hot': ('player', lambda i: i),        # 快捷栏 0-8
    'equip': ('equip', lambda i: EQUIP_SLOTS[i] if 0 <= i < len(EQUIP_SLOTS) else None),
}
SIZES = {'bag': 27, 'inv': 27, 'hot': 9, 'equip': 6}
# 集合名 -> (网格相对 window 的路径, 列数, 格子里图标的相对路径)
GRIDS = {
    'bag': ('content/bag/layout/grids/xq_grid_bag', 9, '/icon'),
    'inv': ('content/bag/layout/grids/xq_grid_inv', 9, '/icon'),
    'hot': ('content/bag/layout/grids/xq_grid_hot', 9, '/icon'),
    'equip': ('content/bag/layout/equip_col/xq_grid_equip', 1, '/base/icon'),
}

# 右侧按钮 -> 服务端动作
BUTTONS = (
    ('deposit', 'inventory.deposit'),
    ('withdraw', 'inventory.withdraw'),
    ('equip', 'equipment.equip'),
    ('unequip', 'equipment.unequip'),
    ('sort', 'inventory.sort'),
)
BUTTON_REQUESTS = dict(BUTTONS)
MOVE = 'inventory.move'


def collection_index(args):
    value = (args or {}).get('#collection_index', -1)
    return value if isinstance(value, int) and not isinstance(value, bool) else -1


class BagPage(object):
    def __init__(self, screen):
        self.screen = screen
        self.selected = None      # (区域, 格子)
        self.icons = {}           # 集合名 -> {下标: ItemRenderer 控件}
        self.drawn = {}           # (集合名, 下标) -> 上次设置的物品键
        self._reported_fail = False
        self._next_lookup = 0
        self.stale = True         # 视图变了或找到了新格子：需要重画图标

    # ---- 数据 ----
    @property
    def view(self):
        return self.screen.view

    def section(self, name):
        return (self.view.get('sections') or {}).get(name) or {}

    def item(self, where):
        if where is None:
            return None
        area, slot = where
        if area == 'bag':
            items = self.section('inventory').get('bag') or []
            return items[slot] if 0 <= slot < len(items) else None
        if area == 'player':
            items = self.section('inventory').get('player') or []
            return items[slot] if 0 <= slot < len(items) else None
        for entry in self.section('equipment').get('slots') or []:
            if entry.get('key') == slot:
                return entry.get('item')
        return None

    def where(self, collection, index):
        area, to_slot = COLLECTIONS[collection]
        if not 0 <= index < SIZES[collection]:
            return None
        return area, to_slot(index)

    def cell(self, collection, index):
        return self.item(self.where(collection, index))

    def busy(self, action):
        return self.screen.system.net.busy(action)

    # ---- 绑定读取 ----
    def count_text(self, collection, index):
        item = self.cell(collection, index)
        count = (item or {}).get('count') or 0
        return str(count) if count > 1 else ''

    def has(self, collection, index):
        return self.cell(collection, index) is not None

    def is_selected(self, collection, index):
        return self.selected is not None and self.selected == self.where(collection, index)

    def equip_hint(self, index):
        slots = self.section('equipment').get('slots') or []
        if 0 <= index < len(slots) and not slots[index].get('item'):
            return slots[index].get('label') or u''
        return u''

    def pick_text(self):
        item = self.item(self.selected)
        if item is None:
            return u'点格子选中物品，再点另一格移动'
        text = item.get('label') or item.get('id') or u''
        if item.get('count', 1) > 1:
            text += u' ×%d' % item['count']
        return text

    def can(self, name):
        if self.busy(BUTTON_REQUESTS[name]):
            return False
        if name == 'sort':
            return any(self.section('inventory').get('bag') or [])
        item = self.item(self.selected)
        if item is None:
            return False
        area = self.selected[0]
        if name == 'deposit':
            return area == 'player' and not item.get('doll')
        if name == 'withdraw':
            return area in ('bag', 'equip')
        if name == 'equip':
            return area in ('bag', 'player') and bool(item.get('equip'))
        if name == 'unequip':
            return area == 'equip'
        return False

    # ---- 操作 ----
    @staticmethod
    def expect(item):
        return {'name': item.get('id'), 'count': item.get('count')}

    def tap(self, collection, index):
        where = self.where(collection, index)
        if where is None:
            return
        if self.selected is None or self.item(self.selected) is None:
            self.selected = where if self.item(where) is not None else None
            return
        if where == self.selected:
            self.selected = None
            return
        source, item = self.selected, self.item(self.selected)
        self.selected = None
        self.screen.system.request(MOVE, source={'area': source[0], 'slot': source[1]},
                                   destination={'area': where[0], 'slot': where[1]},
                                   expect=self.expect(item))

    def press(self, name):
        """右侧按钮。"""
        if not self.can(name):
            return
        action = BUTTON_REQUESTS[name]
        if name == 'sort':
            self.selected = None
            self.screen.system.request(action)
            return
        area, slot = self.selected
        item = self.item(self.selected)
        self.selected = None
        if name == 'deposit':
            self.screen.system.request(action, slot=slot, expect=self.expect(item))
        elif name == 'unequip':
            self.screen.system.request(action, slot=slot, expect=self.expect(item))
        else:
            self.screen.system.request(action, area=area, slot=slot, expect=self.expect(item))

    def clear(self):
        self.selected = None

    def validate(self):
        """视图更新后：选中的格子空了就取消选中。"""
        if self.selected is not None and self.item(self.selected) is None:
            self.selected = None

    # ---- 物品图标（唯一直接操作控件的地方） ----
    def draw(self, root):
        if root is None:
            return
        self._lookup(root)
        if not self.stale:
            return
        self.stale = False
        ok = failed = 0
        for collection, renderers in self.icons.items():
            for index, renderer in renderers.items():
                item = self.cell(collection, index)
                if item is None:
                    continue  # 空格由 #xq_<集合>_has 绑定隐藏图标
                key = (item.get('id'), item.get('aux') or 0, bool(item.get('enchanted')))
                if self.drawn.get((collection, index)) == key:
                    continue
                if renderer.SetUiItem(native(key[0]), key[1], key[2]):
                    self.drawn[(collection, index)] = key
                    ok += 1
                else:
                    failed += 1
        if failed and not self._reported_fail:
            self._reported_fail = True
            print('[xiuqi] bag icons: SetUiItem ok=%d failed=%d' % (ok, failed))

    def _lookup(self, root):
        """按网格坐标取格子里的 icon（GridUIControl.GetGridItem）。
        网格在页面第一次显示后才生成格子：只在背包页显示时取，格子没生成全就隔几帧再取
        （对还没生成的格子调用 GetGridItem，引擎会刷 “cannot find position” 错误日志）。"""
        if all(len(self.icons.get(c) or {}) == SIZES[c] for c in SIZES):
            return
        if getattr(self.screen, 'page', 'bag') != 'bag':
            return
        self._next_lookup -= 1
        if self._next_lookup > 0:
            return
        self._next_lookup = 10
        for collection, (relative, columns, icon) in GRIDS.items():
            if len(self.icons.get(collection) or {}) == SIZES[collection]:
                continue
            path = root + '/' + relative
            if len(self.screen.GetChildrenName(path) or ()) < SIZES[collection]:
                continue  # 格子还没生成全
            base = self.screen.GetBaseUIControl(path)
            grid = base.asGrid() if base is not None else None
            if grid is None:
                continue
            found = {}
            for index in range(SIZES[collection]):
                cell = grid.GetGridItem(index % columns, index // columns)
                control = cell.GetChildByPath(icon) if cell is not None else None
                renderer = control.asItemRenderer() if control is not None else None
                if renderer is not None:
                    found[index] = renderer
            if len(found) != len(self.icons.get(collection) or {}):
                self.stale = True
                self.icons[collection] = found
                log('bag icons: %s %d/%d' % (collection, len(found), SIZES[collection]))
