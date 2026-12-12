# -*- coding: utf-8 -*-
"""伙伴的行为执行器：寻路、跟随/等候/传送，以及按工作模式干活。

每 3 tick 对每个放出来的伙伴跑一次 update（规则照旧版 BP/companion/server.py update_partner）：
  0. 倒下了           -> 原地不动（救治见 health.py）
  1. 主人开着面板     -> 原地停下，暂停干活
  2. 等候（wait）     -> 原地停下，取消正在做的任务
  2.5 正在递东西       -> 走到主人跟前等主人接（补给“递到面前”）
  3. 有任务（job）     -> 执行任务：近战/射箭/举盾（work/combat.py）、采掘（work/mining.py）
  4. 按工作模式找活    -> 保护/主动攻击/狩猎找目标、散步、开凿、种田/剪羊毛（work/utility.py）
  5. 都没有           -> 跟随主人：1.8~2.8 格内停下，超过 5 格加速，超过 12 格持续 3 秒传送到身边

运行时状态（rt）只在内存里，不写盘：伙伴换了实体（收回、重新生成）就重来。
对记录的修改（工具磨损、产物进背包、扣箭、扣种子……）走 router.apply 事务，失败自动回滚。
寻路用引擎原生 MoveTo（实体 navigation.generic）。
TODO(render): 攻击/采掘/收割动作和手持物显示等渲染会话接（旧版用 action 编号驱动动画）。
"""
from __future__ import division
import math
import random
import traceback
import mod.server.extraServerApi as api
from ...common import states
from ...common.errors import Refused
from ..placement import PASSABLE
from ..work import rules as R
from ..work.combat import Combat
from ..work.mining import Mining
from ..work.utility import Utility
from .base import Feature

Factory = api.GetEngineCompFactory()
Enum = api.GetMinecraftEnum()

UPDATE_EVERY = 3
PATH_EVERY = 18           # 两次寻路请求的最小间隔
FOLLOW_STOP = 1.8         # 追上后停在这个距离内
FOLLOW_REST = 2.8         # 已经停下时，主人走出这个距离才再追
FOLLOW_FAST = 5           # 超过这个距离加速
TELEPORT_GAP = 12         # 超过这个距离……
TELEPORT_AFTER = 90       # ……持续这么久就传送到主人身边
DIMENSION_AFTER = 90      # 主人换维度后多久把伙伴带过去
MODE_EVERY = 30           # 两次找目标的间隔
INDEPENDENT = ('excavate', 'farm', 'shear')   # 自己干活、不跟着主人走的模式
COMBAT = ('protect', 'aggressive', 'hunt')


