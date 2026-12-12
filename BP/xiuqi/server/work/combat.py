# -*- coding: utf-8 -*-
"""战斗：保护主人、主动攻击、狩猎。从旧版 BP/companion/work.py、work_modes.py 移植，规则不变。

  找目标  主动攻击只打敌对生物；狩猎/保护还包括野生的牛猪羊鸡兔等；永远不打玩家和有主人的生物。
          保护：只打正在攻击主人/伙伴的（受伤事件登记 18 秒），或离主人 4 格内的敌对生物。
  近战    走到够得着（1.6 格 + 目标半宽）-> 挥一下（1 秒，2/3 秒时命中）-> 武器伤害 + 锋利，磨损 1 点耐久
  射箭    10 格内、视线不被挡 -> 拉弓（1.75 秒，1.17 秒时放箭），每箭扣 1 支箭（无限附魔例外）和 1 点耐久
  举盾    保护模式、没武器但副手有盾：站到主人面前 5 秒，挡住前方的攻击（伤害 ×0.25，扣盾牌耐久），冷却 10 秒
伙伴打出的伤害、射出的箭打中不该打的生物（玩家、宠物……）时取消伤害。
"""
from __future__ import division
import math
import random
import mod.server.extraServerApi as api
from ...common.errors import Refused
from ...common.util import native, item_name
from .. import items as I
from . import rules as R

Factory = api.GetEngineCompFactory()
Enum = api.GetMinecraftEnum()

MELEE_CYCLE, MELEE_IMPACT = 1.0, 0.66667
BOW_CYCLE, BOW_IMPACT = 1.75, 1.16667
BOW_RANGE = 10
GUARD_TICKS = 150
GUARD_COOLDOWN = 300
THREAT_TICKS = 360
ARROW_LIFE = 300
ARROW_KEY = 'xq_arrow'


class Misfire(Refused):
    """箭没生成出来：回滚这次射击（箭和耐久退回），过一会儿再射。"""


