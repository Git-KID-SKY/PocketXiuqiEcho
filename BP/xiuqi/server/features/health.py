# -*- coding: utf-8 -*-
"""伙伴的血量、喂食、自己吃东西，以及倒下与救治。从旧版 BP/companion/interactions.py 移植，规则不变。

  血量    record['health']（满 20）是准数，实体生成时写回实体；受伤后按实际伤害扣，最低 1。
  受伤    副手有盾且攻击来自正前方：伤害 ×0.25、扣盾牌耐久；盔甲按护甲值减伤（每点 4%，最多 80%），
          每次受伤每件盔甲扣 1 点耐久。虚空、饥饿、溺水、窒息、魔法、凋零伤害不算护甲。
  倒下    受到致命伤害时不会死：倒在原地（血量 1，不再受伤），停下手上的事，提示主人来救。
  救治    空手靠近交互，然后待在原地、手里保持空着 3 秒 -> 救起来（血量 4，3 秒内不受伤）。
  喂食    拿食物交互：没满血时吃 1 个，回复食物的饱食度那么多血（至少 1）。
  自己吃  设置里打开“受伤时自己吃东西回血”后，没满血、没在干活时每 3 秒从自己背包吃 1 个。
TODO(render): 倒地动作、救治特效、吃东西动作等渲染会话接。
"""
import random
import mod.server.extraServerApi as api
from ...common import states
from ...common.errors import Refused
from ...common.util import distance
from .. import items as I
from .base import Feature
from .settings import settings as companion_settings
from ..work.rules import in_front, wear

Factory = api.GetEngineCompFactory()
Enum = api.GetMinecraftEnum()

MAX_HEALTH = 20
ARMOR = ('head', 'chest', 'legs', 'feet')
NO_ARMOR_CAUSES = ('void', 'starve', 'drowning', 'suffocation', 'magic', 'wither')
REVIVE_TICKS = 90
REVIVE_RANGE = 2.5
REVIVE_DRIFT = .65
REVIVED_HEALTH = 4
GRACE_TICKS = 60
EAT_EVERY = 30
EAT_REST = 90