class BehaviorFeature(Feature):
    name = 'behavior'

    def __init__(self, system):
        Feature.__init__(self, system)
        self.runtime = {}      # 记录 id -> rt
        self.entities = {}     # 实体 id -> 记录 id（寻路回调用）
        self.borrowing = False  # 采掘时工具借到主人手上，补给模块别把它当成“工具坏了”
        self.combat = Combat(self)
        self.mining = Mining(self)
        self.utility = Utility(self)

    # ---- 常用工具 ----
    @property
    def ticks(self):
        return self.system.ticks

    @property
    def placement(self):
        return self.system.feature('companion').placement

    @property
    def info(self):
        return self.system.feature('inventory').info

    @property
    def work(self):
        return self.system.feature('work')

    def pos(self, entity):
        return Factory.CreatePos(entity).GetFootPos() if entity else None

    def dim(self, entity):
        return Factory.CreateDimension(entity).GetEntityDimensionId()

    def safe(self, point, dimension, headroom=2):
        return self.placement.safe(point, dimension, headroom)

    def near_spot(self, player):
        return self.placement.near_spot(player)

    def block(self, point, dimension):
        return Factory.CreateBlockInfo(self.system.level).GetBlockNew(tuple(point), dimension)

    def ray(self, dimension, start, end, entities=False):
        length = R.distance(start, end)
        if length < .01:
            return []
        direction = tuple((end[i] - start[i]) / length for i in range(3))
        kind = Enum.RayFilterType.BothEntitiesAndBlock if entities else Enum.RayFilterType.OnlyBlocks
        return api.getEntitiesOrBlockFromRay(dimension, tuple(start), direction, int(math.ceil(length)), True, kind) or []

    def clear(self, dimension, start, end, block=None):
        """start 到 end 之间没有方块挡着；block 是目标方块本身，不算遮挡。"""
        length = R.distance(start, end)
        for hit in self.ray(dimension, start, end):
            name = hit.get('identifier')
            if name in PASSABLE or name in R.WATER:
                continue
            if block is not None and tuple(hit.get('pos', ())) == tuple(block):
                continue
            if R.distance(start, hit.get('hitPos', end)) < length - .08:
                return False
        return True

    def grounded(self, point, dimension):
        comp = Factory.CreateBlockInfo(self.system.level)
        for dx, dz in ((0, 0), (-.19, -.19), (-.19, .19), (.19, -.19), (.19, .19)):
            x, z = point[0] + dx, point[2] + dz
            cell = (int(math.floor(x)), int(math.floor(point[1] - .04)), int(math.floor(z)))
            box = comp.GetBlockCollision(cell, dimension) or {}
            low, high = box.get('min'), box.get('max')
            if (low and high and high[1] > low[1] and abs(high[1] - point[1]) < .08 and
                    low[0] <= x <= high[0] and low[2] <= z <= high[2]):
                return True
        return False

    def wet(self, point, dimension):
        return bool(point) and (self.block((point[0], point[1] + .2, point[2]), dimension) or {}).get('name') in R.WATER

    def turn(self, entity, point):
        pos = self.pos(entity)
        dx, dz = point[0] - pos[0], point[2] - pos[2]
        Factory.CreateRot(entity).SetRot((0, -math.degrees(math.atan2(dx, dz))))

    def apply(self, player, fn):
        """修改记录（事务）。失败抛 Refused，记录和世界都回滚。"""
        self.system.router.apply(player, fn)

    def record(self, record_id):
        return self.system.store.records.get(record_id)

    # ---- 运行时状态 ----
    def rt_for(self, record):
        rt = self.runtime.get(record['id'])
        if rt is None or rt.get('entity') != record['entity']:
            if rt is not None:
                self.entities.pop(rt.get('entity'), None)
            rt = {'entity': record['entity'], 'last_path': -999, 'blocked': {}}
            self.runtime[record['id']] = rt
            self.entities[record['entity']] = record['id']
        return rt

    def reset(self, record_id):
        """换模式、换装备、收回时调用：丢掉任务和目标，下一轮重新开始。"""
        rt = self.runtime.pop(record_id, None)
        if rt and rt.get('entity'):
            self.entities.pop(rt['entity'], None)
            if self.system.alive(rt['entity']):
                self.stop(rt, rt['entity'])

    def blocked(self, rt, key):
        return rt['blocked'].get(key, 0) > self.ticks

    def defer(self, rt, key, duration=R.TARGET_RETRY):
        blocked = dict((k, v) for k, v in rt['blocked'].items() if v > self.ticks)
        if key not in blocked and len(blocked) >= 32:
            blocked.pop(min(blocked, key=blocked.get))
        blocked[key] = self.ticks + duration
        rt['blocked'] = blocked

    # ---- 移动 ----
    def move(self, rt, entity, target, speed=1.0, iterations=200):
        if not target or self.ticks - rt['last_path'] < PATH_EVERY:
            return
        rt['last_path'] = self.ticks
        rt['holding'] = False
        Factory.CreateMoveTo(entity).SetMoveSetting(tuple(target), speed, iterations, self.path_done)

    def stop(self, rt, entity):
        pos = self.pos(entity)
        if pos is None:
            return
        rt['last_path'] = -999
        Factory.CreateMoveTo(entity).SetMoveSetting(tuple(pos), .01, 16, self.path_done)
        motion = Factory.CreateActorMotion(entity).GetMotion() or (0, 0, 0)
        Factory.CreateActorMotion(entity).SetMotion((0, motion[1], 0))

    def hold(self, rt, entity):
        """原地停下；已经停着就不重复下命令。"""
        if not rt.get('holding'):
            self.stop(rt, entity)
            rt['holding'] = True

    def path_done(self, entity, result):
        rt = self.runtime.get(self.entities.get(entity))
        if rt is not None:
            rt['path_result'] = result
            rt['path_at'] = self.ticks

    # ---- 任务 ----
    def cancel(self, rt, entity=None, message=None):
        job = rt.pop('job', None)
        if job and entity and self.system.alive(entity):
            self.stop(rt, entity)
        if message and job and job.get('player') and not job.get('automatic'):
            self.system.notify(job['player'], message)

    def finish(self, rt, job, message, entity=None):
        """这次目标做不成（跑了、够不着）：换下一个目标，模式不变。"""
        self.cancel(rt, entity)
        rt['status'] = message
        rt['mode_next'] = self.ticks + 15
        key = job.get('key')
        if key is not None:
            self.defer(rt, key)

    def fail(self, player, record, message):
        """模式做不下去了（工具坏了、没权限）：回到跟随；自己干活的模式改成原地等候。"""
        mode = self.work.mode(record)
        independent = mode in INDEPENDENT

        def change(tx):
            tx.record['work'] = {'mode': 'follow'}
            if independent and tx.record['form'] == states.DEPLOYED:
                states.set_behavior(tx.record, states.WAIT)
        try:
            self.apply(player, change)
        except Refused:
            pass
        self.reset(record['id'])
        self.system.notify(player, message + (u' 已停下等你。' if independent else u' 已改回跟随。'))

    # ---- 主循环 ----
    def tick(self, ticks):
        if ticks % UPDATE_EVERY:
            return
        self.combat.cleanup()
        for record in list(self.system.store.records.values()):
            entity = record.get('entity')
            if record['form'] != states.DEPLOYED or not entity or not self.system.alive(entity):
                continue
            player = self.system.player_of(record['owner'])
            if not player or not self.system.alive(player):
                continue
            try:
                self.update(player, record)
            except Exception:
                traceback.print_exc()
                self.reset(record['id'])

    def update(self, player, record):
        rt = self.rt_for(record)
        entity = record['entity']
        owner, pos = self.pos(player), self.pos(entity)
        if owner is None or pos is None:
            return
        if self.dim(entity) != self.dim(player):
            self.cancel(rt)
            self.follow_dimension(player, record, rt)
            return
        rt.pop('away_since', None)
        if record.get('fallen'):
            self.cancel(rt)
            self.hold(rt, entity)
            return
        if self.system.feature('panel').is_open(player):
            self.hold(rt, entity)
            rt['status'] = u'查看面板中，关掉面板后继续'
            return
        if record.get('behavior') == states.WAIT:
            self.cancel(rt, entity)
            self.hold(rt, entity)
            return
        if self.system.feature('supply').offering(player):
            self.cancel(rt, entity)
            self.offer(player, rt, entity, pos, owner)
            return
        mode = self.work.mode(record)
        job = rt.get('job')
        if job:
            self.run_job(player, record, rt, job)
            return
        if self.run_mode(player, record, rt, mode, pos, owner):
            return
        if mode in INDEPENDENT:
            self.hold(rt, entity)
            return
        self.follow(player, record, rt, pos, owner)

    def run_job(self, player, record, rt, job):
        entity = record['entity']
        try:
            if self.ticks - job['started'] > R.JOB_TIMEOUT:
                self.finish(rt, job, u'这个目标太久没完成，换一个。', entity)
                return
            if job['kind'] == 'mine':
                self.mining.tick_job(player, record, rt, job)
            else:
                self.combat.tick_job(player, record, rt, job)
        except Refused as error:
            self.cancel(rt, entity)
            self.fail(player, record, error.message)

    def run_mode(self, player, record, rt, mode, pos, owner):
        """按工作模式找活。返回 True 表示这一轮已经安排了动作，不再跟随。"""
        if mode == 'follow':
            return False
        if mode not in INDEPENDENT and R.distance(pos, owner) > R.WORK_LEASH - 2:
            rt['status'] = u'正在跟上主人'
            return False
        if mode == 'stroll':
            return self.stroll(player, record, rt, owner)
        if mode in ('farm', 'shear'):
            problem = self.forbidden(player, mode)
            if problem:
                self.fail(player, record, problem)
                return False
            return self.utility.tick(player, record, rt, mode)
        if self.ticks < rt.get('mode_next', 0):
            return mode == 'excavate'
        rt['mode_next'] = self.ticks + MODE_EVERY
        problem = self.work.problem(record, mode) or self.forbidden(player, mode)
        if problem:
            self.fail(player, record, problem)
            return False
        try:
            if mode == 'excavate':
                return self.mining.tick_mode(player, record, rt)
            return self.combat.tick_mode(player, record, rt, mode)
        except Refused as error:
            self.fail(player, record, error.message)
            return False

    def forbidden(self, player, mode):
        """主人没有挖掘/攻击权限，或不是生存/创造模式时不能干活（照旧版 Work.allowed）。"""
        abilities = Factory.CreatePlayer(player).GetPlayerAbilities() or {}
        key = 'attackmobs' if mode in COMBAT else 'mine'
        if not abilities.get(key, False):
            return u'你现在没有%s的权限。' % (u'攻击生物' if mode in COMBAT else u'破坏方块')
        if Factory.CreateGame(self.system.level).GetPlayerGameType(player) not in (0, 1):
            return u'当前游戏模式下不能让它干活。'
        return u''

    # ---- 跟随 / 散步 / 换维度 ----
    def follow(self, player, record, rt, pos, owner):
        entity = record['entity']
        dimension = self.dim(player)
        gap = R.distance(owner, pos)
        if gap > TELEPORT_GAP:
            if rt.get('far_since') is None:
                rt['far_since'] = self.ticks
            elif self.ticks - rt['far_since'] >= TELEPORT_AFTER:
                target = self.near_spot(player)
                if target:
                    Factory.CreatePos(entity).SetFootPos(tuple(target))
                    rt['far_since'] = None
                    self.stop(rt, entity)
                    return
        else:
            rt['far_since'] = None
        chasing = rt.get('chasing', False)
        if (abs(owner[1] - pos[1]) < .6 and (gap <= FOLLOW_STOP or (not chasing and gap <= FOLLOW_REST)) and
                self.grounded(pos, dimension)):
            if chasing or not rt.get('resting'):
                self.stop(rt, entity)
            rt['chasing'] = False
            rt['resting'] = True
            return
        rt['chasing'] = True
        rt['resting'] = False
        rt['holding'] = False
        # 追主人和伙伴连线上离主人 1.5 格的点，不追视线方向（不会绕到主人身后转圈）
        flat = max(.01, math.hypot(pos[0] - owner[0], pos[2] - owner[2]))
        point = (owner[0] + (pos[0] - owner[0]) * 1.5 / flat, owner[1], owner[2] + (pos[2] - owner[2]) * 1.5 / flat)
        target = self.safe(point, dimension) or self.near_spot(player) or owner
        self.move(rt, entity, target, 1.6 if gap > FOLLOW_FAST else 1.0)

    def offer(self, player, rt, entity, pos, owner):
        """递东西：走到主人跟前，停下面朝主人。"""
        if R.distance(pos, owner) > FOLLOW_STOP:
            self.move(rt, entity, self.near_spot(player) or owner, 1.2)
            return
        self.hold(rt, entity)
        self.turn(entity, owner)

    def stroll(self, player, record, rt, owner):
        entity = record['entity']
        pos = self.pos(entity)
        target = rt.get('wander')
        if target and R.distance(pos, target) > .5 and self.ticks < rt.get('wander_until', 0):
            self.move(rt, entity, target, .7)
            return True
        self.hold(rt, entity)
        if self.ticks >= rt.get('mode_next', 0):
            rt['mode_next'] = self.ticks + random.randint(90, 150)
            rt['wander_until'] = self.ticks + 120
            angle = random.uniform(0, math.pi * 2)
            radius = random.uniform(2, 4)
            point = (owner[0] + math.cos(angle) * radius, owner[1], owner[2] + math.sin(angle) * radius)
            rt['wander'] = self.safe(point, self.dim(player))
        rt['status'] = u'在主人身边散步'
        return True

    def follow_dimension(self, player, record, rt):
        """主人去了别的维度：跟随类的伙伴过一会儿被带过去（等候和自己干活的留在原地）。"""
        if record.get('behavior') == states.WAIT or self.work.mode(record) in INDEPENDENT:
            return
        if rt.get('away_since') is None:
            rt['away_since'] = self.ticks
        elif self.ticks - rt['away_since'] >= DIMENSION_AFTER:
            rt['away_since'] = None
            self.system.run_quietly(player, 'settings.rescue')

    # ---- 引擎事件（server/system.py 转过来） ----
    def on_damage(self, args):
        self.combat.on_damage(args)
        self.system.feature('health').on_damage(args)

    def on_projectile_hit(self, args):
        self.combat.on_projectile_hit(args)

    def on_entity_added(self, args):
        self.mining.on_entity_added(args)

    def player_left(self, player, record):
        if record:
            self.reset(record['id'])
