# -*- coding: utf-8 -*-
"""伙伴本体：放出、收回、跟随/等候，以及玩家下线和重进时实体的生成与回收。

留空的位置（以后逐个重做时接上）：
  - 寻路和跟随移动：tick 里的 TODO(navigation)
  - 牵手：states.HAND 已预留，操作未登记
  - 放出/收回特效、音效、动作：TODO(presentation)，等模型和动画定下来再接
"""
import mod.server.extraServerApi as api
from ...common import config, states, timing
from ...common.errors import Refused
from ...common.util import native
from ..placement import Placement
from .base import Feature

Factory = api.GetEngineCompFactory()


class CompanionFeature(Feature):
    name = 'companion'

    def register(self, router):
        router.register('companion.deploy', self.deploy)
        router.register('companion.recall', self.recall)
        router.register('companion.follow', self.follow)
        router.register('companion.wait', self.wait)
        # 只供服务端内部调用
        router.register('companion.detach', self.detach)
        router.register('companion.respawn', self.respawn)

    # ---- 世界查询（落点规则在 server/placement.py） ----
    @property
    def placement(self):
        if getattr(self, '_placement', None) is None:
            self._placement = Placement(self.system.level)
        return self._placement

    def foot(self, entity):
        return self.placement.foot(entity)

    def dimension(self, entity):
        return self.placement.dimension(entity)

    # ---- 实体生成/回收（都登记了撤销动作） ----
    def spawn(self, tx, position, dimension):
        record = tx.record
        yaw = self.placement.facing_yaw(tx.player, position)
        entity = self.system.CreateEngineEntityByTypeStr(config.ENTITY, tuple(position), (0, yaw), dimension)
        if not entity:
            raise Refused(u'这里暂时站不下，换个位置再试。')
        tx.undo(lambda: self.system.DestroyEntity(entity))
        if not Factory.CreateExtraData(entity).SetExtraData(config.KEY_ENTITY_ID, native(record['id'])):
            raise Refused(u'伙伴暂时无法保存，请重试。')
        Factory.CreateName(entity).SetName(native(record.get('name') or config.DEFAULT_NAME))
        return entity

    def despawn(self, record):
        entity = record.get('entity')
        if entity:
            self.system.DestroyEntity(entity)

    # ---- 操作 ----
    def deploy(self, tx, params):
        """params: block=(x,y,z) 被点击的方块（对地面上表面使用公仔时由服务端填）；
        不给就在玩家身边找安全落点（面板里的“放出”）。slot: 手上空白公仔所在格。"""
        record = tx.record
        states.require_stored(record)
        doll = self.system.feature('doll')
        slot = doll.find_slot(tx.player, record)
        if slot is None and doll.is_spare(tx.player, params.get('slot')):
            slot = params.get('slot')  # 手上是空白/旧版公仔：用它放出
        if slot is None:
            raise Refused(u'背包里没找到这只伙伴的公仔。')
        dimension = self.dimension(tx.player)
        block = params.get('block')
        if block is not None:
            position = self.placement.ground_spot(tx.player, block)
        else:
            position = self.placement.near_spot(tx.player)
            if position is None:
                raise Refused(u'找一块平坦安全的地面，再放出来吧。')
        doll.take(tx, slot)
        entity = self.spawn(tx, position, dimension)
        states.deploy(record, entity, position, dimension)
        # TODO(presentation): 放出动作和特效

    def recall(self, tx, params):
        record = tx.record
        states.require_deployed(record)
        self.system.feature('doll').give(tx)  # 背包满会在销毁实体之前就拒绝
        entity = record.get('entity')
        states.store(record)
        if entity:
            tx.after(lambda: self.system.DestroyEntity(entity))
        # TODO(presentation): 收回动作和特效

    def follow(self, tx, params):
        states.set_behavior(tx.record, states.FOLLOW)

    def wait(self, tx, params):
        states.set_behavior(tx.record, states.WAIT)

    def detach(self, tx, params):
        """玩家离开：实体回收，记录保持 deployed，等玩家回来再生成。"""
        record = tx.record
        if record['form'] == states.DEPLOYED and record.get('entity'):
            entity = record['entity']
            position = self.foot(entity)
            if position:
                record['position'] = list(position)
            states.detach_entity(record)
            tx.after(lambda: self.system.DestroyEntity(entity))

    def respawn(self, tx, params):
        record = tx.record
        if record['form'] != states.DEPLOYED or record.get('entity'):
            return
        dimension = self.dimension(tx.player)
        # 主人身边没有安全落点时仍要把伙伴带回来：放在主人脚下
        position = self.placement.near_spot(tx.player) or self.foot(tx.player)
        entity = self.spawn(tx, position, dimension)
        states.attach_entity(record, entity, position, dimension)

    # ---- 生命周期 ----
    def player_ready(self, player, record):
        if record['form'] == states.DEPLOYED and not record.get('entity'):
            self.system.run_quietly(player, 'companion.respawn')

    def player_left(self, player, record):
        self.system.run_quietly(player, 'companion.detach')

    def tick(self, ticks):
        if ticks % timing.ENTITY_CHECK_EVERY:
            return
        for record in list(self.system.store.records.values()):
            entity = record.get('entity')
            if entity and not self.system.alive(entity):
                # 实体意外消失（被杀、被清理）。TODO(fallen): 倒下/救治流程
                player = self.system.player_of(record['owner'])
                if player:
                    self.system.run_quietly(player, 'companion.detach')
                    self.system.run_quietly(player, 'companion.respawn')
            # TODO(navigation): behavior == FOLLOW 时跟随主人；WAIT 时原地不动

    def view(self, record):
        return {'entity': record.get('entity') is not None}
