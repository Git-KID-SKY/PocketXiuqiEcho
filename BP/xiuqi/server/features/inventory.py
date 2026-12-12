# -*- coding: utf-8 -*-
"""伙伴背包：27 格背包与玩家背包、装备槽之间移动物品，一键存入/取出，整理。

格子地址 {'area': 'bag'|'player'|'equip', 'slot': 下标或装备槽名}。
客户端提交时带上它看到的源物品（expect: {'name', 'count'}），
和服务端实际物品对不上就拒绝并重推一次视图，避免玩家背包在两次刷新之间变了还按旧数据移动。
"""
from ...common.errors import Refused
from ...common.util import item_name, string_types
from .. import items as I
from .base import Feature

EQUIP_SLOTS = ('main', 'off', 'head', 'chest', 'legs', 'feet')
EQUIP_LABELS = {'main': u'主手', 'off': u'副手', 'head': u'头盔', 'chest': u'胸甲', 'legs': u'护腿', 'feet': u'靴子'}


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


class Slots(object):
    """一次事务里的三个区域：伙伴背包、伙伴装备（都在 tx.record 里）、玩家背包（带撤销）。"""

    def __init__(self, tx):
        self.tx = tx
        self.record = tx.record
        self.player = I.PlayerInventory(tx)

    def address(self, value):
        if not isinstance(value, dict):
            raise Refused(u'请选择有效的物品格。')
        area, slot = value.get('area'), value.get('slot')
        if area == 'equip' and slot in EQUIP_SLOTS:
            return area, slot
        size = {'bag': len(self.record['inventory']), 'player': I.PLAYER_SLOTS}.get(area)
        if size and _is_int(slot) and 0 <= slot < size:
            return area, slot
        raise Refused(u'这个位置不能放物品。')

    def get(self, where):
        area, slot = where
        if area == 'player':
            return self.player.get(slot)
        if area == 'bag':
            return self.record['inventory'][slot]
        return self.record['equipment'].get(slot)

    def set(self, where, item):
        area, slot = where
        item = I.normalize(item)
        if area == 'player':
            self.player.set(slot, item)
        elif area == 'bag':
            self.record['inventory'][slot] = item
        else:
            self.record['equipment'][slot] = item

    def bag_slots(self):
        return [('bag', i) for i in range(len(self.record['inventory']))]

    def player_slots(self):
        return [('player', i) for i in range(I.PLAYER_SLOTS)]


