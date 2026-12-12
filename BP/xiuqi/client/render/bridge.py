# -*- coding: utf-8 -*-
"""渲染桥：玩法数据 -> 模型/动画。

以后所有 query.mod.* 的写入、外观切换、饰品挂载、手持姿态都只在这里做，
玩法代码只调用这里的方法，不直接碰 molang 或渲染组件。

模型：原生方块模型（RP/models/entity/xq/），两套外观共用一套骨骼 xq_*：
  外观 0 = 默认公仔（xq_s0），外观 1 = 修齐（xq_s1），由 q.mod.ec_appearance 选。
  伙伴实体用 geometry.echo.xq.s*，手持/背包挂件用 geometry.echo.xq_held.s*，
  渲染控制器都是 controller.render.echo.xq，显示条件 q.mod.ec_active > 0.5。
  挂件读的是持有玩家身上的变量，所以玩家和伙伴实体都要注册。

阶段一（当前）：静态模型 + 外观切换；手持姿态沿用旧动画数值（已改成新骨骼名）。
TODO(render): 动画相位、眨眼、手持/背着/抱着切换、KID 检测、饰品、装备。

接口：
  ui_ready()                UiInitFinished（含切维度）后调用，重新注册本地玩家和已知实体
  apply_snapshot(view)      服务端数据变化时调用，用来同步外观、行为等
  tick()                    每个客户端 tick 调用，用来推动画相位等
  player_added(player)      玩家进入视野（手持公仔的挂件读的是玩家身上的变量）
  entity_added(entity)      伙伴实体进入视野
  entity_removed(entity)    伙伴实体离开视野
"""
import mod.client.extraClientApi as api

Factory = api.GetEngineCompFactory()

SKINS = 2  # 外观数量，和渲染控制器里的数组一致

# 新资源（xq 模型/动画、挂件脚本、KID 联动动画）里读到的全部 q.mod.ec_* 变量及默认值
FIRST_PERSON = {'body_position': (0.0, -4.0, 0.0), 'body_rotation': (-10.0, 230.0, 7.0),
                'position': (3.0, 19.0, 4.0), 'rotation': (66.0, 60.0, -60.0), 'scale': 0.64}


def _defaults():
    values = dict((name, 0.0) for name in (
        'appearance blink blink_time fall hand held_motion held_phase hug inspect inspect_time '
        'kid_loaded land phase walk worn').split())
    values.update({'active': 1.0, 'carry_scale': 1.0})
    for axis, value in zip('xyz', FIRST_PERSON['position']):
        values['fp_' + axis] = value
    for axis, value in zip('xyz', FIRST_PERSON['rotation']):
        values['fp_r' + axis] = value
    for axis, value in zip('xyz', FIRST_PERSON['body_position']):
        values['fp_body_' + axis] = value
    for axis, value in zip('xyz', FIRST_PERSON['body_rotation']):
        values['fp_body_r' + axis] = value
    values['fp_scale'] = FIRST_PERSON['scale']
    return dict((name, float(value)) for name, value in values.items())


DEFAULTS = _defaults()


def skin_of(view):
    """snapshot 里的外观编号；服务端还没给时用 0。"""
    sections = (view or {}).get('sections') or {}
    appearance = sections.get('appearance') or {}
    try:
        skin = int(appearance.get('skin', 0))
    except (TypeError, ValueError):
        skin = 0
    return skin if 0 <= skin < SKINS else 0


class RenderBridge(object):
    def __init__(self, system):
        self.system = system
        self.entities = set()
        self.registered = set()
        self.skin = 0

    # ---- molang ----
    def _set(self, entity, key, value):
        query = Factory.CreateQueryVariable(entity)
        query.Set('query.mod.ec_' + key, float(value))

    def _register(self, entity):
        """Register 不会覆盖已存在的值，所以再 Set 一遍，保证重载渲染后也是默认值。"""
        if not entity:
            return
        query = Factory.CreateQueryVariable(entity)
        for key, value in DEFAULTS.items():
            name = 'query.mod.ec_' + key
            query.Register(name, value)
            query.Set(name, value)
        self.registered.add(entity)
        if self._is_ours(entity):
            self._set(entity, 'appearance', self.skin)

    def _is_ours(self, entity):
        """本地玩家和伙伴实体用 snapshot 的外观；其他玩家先用默认外观。
        TODO(render): snapshot 里没有伙伴实体 id，多人时别人的伙伴也会用本地外观。"""
        return entity == self.system.player or entity in self.entities

    # ---- 接口 ----
    def ui_ready(self):
        self.registered.clear()
        self._register(self.system.player)
        for entity in self.entities:
            self._register(entity)

    def apply_snapshot(self, view):
        skin = skin_of(view)
        if skin == self.skin:
            return
        self.skin = skin
        for entity in [self.system.player] + list(self.entities):
            if entity in self.registered:
                self._set(entity, 'appearance', skin)

    def tick(self):
        pass  # TODO(render): 动画相位、眨眼、手持姿态

    def player_added(self, player):
        if player not in self.registered:
            self._register(player)

    def entity_added(self, entity):
        self.entities.add(entity)
        self._register(entity)

    def entity_removed(self, entity):
        self.entities.discard(entity)
        self.registered.discard(entity)
