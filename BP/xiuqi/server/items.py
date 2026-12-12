# -*- coding: utf-8 -*-
"""物品工具：物品字典比较、堆叠上限、装备位置判断、玩家背包读写（带撤销）。

伙伴背包和装备里存的物品字典，就是 GetPlayerAllItems(getUserData=True) 读出来的原样，
只去掉重复的旧键（itemName/auxValue），写回玩家背包时也原样给 SetPlayerAllItems。
"""
import mod.server.extraServerApi as api
from ..common import config
from ..common.errors import Refused
from ..common.util import clone, native, item_name

Factory = api.GetEngineCompFactory()
Enum = api.GetMinecraftEnum()

PLAYER_SLOTS = 36  # 0-8 快捷栏，9-35 背包

ARMOR = ('head', 'chest', 'legs', 'feet')
ARMOR_SUFFIX = {'helmet': 'head', 'chestplate': 'chest', 'leggings': 'legs', 'boots': 'feet'}
TOOLS = ('pickaxe', 'axe', 'shovel', 'hoe', 'shears', 'sword', 'trident', 'spear', 'mace')
TORCHES = ('minecraft:torch', 'minecraft:soul_torch', 'minecraft:redstone_torch')


# ---- 物品字典 ----
def empty(item):
    return not item or (item.get('count') or 0) <= 0 or item_name(item) in ('', 'minecraft:air')


def aux(item):
    item = item or {}
    return int(item.get('newAuxValue', item.get('auxValue', 0)) or 0)


def normalize(item):
    """存进记录前统一格式；空物品返回 None。"""
    if empty(item):
        return None
    value = clone(item)
    value['newItemName'] = item_name(item)
    value['newAuxValue'] = aux(item)
    value.pop('itemName', None)
    value.pop('auxValue', None)
    value['count'] = int(value['count'])
    return value


def same_kind(a, b):
    """除数量外完全相同：可以叠在一起。"""
    if empty(a) or empty(b):
        return False
    a = normalize(a)
    b = normalize(b)
    a.pop('count')
    b.pop('count')
    return a == b


def with_count(item, count):
    value = normalize(item)
    if value is None or count <= 0:
        return None
    value['count'] = count
    return value


def is_doll(item):
    return item_name(item) == config.ITEM_DOLL


class ItemInfo(object):
    """GetItemBasicInfo 的缓存（物品种类固定，不会变）。"""

    def __init__(self, level):
        self.level = level
        self.cache = {}

    def get(self, item):
        key = (item_name(item), aux(item))
        if key not in self.cache:
            info = Factory.CreateItem(self.level).GetItemBasicInfo(native(key[0]), key[1]) or {}
            self.cache[key] = info
        return self.cache[key]

    def max_stack(self, item):
        if empty(item):
            return 64
        return max(1, int(self.get(item).get('maxStackSize') or 64))

    def label(self, item):
        """给玩家看的物品名：有自定义名用自定义名，没有用原版名。"""
        if empty(item):
            return u''
        name = self.get(item).get('itemName') or item_name(item).split(':')[-1]
        if not isinstance(name, type(u'')):
            name = name.decode('utf-8', 'ignore')
        return name

    def kind(self, item):
        """装备种类：armor 槽名 / shield / torch / bow / 工具名；不能装备返回 None。"""
        if empty(item) or is_doll(item):
            return None
        name = item_name(item)
        short = name.split(':')[-1]
        info = self.get(item)
        if name in TORCHES:
            return 'torch'
        if short == 'bow':
            return 'bow'
        if short == 'shield':
            return 'shield'
        if info.get('itemType') == 'armor' and info.get('armorSlot') in (0, 1, 2, 3):
            return ARMOR[info['armorSlot']]
        for suffix, slot in ARMOR_SUFFIX.items():
            if short == suffix or short.endswith('_' + suffix):
                return slot
        if short in ('trident', 'mace') or short.endswith('_spear') or short == 'spear':
            return 'spear' if 'spear' in short else short
        if info.get('itemType') in TOOLS:
            return info['itemType']
        for tool in TOOLS:
            if short.endswith('_' + tool):
                return tool
        return None

    def slot_for(self, item):
        """这件物品该放哪个装备槽：main/off/head/chest/legs/feet；不能装备返回 None。"""
        kind = self.kind(item)
        if kind is None:
            return None
        if kind == 'shield':
            return 'off'
        if kind in ARMOR:
            return kind
        return 'main'


# ---- 玩家背包 ----
class PlayerInventory(object):
    """一次事务里对玩家背包的读写。写之前记下原物品，失败时由 tx.undo 原样写回。"""

    def __init__(self, tx):
        self.tx = tx
        self.player = tx.player
        self.comp = Factory.CreateItem(self.player)
        self._items = None

    @property
    def items(self):
        if self._items is None:
            raw = self.comp.GetPlayerAllItems(Enum.ItemPosType.INVENTORY, True) or []
            items = [normalize(raw[i]) if i < len(raw) else None for i in range(PLAYER_SLOTS)]
            self._items = items
        return self._items

    def get(self, slot):
        return self.items[slot]

    def set(self, slot, item):
        before = self.items[slot]
        if before == item:
            return
        if not self._write(slot, item):
            raise Refused(u'玩家背包写入失败，请重试。')
        self.items[slot] = item
        self.tx.undo(lambda: self._write(slot, before))

    def _write(self, slot, item):
        if empty(item):
            return bool(self.comp.SetInvItemNum(slot, 0))
        result = self.comp.SetPlayerAllItems({(Enum.ItemPosType.INVENTORY, slot): native(item)}) or {}
        return bool(result.get((Enum.ItemPosType.INVENTORY, slot)))


def read_player(level_player):
    """只读：给视图用。"""
    raw = Factory.CreateItem(level_player).GetPlayerAllItems(Enum.ItemPosType.INVENTORY, True) or []
    return [normalize(raw[i]) if i < len(raw) else None for i in range(PLAYER_SLOTS)]
