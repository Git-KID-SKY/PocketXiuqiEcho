# -*- coding: utf-8 -*-
"""公仔物品：开局发放、找到玩家背包里的公仔、收回时还给玩家。"""
import mod.server.extraServerApi as api
from ...common import timing
from ...common.errors import Refused
from ...common.util import native, item_name
from ...common import config
from .. import record as records
from .base import Feature

Factory = api.GetEngineCompFactory()
Enum = api.GetMinecraftEnum()
HOTBAR_AND_BAG = 36


class DollFeature(Feature):
    name = 'doll'

    def __init__(self, system):
        Feature.__init__(self, system)
        self.waiting = set()  # 开局公仔因背包满还没发出去的玩家

    # ---- 背包读写 ----
    def inventory(self, player):
        return Factory.CreateItem(player).GetPlayerAllItems(Enum.ItemPosType.INVENTORY, True) or []

    def find_slot(self, player, record):
        for slot, item in enumerate(self.inventory(player)[:HOTBAR_AND_BAG]):
            if records.doll_id(item) == record['id']:
                return slot
        return None

    def carried(self, player):
        return Factory.CreateItem(player).GetPlayerItem(Enum.ItemPosType.CARRIED, 0, True)

    def is_doll(self, item):
        return item_name(item) == config.ITEM_DOLL and records.doll_id(item) is not None

    def give(self, tx):
        """把公仔放进玩家背包的第一个空格，并登记撤销动作。背包满抛 Refused。"""
        items = self.inventory(tx.player)[:HOTBAR_AND_BAG]
        slot = next((i for i, item in enumerate(items) if not item or not item.get('count')), None)
        if slot is None:
            raise Refused(u'背包满了，先空出一格。')
        comp = Factory.CreateItem(tx.player)
        if not comp.SpawnItemToPlayerInv(native(records.doll_item(tx.record)), tx.player, slot):
            raise Refused(u'公仔没能放进背包，先空出一格。')
        tx.undo(lambda: comp.SetInvItemNum(slot, 0))

    def take(self, tx, slot):
        """从玩家背包那一格拿走一个公仔，并登记撤销动作（失败时放回原格）。"""
        comp = Factory.CreateItem(tx.player)
        item = comp.GetPlayerItem(Enum.ItemPosType.INVENTORY, slot, True)
        count = (item or {}).get('count') or 0
        if count <= 0 or not comp.SetInvItemNum(slot, count - 1):
            raise Refused(u'公仔暂时拿不出来，请重试。')
        if count > 1:
            tx.undo(lambda: comp.SetInvItemNum(slot, count))
        else:
            tx.undo(lambda: comp.SpawnItemToPlayerInv(native(item), tx.player, slot))

    def is_spare(self, player, slot):
        """没绑定任何现存伙伴的公仔：创造栏/指令拿到的空白公仔、旧版公仔、伙伴记录已不存在的公仔。
        这种公仔可以用来放出自己的伙伴（放出时消耗掉，收回时再发一只绑定好的）。"""
        if slot is None:
            return False
        item = Factory.CreateItem(player).GetPlayerItem(Enum.ItemPosType.INVENTORY, slot, True)
        if item_name(item) != config.ITEM_DOLL:
            return False
        cid = records.doll_id(item)
        return cid is None or self.system.store.get(cid) is None

    # ---- 开局发放 ----
    def player_ready(self, player, record):
        if not record['doll_issued']:
            self.waiting.add(player)
            self.try_issue(player)

    def player_left(self, player, record):
        self.waiting.discard(player)

    def tick(self, ticks):
        if ticks % timing.STARTER_RETRY == 0:
            for player in list(self.waiting):
                self.try_issue(player)

    def try_issue(self, player):
        try:
            self.system.router.run(player, 'doll.issue', {})
        except Refused as error:
            self.system.notify(player, error.message)

    def register(self, router):
        router.register('doll.issue', self.issue)

    def issue(self, tx, params):
        record = tx.record
        if record['doll_issued']:
            self.waiting.discard(tx.player)
            return
        self.give(tx)
        record['doll_issued'] = True
        self.waiting.discard(tx.player)
        tx.after(lambda: self.system.notify(tx.player, u'收到小修齐公仔！拿在手里对着地面使用，就能把它放出来。'))