class Combat(object):
    def __init__(self, brain):
        self.brain = brain
        self.arrows = {}  # 箭实体 id -> {'owner', 'companion', 'mode', 'expires'}

    @property
    def system(self):
        return self.brain.system

    # ---- 目标 ----
    def attackable(self, target, mode):
        if not target or not self.system.alive(target) or target in api.GetPlayerList():
            return False
        name = Factory.CreateEngineType(target).GetEngineTypeStr()
        allowed = R.HOSTILE | R.HUNTABLE if mode in ('hunt', 'protect') else R.HOSTILE
        if name not in allowed:
            return False
        owner = Factory.CreateActorOwner(target).GetEntityOwner()
        return not owner or owner == '-1'

    def weapon(self, record):
        return self.brain.work.weapon(record)

    def nearby(self, player, record, rt, mode):
        entity = record['entity']
        pos, owner = self.brain.pos(entity), self.brain.pos(player)
        radius = R.SEARCH_RADIUS
        low = (pos[0] - radius, pos[1] - 6, pos[2] - radius)
        high = (pos[0] + radius, pos[1] + 6, pos[2] + radius)
        found = Factory.CreateGame(self.system.level).GetEntitiesInSquareArea(None, low, high, self.brain.dim(entity)) or []
        threats = rt.setdefault('threats', {})
        candidates = []
        for other in found:
            if self.brain.blocked(rt, other) or not self.attackable(other, mode):
                continue
            point = self.brain.pos(other)
            if not point or R.distance(point, owner) > R.WORK_LEASH - 2 or R.distance(point, pos) > R.SEARCH_RADIUS:
                continue
            if mode == 'protect' and threats.get(other, 0) < self.brain.ticks:
                aiming = Factory.CreateAction(other).GetAttackTarget()
                hostile = Factory.CreateEngineType(other).GetEngineTypeStr() in R.HOSTILE
                if aiming not in (player, entity) and (not hostile or R.distance(point, owner) > 4):
                    continue
            candidates.append((R.distance(point, owner) if mode == 'protect' else R.distance(point, pos), other))
        return min(candidates)[1] if candidates else None

    def tick_mode(self, player, record, rt, mode):
        target = self.nearby(player, record, rt, mode)
        if not target:
            rt['status'] = u'守在主人身边' if mode == 'protect' else u'正在寻找目标'
            return False
        kind = self.weapon(record)
        if not kind:
            if mode != 'protect' or self.brain.info.kind(record['equipment'].get('off')) != 'shield':
                return False
            if self.brain.ticks < rt.get('guard_next', 0):
                return False
            kind = 'guard'
            rt['guard_next'] = self.brain.ticks + GUARD_COOLDOWN
        rt['job'] = {'kind': kind, 'entity': target, 'key': target, 'player': player, 'automatic': mode,
                     'started': self.brain.ticks, 'next': self.brain.ticks + 12}
        rt['status'] = u'正在保护主人' if mode == 'protect' else u'正在追踪目标'
        return True

    # ---- 任务 ----
    def tick_job(self, player, record, rt, job):
        entity = record['entity']
        pos, owner = self.brain.pos(entity), self.brain.pos(player)
        if R.distance(pos, owner) > R.WORK_LEASH:
            self.brain.finish(rt, job, u'目标太远，先回到主人身边。', entity)
            return
        if job['kind'] == 'guard':
            self.tick_guard(record, rt, job)
            return
        if I.empty(record['equipment'].get('main')):
            raise Refused(u'武器用完了。')
        brain = self.brain
        if job.get('cycle_started') is not None:
            if brain.ticks >= job['cycle_end']:
                job.pop('cycle_started', None)
                job.pop('impact_done', None)
            elif job.get('impact_done'):
                brain.hold(rt, entity)
                return
        target = job['entity']
        if not self.attackable(target, job['automatic']):
            brain.cancel(rt, entity)
            rt['mode_next'] = brain.ticks + 3
            return
        point = brain.pos(target)
        if not point or brain.dim(target) != brain.dim(entity) or R.distance(point, owner) > R.WORK_LEASH:
            brain.finish(rt, job, u'目标跑远了。', entity)
            return
        bounds = Factory.CreateCollisionBox(target).GetSize() or (.6, 1.8)
        height = max(.12, min(1.1, bounds[1] * .5))
        eye = (pos[0], pos[1] + .65, pos[2])
        aim = (point[0], point[1] + height, point[2])
        gap = R.distance(eye, aim)
        width = max(.1, min(2.0, bounds[0]))
        limit = 1.6 + width * .5 if job['kind'] == 'melee' else BOW_RANGE
        motion = Factory.CreateActorMotion(entity).GetMotion() or (0, 0, 0)
        dimension = brain.dim(entity)
        climbing = not brain.wet(pos, dimension) and (motion[1] > .1 or not brain.grounded(pos, dimension))
        reach = limit - .2 if job['kind'] == 'melee' and job.get('cycle_started') is None else limit
        if climbing or gap > reach or not brain.clear(dimension, eye, aim):
            if job.pop('cycle_started', None) is not None:
                job.pop('impact_done', None)
                job['next'] = brain.ticks + 6
            brain.move(rt, entity, point, 1.2)
            return
        brain.hold(rt, entity)
        brain.turn(entity, point)
        cycle, impact = (MELEE_CYCLE, MELEE_IMPACT) if job['kind'] == 'melee' else (BOW_CYCLE, BOW_IMPACT)
        if job.get('cycle_started') is None:
            if brain.ticks < job['next']:
                return
            job['cycle_started'] = brain.ticks
            job['cycle_end'] = brain.ticks + int(math.ceil(cycle * 30))
            job['impact_at'] = brain.ticks + int(math.ceil(impact * 30))
            job['next'] = job['cycle_end'] + 6
            return
        if brain.ticks < job['impact_at']:
            return
        job['impact_done'] = True
        if job['kind'] == 'melee':
            self.hit(player, entity, target)
        else:
            self.shoot(player, entity, job, eye, aim, gap)

    def hit(self, player, entity, target):
        damage = [1]

        def strike(tx):
            tool = tx.record['equipment'].get('main')
            info = self.brain.info.get(tool)
            # 先写耐久再造成伤害：重启不会白打一下
            tx.record['equipment']['main'] = R.wear(tool, info.get('maxDurability', 1), random.random())
            damage[0] = max(1, info.get('weaponDamage', 1)) + 1.25 * R.enchant(tool, 9)
        self.brain.apply(player, strike)
        Factory.CreateHurt(target).Hurt(damage[0], Enum.ActorDamageCause.EntityAttack, entity, None, True)

    def shoot(self, player, entity, job, eye, aim, gap):
        def release(tx):
            record = tx.record
            bow = record['equipment'].get('main')
            slot = next((i for i, v in enumerate(record['inventory'])
                         if not I.empty(v) and item_name(v) == 'minecraft:arrow'), None)
            if slot is None:
                raise Refused(u'背包里没有箭了。')
            arrow = record['inventory'][slot]
            if not (R.enchant(bow, 22) and I.aux(arrow) == 0):
                record['inventory'][slot] = I.with_count(arrow, arrow['count'] - 1)
            record['equipment']['main'] = R.wear(bow, self.brain.info.get(bow).get('maxDurability', 384), random.random())
            direction = [aim[i] - eye[i] for i in range(3)]
            direction[1] += .5 * .05 * (gap / 1.6) ** 2
            length = math.sqrt(sum(v * v for v in direction))
            direction = tuple(v / length for v in direction)
            start = tuple(eye[i] + direction[i] * .42 for i in range(3))
            projectile = Factory.CreateProjectile(self.system.level).CreateProjectileEntity(entity, 'minecraft:arrow', {
                'position': start, 'direction': direction, 'power': 1.6, 'gravity': .05,
                'damage': 3 + R.enchant(bow, 19), 'auxValue': I.aux(arrow), 'isDamageOwner': False})
            if not projectile or projectile == '-1':
                raise Misfire(u'箭没射出去。')
            tx.undo(lambda: self.system.DestroyEntity(projectile))
            Factory.CreateActorMotion(projectile).SetMotion(tuple(v * 1.6 for v in direction))
            context = {'owner': player, 'companion': entity, 'mode': job.get('automatic'),
                       'expires': self.brain.ticks + ARROW_LIFE}
            self.arrows[projectile] = context
            Factory.CreateExtraData(projectile).SetExtraData(ARROW_KEY, native(context))
        try:
            self.brain.apply(player, release)
        except Misfire:
            job['next'] = self.brain.ticks + 15

    def tick_guard(self, record, rt, job):
        brain = self.brain
        entity = record['entity']
        if brain.ticks - job['started'] >= GUARD_TICKS:
            brain.cancel(rt, entity)
            return
        player = job['player']
        pos = brain.pos(player)
        yaw = Factory.CreateRot(player).GetRot()[1]
        radians = math.radians(yaw)
        target = (pos[0] - math.sin(radians) * 1.1, pos[1], pos[2] + math.cos(radians) * 1.1)
        dimension = brain.dim(player)
        spot = target if brain.wet(pos, dimension) else brain.safe(target, dimension)
        if spot and R.distance(brain.pos(entity), spot) > .45:
            brain.move(rt, entity, spot, 1.3)
        else:
            brain.hold(rt, entity)
            Factory.CreateRot(entity).SetRot((0, yaw))

    # ---- 事件 ----
    def on_damage(self, args):
        """DamageEvent：登记威胁、拦下伙伴误伤、举盾挡伤害。"""
        if (args.get('damage') or 0) <= 0:
            return
        store = self.system.store
        victim, source = args.get('entityId'), args.get('srcId')
        # 1) 保护模式：谁打了主人或伙伴，记下来
        if self.attackable(source, 'protect'):
            for record in store.records.values():
                if self.brain.work.mode(record) != 'protect':
                    continue
                player = self.system.player_of(record['owner'])
                if victim in (player, record.get('entity')):
                    rt = self.brain.runtime.get(record['id'])
                    if rt is not None:
                        rt.setdefault('threats', {})[source] = self.brain.ticks + THREAT_TICKS
                        rt['mode_next'] = 0
        # 2) 伙伴打出的伤害（近战或箭）只能落在该打的目标上
        arrow = args.get('projectileId')
        context = self.arrows.get(arrow)
        if not context and arrow and arrow != '-1':
            context = Factory.CreateExtraData(arrow).GetExtraData(ARROW_KEY)
        record = store.for_entity(source) if source else None
        if record is not None or context:
            if context:
                mode = context.get('mode')
            else:
                job = (self.brain.runtime.get(record['id']) or {}).get('job') or {}
                mode = job.get('automatic')
            if not self.attackable(victim, mode):
                args['damage'] = 0
                args['knock'] = False
                args['ignite'] = False
            return
        # 3) 举盾
        self.guard(args)

    def guard(self, args):
        player, source = args.get('entityId'), args.get('srcId')
        if player not in self.system.players or not self.attackable(source, 'aggressive'):
            return
        if args.get('cause') not in (Enum.ActorDamageCause.EntityAttack, Enum.ActorDamageCause.Projectile):
            return
        record = self.system.store.for_player(player)
        rt = self.brain.runtime.get(record['id']) if record else None
        job = (rt or {}).get('job')
        if not job or job['kind'] != 'guard' or self.brain.ticks - job['started'] >= GUARD_TICKS:
            return
        entity = record.get('entity')
        brain = self.brain
        if not entity or not self.system.alive(entity) or brain.dim(entity) != brain.dim(player):
            return
        if self.brain.info.kind(record['equipment'].get('off')) != 'shield':
            return
        pos, owner, attack = brain.pos(entity), brain.pos(player), brain.pos(source)
        if not attack or R.distance(pos, owner) > 2.5:
            return
        if not R.in_front(pos, Factory.CreateRot(entity).GetRot()[1], attack):
            return
        if not brain.clear(brain.dim(entity), (pos[0], pos[1] + .6, pos[2]), (owner[0], owner[1] + 1, owner[2])):
            return
        damage = args['damage']
        broke = [False]

        def wear_shield(tx):
            shield = tx.record['equipment'].get('off')
            maximum = self.brain.info.get(shield).get('maxDurability', 336)
            for _ in range(int(math.ceil(damage)) + 1):
                if I.empty(shield):
                    break
                shield = R.wear(shield, maximum, random.random())
            tx.record['equipment']['off'] = shield
            broke[0] = I.empty(shield)
        try:
            brain.apply(player, wear_shield)
        except Refused:
            return
        args['damage'] = damage * .25
        args['knock'] = False
        if broke[0]:
            brain.cancel(rt, entity)
            self.system.notify(player, u'盾牌坏了。')

    def on_projectile_hit(self, args):
        """ProjectileDoHitEffectEvent：伙伴的箭打中不该打的生物时直接消失。"""
        identity = args.get('id')
        context = self.arrows.get(identity)
        if not context and identity:
            context = Factory.CreateExtraData(identity).GetExtraData(ARROW_KEY)
        if not context:
            return
        if args.get('hitTargetType') == 'ENTITY' and not self.attackable(args.get('targetId'), context.get('mode')):
            args['cancel'] = True
            self.system.DestroyEntity(identity)
            self.arrows.pop(identity, None)

    def cleanup(self):
        for identity, context in list(self.arrows.items()):
            if not self.system.alive(identity):
                self.arrows.pop(identity, None)
            elif self.brain.ticks > context['expires'] and self.system.DestroyEntity(identity):
                self.arrows.pop(identity, None)