class InventoryFeature(Feature):
    name = 'inventory'

    def __init__(self, system):
        Feature.__init__(self, system)
        self.info = I.ItemInfo(system.level)

    def register(self, router):
        router.register('inventory.move', self.move)
        router.register('inventory.deposit', self.deposit)
        router.register('inventory.withdraw', self.withdraw)
        router.register('inventory.sort', self.sort)

    # ---- 共用规则（装备模块也用） ----
    def check_source(self, tx, slots, where, expect):
        """源格必须有物品，并且和客户端看到的一致。"""
        item = slots.get(where)
        if I.empty(item):
            self.stale(tx)
            raise Refused(u'物品已经移走了，请重新选择。')
        if isinstance(expect, dict):
            name, count = expect.get('name'), expect.get('count')
            if (isinstance(name, string_types) and name != item_name(item)) or (_is_int(count) and count != item['count']):
                self.stale(tx)
                raise Refused(u'物品有变化，请重新选择。')
        return item

    def stale(self, tx):
        """拒绝不会推视图：先把当前（未改动的）记录推一次，让客户端看到最新物品。"""
        current = self.system.store.get(tx.record['id'])
        if current is not None:
            self.system.publish(current)

    def capacity(self, where, item):
        return 1 if where[0] == 'equip' else self.info.max_stack(item)

    def check_fits(self, where, item):
        """物品能不能放进这个格子（不看格子里现在有什么）。"""
        if where[0] != 'player' and I.is_doll(item):
            raise Refused(u'小修齐的公仔不能放进伙伴背包。')
        if where[0] == 'equip':
            target = self.info.slot_for(item)
            if target != where[1]:
                if target is None:
                    raise Refused(u'这件物品不能装备。')
                raise Refused(u'它该放在%s槽。' % EQUIP_LABELS[target])

    def stash(self, slots, targets, item):
        """把 item 尽量放进 targets：先叠到同种物品上，再放空格。返回放不下的数量。"""
        left = item['count']
        top = self.info.max_stack(item)
        for where in targets:
            current = slots.get(where)
            if left > 0 and I.same_kind(current, item) and current['count'] < top:
                amount = min(left, top - current['count'])
                slots.set(where, I.with_count(current, current['count'] + amount))
                left -= amount
        for where in targets:
            if left > 0 and I.empty(slots.get(where)):
                amount = min(left, top)
                slots.set(where, I.with_count(item, amount))
                left -= amount
        return left

    # ---- 操作 ----
    def move(self, tx, params):
        """点选两下：空格就移过去，同种就叠上去，不同就交换。"""
        slots = Slots(tx)
        source = slots.address(params.get('source'))
        destination = slots.address(params.get('destination'))
        if source == destination:
            raise Refused(u'物品还在原来的格子里。')
        first = self.check_source(tx, slots, source, params.get('expect'))
        second = slots.get(destination)
        self.check_fits(destination, first)
        room = self.capacity(destination, first)
        if I.empty(second) or I.same_kind(first, second):
            held = 0 if I.empty(second) else second['count']
            amount = min(first['count'], room - held)
            if amount <= 0:
                raise Refused(u'这个格子已经放满了。')
            slots.set(destination, I.with_count(first, held + amount))
            slots.set(source, I.with_count(first, first['count'] - amount))
            return
        # 交换：两边都要放得下对方
        self.check_fits(source, second)
        if first['count'] > room or second['count'] > self.capacity(source, second):
            raise Refused(u'装备槽一次只放一件，先把原来的卸下。')
        slots.set(source, second)
        slots.set(destination, first)

    def deposit(self, tx, params):
        """玩家背包的一格 -> 伙伴背包（先叠后放空格）。"""
        slots = Slots(tx)
        source = slots.address({'area': 'player', 'slot': params.get('slot')})
        item = self.check_source(tx, slots, source, params.get('expect'))
        self.check_fits(('bag', 0), item)
        left = self.stash(slots, slots.bag_slots(), item)
        if left == item['count']:
            raise Refused(u'伙伴背包满了。')
        slots.set(source, I.with_count(item, left))
        if left:
            tx.after(lambda: self.system.notify(tx.player, u'伙伴背包放不下了，剩下 %d 个留在原处。' % left))

    def withdraw(self, tx, params):
        """伙伴背包或装备的一格 -> 玩家背包（先叠后放空格）。"""
        slots = Slots(tx)
        source = slots.address({'area': params.get('area'), 'slot': params.get('slot')})
        if source[0] == 'player':
            raise Refused(u'这件物品已经在你的背包里了。')
        item = self.check_source(tx, slots, source, params.get('expect'))
        left = self.stash(slots, slots.player_slots(), item)
        if left == item['count']:
            raise Refused(u'你的背包满了。')
        slots.set(source, I.with_count(item, left))
        if left:
            tx.after(lambda: self.system.notify(tx.player, u'你的背包放不下了，剩下 %d 个留在伙伴那里。' % left))

    def sort(self, tx, params):
        """伙伴背包：同种合并，按物品 id 排序，空格放最后。"""
        record = tx.record
        stacks = []
        for item in record['inventory']:
            if I.empty(item):
                continue
            left = item['count']
            top = self.info.max_stack(item)
            for stack in stacks:
                if left > 0 and I.same_kind(stack, item) and stack['count'] < top:
                    amount = min(left, top - stack['count'])
                    stack['count'] += amount
                    left -= amount
            if left > 0:
                stacks.append(I.with_count(item, left))
        stacks.sort(key=lambda value: (item_name(value), I.aux(value), -value['count']))
        size = len(record['inventory'])
        record['inventory'] = stacks + [None] * (size - len(stacks))

    # ---- 视图 ----
    def slot_view(self, item):
        if I.empty(item):
            return None
        return {
            'id': item_name(item),
            'aux': I.aux(item),
            'count': item['count'],
            'enchanted': bool(item.get('enchantData') or item.get('modEnchantData')),
            'label': self.info.label(item),
            'equip': self.info.slot_for(item),
            'doll': I.is_doll(item),
        }

    def view(self, record):
        player = self.system.player_of(record['owner'])
        return {
            'ready': True,
            'bag': [self.slot_view(item) for item in record['inventory']],
            'player': [self.slot_view(item) for item in I.read_player(player)] if player else None,
        }


class EquipmentFeature(Feature):
    """伙伴的 6 个装备槽：一键装备（自动选槽）、卸下到伙伴背包。"""
    name = 'equipment'

    def register(self, router):
        router.register('equipment.equip', self.equip)
        router.register('equipment.unequip', self.unequip)

    @property
    def inventory(self):
        return self.system.feature('inventory')

    def equip(self, tx, params):
        bag = self.inventory
        slots = Slots(tx)
        source = slots.address({'area': params.get('area'), 'slot': params.get('slot')})
        if source[0] == 'equip':
            raise Refused(u'它已经装备着了。')
        item = bag.check_source(tx, slots, source, params.get('expect'))
        target = bag.info.slot_for(item)
        if target is None:
            raise Refused(u'这件物品不能装备。')
        old = tx.record['equipment'].get(target)
        rest = item['count'] - 1
        slots.set(('equip', target), I.with_count(item, 1))
        if rest > 0:
            slots.set(source, I.with_count(item, rest))
            if not I.empty(old):
                # 原装备放回伙伴背包；从玩家背包装备的，伙伴背包满了就放回玩家背包
                targets = slots.bag_slots() + (slots.player_slots() if source[0] == 'player' else [])
                if bag.stash(slots, targets, old):
                    raise Refused(u'背包满了，原来的装备没地方放。')
        else:
            slots.set(source, old)  # 原装备换到原来的格子

    def unequip(self, tx, params):
        bag = self.inventory
        slots = Slots(tx)
        where = slots.address({'area': 'equip', 'slot': params.get('slot')})
        item = bag.check_source(tx, slots, where, params.get('expect'))
        if bag.stash(slots, slots.bag_slots(), item):
            raise Refused(u'伙伴背包满了，先腾出一格。')
        slots.set(where, None)

    def view(self, record):
        bag = self.inventory
        return {
            'ready': True,
            'slots': [{'key': key, 'label': EQUIP_LABELS[key], 'item': bag.slot_view(record['equipment'].get(key))}
                      for key in EQUIP_SLOTS],
        }

