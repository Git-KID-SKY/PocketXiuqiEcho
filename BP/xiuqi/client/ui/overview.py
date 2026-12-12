# -*- coding: utf-8 -*-
"""概览页：左边纸娃娃，右边状态、生命值、工作模式、背包、补给四行文字 + 6 个装备图标，
底下是放出/收回/跟随/等候。

文字和图标显隐全部走绑定（#xq_ov_*）；装备图标是 6 个固定位置的 ItemRenderer，
只在物品变化时 SetUiItem（和背包页一样，JSON 绑定做不到自定义物品图标）。
纸娃娃用 NeteasePaperDoll.RenderEntity：放出来时按实体 Id 渲染（外观、饰品和世界里一致），
收起时按 identifier 渲染默认样子；只在渲染对象变了时调用（每次调用都会重建原生渲染器）。
"""
from ...common import config
from ...common.util import native

EQUIP_SLOTS = ('main', 'off', 'head', 'chest', 'legs', 'feet')
# 装备图标相对 window 的路径
ICON_PATH = 'content/overview/info/equip/e%d/icon'
DOLL_PATH = 'content/overview/doll'
DOLL_SCALE = 1.4
DOLL_ROT_Y = 25.0


class OverviewPage(object):
    def __init__(self, screen):
        self.screen = screen
        self.renderers = {}  # 下标 -> ItemRenderer
        self.drawn = {}      # 下标 -> 上次设置的物品键
        self.stale = True
        self.doll = None
        self.doll_key = None

    def section(self, name):
        return (self.screen.view.get('sections') or {}).get(name) or {}

    # ---- 文字 ----
    def health(self):
        health = self.section('health')
        if not health.get('ready'):
            return u'生命：§7—'
        if health.get('fallen'):
            return u'生命：§c倒下了'
        return u'生命：%d / %d' % (health.get('health') or 0, health.get('max') or 0)

    def work(self):
        work = self.section('work')
        key = work.get('mode') or 'follow'
        label = key
        for entry in work.get('modes') or []:
            if entry.get('key') == key:
                label = entry.get('label') or key
                break
        paused = work.get('paused')
        return u'工作：%s%s' % (label, (u'  §e暂停：' + paused) if paused else u'')

    def bag(self):
        items = self.section('inventory').get('bag') or []
        used = sum(1 for item in items if item)
        return u'背包：%d / %d 格' % (used, len(items))

    def supply(self):
        supply = self.section('supply')
        label = supply.get('mode_label') or u''
        if supply.get('mode') == 'off':
            return u'补给：§7关闭'
        status = supply.get('status') or u''
        return u'补给：%s%s' % (label, (u'  §7' + status) if status else u'')

    # ---- 装备 ----
    def item(self, index):
        key = EQUIP_SLOTS[index]
        for entry in self.section('equipment').get('slots') or []:
            if entry.get('key') == key:
                return entry.get('item')
        return None

    def has(self, index):
        return self.item(index) is not None

    # ---- 纸娃娃 ----
    def doll_params(self):
        entity = self.section('companion').get('entity_id')
        if entity:
            return {'entity_id': native(entity), 'scale': DOLL_SCALE, 'render_depth': -40,
                    'init_rot_y': DOLL_ROT_Y, 'init_rot_x': 0}
        return {'entity_identifier': config.ENTITY, 'scale': DOLL_SCALE, 'render_depth': -40,
                'init_rot_y': DOLL_ROT_Y, 'init_rot_x': 0}

    def draw_doll(self, root):
        if self.doll is None:
            control = self.screen.GetBaseUIControl(root + '/' + DOLL_PATH)
            self.doll = control.asNeteasePaperDoll() if control is not None else None
            if self.doll is None:
                return
        params = self.doll_params()
        key = params.get('entity_id') or params['entity_identifier']
        if key != self.doll_key and self.doll.RenderEntity(params):
            self.doll_key = key

    def draw(self, root):
        """把装备图标和纸娃娃画上去；只在视图变了以后做。"""
        if root is None or not self.stale:
            return
        self.draw_doll(root)
        if len(self.renderers) < len(EQUIP_SLOTS):
            for index in range(len(EQUIP_SLOTS)):
                if index in self.renderers:
                    continue
                control = self.screen.GetBaseUIControl(root + '/' + ICON_PATH % index)
                renderer = control.asItemRenderer() if control is not None else None
                if renderer is not None:
                    self.renderers[index] = renderer
        self.stale = False
        for index, renderer in self.renderers.items():
            item = self.item(index)
            if item is None:
                continue  # 空槽由 #xq_ov_equip_<n> 绑定隐藏图标
            key = (item.get('id'), item.get('aux') or 0, bool(item.get('enchanted')))
            if self.drawn.get(index) == key:
                continue
            if renderer.SetUiItem(native(key[0]), key[1], key[2]):
                self.drawn[index] = key
