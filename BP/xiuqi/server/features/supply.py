# -*- coding: utf-8 -*-
"""补给：伙伴从自己背包里拿东西给主人。

三种补给（各自可开关）：
  食物  主人饱食度低于阈值、自己背包里没吃的 -> 给 1 份食物（按食物偏好）
  工具  主人手上的工具/武器/盔甲坏掉 -> 给 1 件同类的（优先用指定的备用装备）
  方块  主人放完手上最后一个方块 -> 补一组同种方块
发放方式：关闭 / 自动放进主人背包 / 丢到主人面前 / 递到面前（伙伴走到主人跟前，主人空手交互接过；
15 秒没接或走远就作罢，东西留在伙伴背包。公仔收在背包里时按“放进背包”处理）。
触发条件：伙伴放出且离主人不远，或者公仔就在主人背包里。面板开着时不补给，两次补给至少隔 interval 秒。
TODO(render): 递东西的动作和手上显示的物品等渲染会话接。
"""
import math
import mod.server.extraServerApi as api
from ...common import states, timing
from ...common.errors import Refused
from ...common.util import native, distance, item_name
from .. import items as I
from .base import Feature
from .inventory import Slots

Factory = api.GetEngineCompFactory()

MODES = (('off', u'关闭'), ('auto', u'放进背包'), ('drop', u'丢到面前'), ('hand', u'递到面前'))
FOOD_GROUPS = (
    ('any', u'常见食物', None),
    ('bread', u'只给面包', ('bread',)),
    ('cooked', u'只给熟食', ('cooked_beef', 'cooked_porkchop', 'cooked_chicken', 'cooked_mutton',
                            'cooked_rabbit', 'cooked_cod', 'cooked_salmon', 'baked_potato')),
    ('fruit', u'只给果蔬', ('apple', 'melon_slice', 'sweet_berries', 'carrot', 'golden_carrot')),
)
COMMON_FOOD = frozenset('minecraft:' + name for _key, _label, names in FOOD_GROUPS if names for name in names)
DEFAULTS = {'mode': 'auto', 'food': True, 'tool': True, 'block': True,
            'food_choice': 'any', 'hunger': 14, 'interval': 30, 'backup': None}
HUNGER_RANGE = (2, 20, 2)      # 最小、最大、步长
INTERVAL_RANGE = (10, 120, 10)
NEAR = 6.0                     # 放出时离主人多远以内才补给
CHECK_EVERY = timing.TICK_RATE
NEED_TTL = timing.TICK_RATE * 30  # 工具坏了/方块用完后，30 秒内补给有效
CANDIDATES = 6
OFFER_TICKS = timing.TICK_RATE * 15


def settings(record):
    value = dict(DEFAULTS)
    value.update(record.get('supply') or {})
    return value


