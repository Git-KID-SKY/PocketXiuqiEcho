# -*- coding: utf-8 -*-
"""主人交互伙伴实体时，按手上拿的东西分支。从旧版 BP/companion/interactions.py 移植。

  潜行 + 木棍     收回成公仔
  它倒下了        空手：开始救治（server/features/health.py）；拿着东西：提示先空出手
  木棍            跟随 -> 散步 -> 等候 -> 跟随 轮流切换
  空手            正在递东西给你：接过来（补给“递到面前”）；否则打开面板
  工具/武器/盔甲/盾牌   直接装备（取 1 个，原来的装备还给你）
  食物            喂它回血
  命名牌（带名字）  按命名牌上的名字改名（命名牌不消耗）
  其他            打开面板
"""
import mod.server.extraServerApi as api
from ...common import states
from ...common.errors import Refused
from ...common.util import distance, item_name
from .. import items as I
from .base import Feature

Factory = api.GetEngineCompFactory()
Enum = api.GetMinecraftEnum()

RANGE = 4.5
DEBOUNCE = 8
STICK = 'minecraft:stick'


class InteractFeature(Feature):
    name = 'interact'

    def __init__(self, system):
        Feature.__init__(self, system)
        self.last = {}  # player -> 上次交互的 tick（一次点击可能触发多次事件）

    def on_interact(self, player, record):
        """server/system.py 已经确认是主人在交互自己的伙伴。"""
        if self.system.ticks - self.last.get(player, -999) < DEBOUNCE:
            return
        self.last[player] = self.system.ticks
        entity = record.get('entity')
        here, there = Factory.CreatePos(player).GetFootPos(), Factory.CreatePos(entity).GetFootPos()
        if not here or not there or distance(here, there) > RANGE:
            raise Refused(u'靠近一点再交互。')
        slot = Factory.CreateItem(player).GetSelectSlotId()
        held = I.normalize(Factory.CreateItem(player).GetPlayerItem(Enum.ItemPosType.INVENTORY, slot, True))
        name = item_name(held) if held else ''
        sneaking = bool(Factory.CreatePlayer(player).isSneaking())
        if name == STICK and sneaking:
            self.run(player, 'companion.recall')
            return
        if record.get('fallen'):
            if held:
                raise Refused(u'它倒下了，空出手再靠近交互救治。')
            self.system.feature('health').start_revive(player, record)
            return
        if name == STICK:
            self.cycle(player, record)
            return
        if not held:
            if not self.system.feature('supply').take(player):
                self.system.feature('panel').open_for(player)
            return
        info = self.system.feature('inventory').info
        if info.slot_for(held):
            self.run(player, 'equipment.equip', {'area': 'player', 'slot': slot,
                                                 'expect': {'name': name, 'count': held['count']}})
            self.system.feature('behavior').reset(record['id'])
            self.system.notify(player, u'装备好了。')
            return
        if int(info.get(held).get('foodNutrition') or 0) > 0:
            self.system.feature('health').feed(player, slot)
            return
        if name == 'minecraft:name_tag':
            label = self.tag_name(held)
            if label:
                self.run(player, 'appearance.rename', {'name': label})
                self.system.notify(player, u'它现在叫“%s”了。' % label)
                return
        self.system.feature('panel').open_for(player)

    def run(self, player, action, params=None):
        self.system.router.run(player, action, params or {})

    @staticmethod
    def tag_name(item):
        label = item.get('customName') or ((item.get('userData') or {}).get('display') or {}).get('Name')
        if isinstance(label, dict):
            label = label.get('__value__')
        if isinstance(label, bytes):
            label = label.decode('utf-8', 'ignore')
        return label or None

    def cycle(self, player, record):
        """木棍：跟随 -> 散步 -> 等候 -> 跟随。"""
        work = self.system.feature('work')
        waiting = record.get('behavior') == states.WAIT
        strolling = not waiting and work.mode(record) == 'stroll'

        def change(tx):
            if waiting:
                states.set_behavior(tx.record, states.FOLLOW)
                tx.record['work'] = {'mode': 'follow'}
            elif strolling:
                states.set_behavior(tx.record, states.WAIT)
            else:
                states.set_behavior(tx.record, states.FOLLOW)
                tx.record['work'] = {'mode': 'stroll'}
        self.system.router.apply(player, change)
        self.system.feature('behavior').reset(record['id'])
        self.system.notify(player, u'留在这里等你。' if strolling else u'跟着你。' if waiting else u'在你附近散步。')

    def player_left(self, player, record):
        self.last.pop(player, None)