class HealthFeature(Feature):
    name = 'health'

    def __init__(self, system):
        Feature.__init__(self, system)
        self.applied = {}   # 实体 id -> 已写进实体的血量（实体换了就重新写）
        self.revives = {}   # 记录 id -> {'player', 'until', 'origin'}
        self.grace = {}     # 记录 id -> 无敌到哪个 tick
        self.eat_next = {}  # 记录 id -> 下次自己吃东西的 tick

    @property
    def info(self):
        return self.system.feature('inventory').info

    @staticmethod
    def health(record):
        return 1 if record.get('fallen') else max(1, min(MAX_HEALTH, int(record.get('health') or MAX_HEALTH)))

    def entity_health(self, entity):
        return Factory.CreateAttr(entity).GetAttrValue(Enum.AttrType.HEALTH)

    def write_entity(self, entity, value):
        if Factory.CreateAttr(entity).SetAttrValue(Enum.AttrType.HEALTH, value):
            self.applied[entity] = value

    def nutrition(self, item):
        return int(self.info.get(item).get('foodNutrition') or 0)

    # ---- 每 tick ----
    def tick(self, ticks):
        for record in list(self.system.store.records.values()):
            entity = record.get('entity')
            if record['form'] != states.DEPLOYED or not entity or not self.system.alive(entity):
                continue
            if self.applied.get(entity) is None:
                self.write_entity(entity, self.health(record))
            player = self.system.player_of(record['owner'])
            if not player:
                continue
            if record.get('fallen'):
                self.tick_revive(player, record)
            elif ticks % EAT_EVERY == 0:
                self.auto_eat(player, record)
        if ticks % 600 == 0:
            self.applied = dict((e, v) for e, v in self.applied.items() if self.system.alive(e))

    def auto_eat(self, player, record):
        if not companion_settings(record).get('auto_eat') or self.health(record) >= MAX_HEALTH:
            return
        if self.system.ticks < self.eat_next.get(record['id'], 0):
            return
        if (self.system.feature('behavior').runtime.get(record['id']) or {}).get('job'):
            return
        slot = next((i for i, item in enumerate(record['inventory'])
                     if not I.empty(item) and self.nutrition(item) > 0), None)
        if slot is None:
            return
        self.eat_next[record['id']] = self.system.ticks + EAT_REST

        def eat(tx):
            item = tx.record['inventory'][slot]
            amount = max(1, self.nutrition(item))
            tx.record['inventory'][slot] = I.with_count(item, item['count'] - 1)
            self.heal(tx, amount)
        try:
            self.system.router.apply(player, eat)
        except Refused:
            pass

    def heal(self, tx, amount):
        record = tx.record
        value = min(MAX_HEALTH, self.health(record) + amount)
        record['health'] = value
        entity = record.get('entity')
        if entity:
            tx.after(lambda: self.write_entity(entity, value))
        return value

    # ---- 喂食（交互） ----
    def feed(self, player, slot):
        def eat(tx):
            record = tx.record
            if record.get('fallen'):
                raise Refused(u'它倒下了，先空手靠近交互救治。')
            if self.health(record) >= MAX_HEALTH:
                raise Refused(u'它现在很健康，不用喂。')
            hands = I.PlayerInventory(tx)
            food = hands.get(slot)
            amount = self.nutrition(food)
            if I.empty(food) or amount <= 0:
                raise Refused(u'这不是能吃的东西。')
            hands.set(slot, I.with_count(food, food['count'] - 1))
            value = self.heal(tx, max(1, amount))
            tx.after(lambda: self.system.notify(player, u'小修齐吃饱了一点（%d/%d）。' % (value, MAX_HEALTH)))
        self.system.router.apply(player, eat)

    # ---- 受伤（server/system.py 的 DamageEvent 经 behavior 转过来） ----
    def on_damage(self, args):
        victim = args.get('entityId')
        record = self.system.store.for_entity(victim) if victim else None
        if record is None:
            return
        if record.get('fallen') or self.system.ticks < self.grace.get(record['id'], 0):
            args['damage'] = 0
            args['knock'] = False
            args['ignite'] = False
            return
        amount = max(0, args.get('damage') or 0)
        player = self.system.player_of(record['owner'])
        if amount <= 0 or not player:
            return
        cause = args.get('cause')
        attacker = args.get('srcId')
        shielded = False
        if (self.info.kind(record['equipment'].get('off')) == 'shield' and attacker and self.system.alive(attacker)
                and cause in (Enum.ActorDamageCause.EntityAttack, Enum.ActorDamageCause.Projectile)):
            here, there = Factory.CreatePos(victim).GetFootPos(), Factory.CreatePos(attacker).GetFootPos()
            if here and there and in_front(here, Factory.CreateRot(victim).GetRot()[1], there):
                shielded = True
                amount *= .25
                args['knock'] = False
        defense = sum(max(0, self.info.get(record['equipment'].get(k)).get('armorDefense') or 0) for k in ARMOR)
        if cause not in NO_ARMOR_CAUSES:
            amount *= 1 - min(20, defense) * .04
        current = self.entity_health(victim) or self.health(record)
        if amount >= current:
            args['damage'] = 0
            args['knock'] = False
            self.down(player, record, shielded, amount)
            return
        args['damage'] = amount
        self.hurt(player, record, current - amount, shielded, amount)

    def wear_on_hit(self, record, shielded, amount):
        equipment = record['equipment']
        if shielded:
            shield = equipment.get('off')
            maximum = self.info.get(shield).get('maxDurability', 336)
            for _ in range(int(amount) + 2):
                if I.empty(shield):
                    break
                shield = wear(shield, maximum, random.random())
            equipment['off'] = shield
        for key in ARMOR:
            item = equipment.get(key)
            if not I.empty(item):
                equipment[key] = wear(item, self.info.get(item).get('maxDurability', 1), random.random())

    def hurt(self, player, record, left, shielded, amount):
        def change(tx):
            tx.record['health'] = max(1, int(round(left)))
            self.wear_on_hit(tx.record, shielded, amount)
        try:
            self.system.router.apply(player, change)
        except Refused:
            pass

    def down(self, player, record, shielded=False, amount=0):
        entity = record.get('entity')

        def fall(tx):
            tx.record['fallen'] = True
            tx.record['health'] = 1
            self.wear_on_hit(tx.record, shielded, amount)
        try:
            self.system.router.apply(player, fall)
        except Refused:
            return
        self.write_entity(entity, 1)
        self.system.feature('behavior').reset(record['id'])
        self.system.notify(player, u'小修齐倒下了！空手靠近它交互，待在旁边 3 秒就能救起来。')

    # ---- 救治 ----
    def start_revive(self, player, record):
        if record['id'] in self.revives:
            return
        self.revives[record['id']] = {'player': player, 'until': self.system.ticks + REVIVE_TICKS,
                                      'origin': Factory.CreatePos(player).GetFootPos()}
        self.system.notify(player, u'正在救治，待在原地、手里别拿东西，3 秒。')

    def tick_revive(self, player, record):
        revive = self.revives.get(record['id'])
        if not revive:
            return
        entity = record['entity']
        here = Factory.CreatePos(player).GetFootPos()
        there = Factory.CreatePos(entity).GetFootPos()
        slot = Factory.CreateItem(player).GetSelectSlotId()
        held = Factory.CreateItem(player).GetPlayerItem(Enum.ItemPosType.INVENTORY, slot)
        if (revive['player'] != player or not here or not there or distance(here, there) > REVIVE_RANGE or
                distance(here, revive['origin']) > REVIVE_DRIFT or not I.empty(held)):
            self.revives.pop(record['id'], None)
            self.system.notify(player, u'救治中断了，空手靠近再交互一次。')
            return
        if self.system.ticks < revive['until']:
            return
        self.revives.pop(record['id'], None)

        def stand_up(tx):
            tx.record['fallen'] = False
            tx.record['health'] = REVIVED_HEALTH
            tx.after(lambda: self.write_entity(entity, REVIVED_HEALTH))
        try:
            self.system.router.apply(player, stand_up)
        except Refused as error:
            self.system.notify(player, error.message)
            return
        self.grace[record['id']] = self.system.ticks + GRACE_TICKS
        self.system.notify(player, u'小修齐被救起来了，喂点吃的帮它回血吧。')

    def player_left(self, player, record):
        if record:
            self.revives.pop(record['id'], None)

    def view(self, record):
        return {'ready': True, 'health': self.health(record), 'max': MAX_HEALTH, 'fallen': bool(record.get('fallen'))}