class SupplyFeature(Feature):
    name = 'supply'

    def __init__(self, system):
        Feature.__init__(self, system)
        self.needs = {}     # player -> {'kind': 'tool'|'block', ...}
        self.placing = {}   # player -> (tick, 方块名, aux, 快捷栏格)
        self.next_at = {}   # player -> 下次可以补给的 tick
        self.offers = {}    # player -> 正在递的东西 {'slot', 'expect', 'kind', 'amount', 'label', 'until'}

    @property
    def info(self):
        return self.system.feature('inventory').info

    def register(self, router):
        router.register('supply.set', self.set_option)
        router.register('supply.give', self.give)  # 只供服务端内部调用

    # ---- 引擎事件（server/system.py 转发） ----
    def on_durability(self, args):
        player = args.get('entityId')
        if player not in self.system.players or self.system.feature('behavior').borrowing:
            return  # 伙伴采掘时工具借在主人手上，坏了不算主人的
        if (args.get('durabilityBefore') or 0) > 0 and (args.get('durability') or 0) <= 0:
            kind = self.info.kind(args.get('itemDict'))
            if kind:
                self.needs[player] = {'kind': 'tool', 'tool': kind, 'until': self.system.ticks + NEED_TTL}

    def on_block_placed(self, args):
        player = args.get('entityId')
        if player in self.system.players:
            slot = Factory.CreateItem(player).GetSelectSlotId()
            self.placing[player] = (self.system.ticks, args.get('fullName'), args.get('auxData') or 0, slot)

    def player_left(self, player, record):
        for table in (self.needs, self.placing, self.next_at):
            table.pop(player, None)

    # ---- 检查 ----
    def tick(self, ticks):
        for player, (tick, name, aux, slot) in list(self.placing.items()):
            if ticks - tick < 2:
                continue  # 放置事件时背包还没扣，隔两帧再看手上空没空
            self.placing.pop(player, None)
            if player in self.system.players and I.empty(I.read_player(player)[slot]):
                self.needs[player] = {'kind': 'block', 'name': name, 'aux': aux, 'until': ticks + NEED_TTL}
        for player, offer in list(self.offers.items()):
            record = self.system.store.for_player(player)
            if (player not in self.system.players or record is None or ticks > offer['until'] or
                    record['form'] != states.DEPLOYED or not self.near(player, record)[0]):
                self.offers.pop(player, None)
                if player in self.system.players:
                    self.system.notify(player, u'没接到，%s还在小修齐背包里。' % offer['label'])
        if ticks % CHECK_EVERY == 0:
            for player in list(self.system.players):
                self.check(player)

    def near(self, player, record):
        """伙伴能不能给东西：放出且在身边，或公仔在主人背包里。返回 (能否, 原因)。"""
        if record['form'] == states.STORED:
            if self.system.feature('doll').find_slot(player, record) is None:
                return False, u'公仔不在你背包里，暂不补给。'
            return True, u''
        entity = record.get('entity')
        companion = self.system.feature('companion')
        if not entity or not self.system.alive(entity):
            return False, u'小修齐不在附近，暂不补给。'
        here, there = companion.foot(player), companion.foot(entity)
        if (not here or not there or companion.dimension(player) != companion.dimension(entity)
                or distance(here, there) > NEAR):
            return False, u'小修齐离你太远，%d 格内才补给。' % int(NEAR)
        return True, u''

    def check(self, player):
        record = self.system.store.for_player(player)
        if record is None:
            return
        cfg = settings(record)
        if cfg['mode'] == 'off' or player in self.offers or self.system.ticks < self.next_at.get(player, 0):
            return
        if self.system.feature('panel').is_open(player) or not self.near(player, record)[0]:
            return
        need = self.needs.get(player)
        if need and need['until'] < self.system.ticks:
            self.needs.pop(player, None)
            need = None
        params = None
        if need and need['kind'] == 'tool' and cfg['tool']:
            slot = self.find_tool(record, need['tool'], cfg)
            params = slot is not None and {'kind': 'tool', 'slot': slot}
        elif need and need['kind'] == 'block' and cfg['block']:
            slot = self.find_block(record, need['name'], need['aux'])
            params = slot is not None and {'kind': 'block', 'slot': slot}
        if not params and cfg['food'] and self.hungry(player, cfg):
            slot = self.find_food(record, cfg['food_choice'])
            params = slot is not None and {'kind': 'food', 'slot': slot}
        if not params:
            return
        if params['kind'] != 'food':
            self.needs.pop(player, None)
        self.next_at[player] = self.system.ticks + cfg['interval'] * timing.TICK_RATE
        params['expect'] = item_name(record['inventory'][params['slot']])
        self.system.run_quietly(player, 'supply.give', params)

    def hungry(self, player, cfg):
        hunger = Factory.CreatePlayer(player).GetPlayerHunger()
        if hunger is None or hunger >= cfg['hunger']:
            return False
        return not any(self.is_food(item) for item in I.read_player(player))

    def is_food(self, item):
        if I.empty(item):
            return False
        return item_name(item) in COMMON_FOOD or (self.info.get(item).get('foodNutrition') or 0) > 0

    # ---- 在伙伴背包里找东西 ----
    def find_food(self, record, choice):
        names = dict((key, group) for key, _label, group in FOOD_GROUPS).get(choice)
        allowed = COMMON_FOOD if names is None else frozenset('minecraft:' + name for name in names)
        for slot, item in enumerate(record['inventory']):
            if not I.empty(item) and item_name(item) in allowed:
                return slot
        return None

    def find_tool(self, record, kind, cfg):
        backup = cfg.get('backup')
        found = None
        for slot, item in enumerate(record['inventory']):
            if I.empty(item) or self.info.kind(item) != kind:
                continue
            if 'durability' in item and (item.get('durability') or 0) <= 0:
                continue
            if backup and I.normalize(item) == backup:
                return slot
            if found is None:
                found = slot
        return found

    def find_block(self, record, name, aux):
        loose = None
        for slot, item in enumerate(record['inventory']):
            if I.empty(item) or item_name(item) != name:
                continue
            if I.aux(item) == aux:
                return slot
            if loose is None:
                loose = slot
        return loose

    # ---- 发放 ----
    def give(self, tx, params):
        record = tx.record
        cfg = settings(record)
        slot, kind = params.get('slot'), params.get('kind')
        if cfg['mode'] == 'off' or kind not in ('food', 'tool', 'block'):
            raise Refused(u'补给已关闭。')
        if not isinstance(slot, int) or not 0 <= slot < len(record['inventory']):
            raise Refused(u'补给物品不存在。')
        item = record['inventory'][slot]
        if I.empty(item) or item_name(item) != params.get('expect'):
            raise Refused(u'补给物品已经变了。')
        amount = item['count'] if kind == 'block' else 1
        take = I.with_count(item, amount)
        label = self.info.label(item)
        if cfg['mode'] == 'hand' and record['form'] == states.DEPLOYED:
            offer = {'slot': slot, 'expect': item_name(item), 'kind': kind, 'amount': amount, 'label': label,
                     'until': self.system.ticks + OFFER_TICKS}
            tx.after(lambda: self.offers.__setitem__(tx.player, offer))
            tx.after(lambda: self.system.notify(tx.player, u'小修齐想递给你%s，空手点它接过来。' % label))
            return
        if cfg['mode'] == 'drop':
            self.drop(tx, take)
            text = u'小修齐把%s放在你面前了。' % label
        else:
            self.put(tx, take, prefer_hand=kind != 'food')
            text = u'小修齐递给你%s。' % label
        record['inventory'][slot] = I.with_count(item, item['count'] - amount)
        if kind == 'tool' and cfg.get('backup') and I.normalize(item) == cfg['backup']:
            record.setdefault('supply', {})['backup'] = None  # 备用装备用掉了
        tx.after(lambda: self.system.notify(tx.player, text))

    def take(self, player):
        """主人空手交互伙伴：接过正在递的东西。没有在递返回 False。"""
        offer = self.offers.pop(player, None)
        if offer is None:
            return False

        def hand_over(tx):
            inventory = tx.record['inventory']
            item = inventory[offer['slot']]
            if I.empty(item) or item_name(item) != offer['expect']:
                raise Refused(u'要递的东西已经不在它背包里了。')
            amount = min(offer['amount'], item['count'])
            self.put(tx, I.with_count(item, amount), prefer_hand=offer['kind'] != 'food')
            inventory[offer['slot']] = I.with_count(item, item['count'] - amount)
            tx.after(lambda: self.system.notify(player, u'接到了%s。' % offer['label']))
        try:
            self.system.router.apply(player, hand_over)
        except Refused as error:
            self.system.notify(player, error.message)
        return True

    def offering(self, player):
        return player in self.offers

    def put(self, tx, item, prefer_hand):
        slots = Slots(tx)
        if prefer_hand:
            hand = ('player', Factory.CreateItem(tx.player).GetSelectSlotId())
            if 0 <= hand[1] < I.PLAYER_SLOTS and I.empty(slots.get(hand)):
                slots.set(hand, item)
                return
        if self.system.feature('inventory').stash(slots, slots.player_slots(), item):
            raise Refused(u'你的背包满了，小修齐没法把东西给你。')

    def drop(self, tx, item):
        companion = self.system.feature('companion')
        foot = companion.foot(tx.player)
        if not foot:
            raise Refused(u'找不到你的位置。')
        yaw = math.radians((Factory.CreateRot(tx.player).GetRot() or (0, 0))[1])
        point = (foot[0] - math.sin(yaw) * 1.2, foot[1] + 0.5, foot[2] + math.cos(yaw) * 1.2)
        entity = self.system.CreateEngineItemEntity(native(item), companion.dimension(tx.player), point)
        if not entity:
            raise Refused(u'东西没能放下来，还在伙伴背包里。')
        tx.undo(lambda: self.system.DestroyEntity(entity))

    # ---- 设置 ----
    def set_option(self, tx, params):
        record = tx.record
        key, value = params.get('key'), params.get('value')
        cfg = record.setdefault('supply', {})
        if key == 'mode' and value in dict(MODES):
            cfg['mode'] = value
        elif key in ('food', 'tool', 'block') and isinstance(value, bool):
            cfg[key] = value
        elif key == 'food_choice' and value in [group[0] for group in FOOD_GROUPS]:
            cfg['food_choice'] = value
        elif key in ('hunger', 'interval') and isinstance(value, int) and not isinstance(value, bool):
            low, high, _step = HUNGER_RANGE if key == 'hunger' else INTERVAL_RANGE
            cfg[key] = max(low, min(high, value))
        elif key == 'backup':
            if value is None:
                cfg['backup'] = None
            elif isinstance(value, int) and 0 <= value < len(record['inventory']):
                item = record['inventory'][value]
                if I.empty(item) or not self.info.kind(item):
                    raise Refused(u'备用装备要选工具、武器或盔甲。')
                cfg['backup'] = I.normalize(item)
            else:
                raise Refused(u'请选择伙伴背包里的物品。')
        else:
            raise Refused(u'无效的补给设置。')

    # ---- 视图 ----
    def tool_label(self, item):
        label = self.info.label(item)
        top = int(self.info.get(item).get('maxDurability') or 0)
        if top > 0 and 'durability' in item:
            label += u' %d%%' % int(100.0 * (item.get('durability') or 0) / top)
        return label

    def view(self, record):
        cfg = settings(record)
        backup = cfg.get('backup')
        candidates = []
        backup_present = False
        for slot, item in enumerate(record['inventory']):
            if I.empty(item) or not self.info.kind(item):
                continue
            chosen = bool(backup) and I.normalize(item) == backup
            backup_present = backup_present or chosen
            entry = {'slot': slot, 'label': self.tool_label(item), 'backup': chosen}
            if chosen:
                candidates.insert(0, entry)
            else:
                candidates.append(entry)
        player = self.system.player_of(record['owner'])
        if cfg['mode'] == 'off':
            status = u'补给已关闭。'
        elif player is None:
            status = u''
        else:
            ok, reason = self.near(player, record)
            status = reason if not ok else (u'小修齐在身边，需要时会%s。' % {
                'auto': u'直接放进你的背包', 'drop': u'放在你面前',
                'hand': u'递到你面前（空手点它接过）'}[cfg['mode']])
        if not candidates:
            backup_text = u'伙伴背包里没有工具、武器或盔甲。'
        elif backup and not backup_present:
            backup_text = u'备用装备不在背包里了，点一件重新指定。'
        elif backup:
            backup_text = u'工具坏了先给备用的；再点一次取消。'
        else:
            backup_text = u'点一件指定为备用装备（可不选）。'
        return {
            'ready': True,
            'mode': cfg['mode'],
            'mode_label': dict(MODES).get(cfg['mode'], u''),
            'food': bool(cfg['food']),
            'tool': bool(cfg['tool']),
            'block': bool(cfg['block']),
            'food_choice': cfg['food_choice'],
            'food_choice_label': dict((key, label) for key, label, _names in FOOD_GROUPS).get(cfg['food_choice'], u''),
            'food_choices': [key for key, _label, _names in FOOD_GROUPS],
            'hunger': cfg['hunger'],
            'hunger_range': list(HUNGER_RANGE),
            'interval': cfg['interval'],
            'interval_range': list(INTERVAL_RANGE),
            'candidates': candidates[:CANDIDATES],
            'backup_text': backup_text,
            'status': status,
        }
