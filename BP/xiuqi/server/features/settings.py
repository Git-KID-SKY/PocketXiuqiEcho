# -*- coding: utf-8 -*-
"""伙伴设置：手持与动画、自己吃东西回血、对话气泡，以及“召回身边”和“恢复默认”。

设置存在 record['settings']（缺的键用 DEFAULTS 补），面板和网易原生“模组设置”菜单共用 settings.set。
大部分设置现在只存数据：
  TODO(render): carry_scale / fall_reaction / inspect_animation / random_carry / particles 由渲染桥读取
  auto_eat 由 server/features/health.py 读取（已生效）
  TODO(speech): speech_* 等对话气泡移植后读取
"""
import mod.server.extraServerApi as api
from ...common import states
from ...common.options import TOGGLES, NUMBERS, DEFAULTS, NUMBER_RANGES
from ...common.errors import Refused
from .base import Feature

Factory = api.GetEngineCompFactory()


def settings(record):
    value = dict(DEFAULTS)
    value.update(dict((k, v) for k, v in (record.get('settings') or {}).items() if k in DEFAULTS))
    return value


def _is_int(value):
    return isinstance(value, int) and not isinstance(value, bool)


class SettingsFeature(Feature):
    name = 'settings'

    def register(self, router):
        router.register('settings.set', self.set_option)
        router.register('settings.reset', self.reset)
        router.register('settings.rescue', self.rescue)

    def set_option(self, tx, params):
        key, value = params.get('key'), params.get('value')
        current = tx.record.setdefault('settings', {})
        if key in dict(TOGGLES) and isinstance(value, bool):
            current[key] = value
        elif key in NUMBER_RANGES and _is_int(value):
            low, high, step = NUMBER_RANGES[key]
            value = max(low, min(high, value))
            current[key] = low + int(round(float(value - low) / step)) * step
        else:
            raise Refused(u'无效的设置。')

    def reset(self, tx, params):
        current = tx.record.setdefault('settings', {})
        if all(current.get(key, value) == value for key, value in DEFAULTS.items()):
            raise Refused(u'已经是默认设置了。')
        for key in DEFAULTS:
            current.pop(key, None)
        tx.after(lambda: self.system.notify(tx.player, u'设置已恢复默认。'))

    def rescue(self, tx, params):
        """召回身边：伙伴卡住、走丢、实体丢失时，把它放到主人身边（换维度或实体没了就重新生成）。"""
        record = tx.record
        states.require_deployed(record)
        companion = self.system.feature('companion')
        dimension = companion.dimension(tx.player)
        position = companion.placement.near_spot(tx.player) or companion.foot(tx.player)
        if not position:
            raise Refused(u'找不到你的位置，稍后再试。')
        entity = record.get('entity')
        alive = bool(entity) and self.system.alive(entity)
        if alive and companion.dimension(entity) == dimension:
            comp = Factory.CreatePos(entity)
            old = comp.GetFootPos()
            if not comp.SetFootPos(tuple(position)):
                raise Refused(u'没能把它带过来，换个地方再试。')
            if old:
                tx.undo(lambda: comp.SetFootPos(tuple(old)))
            states.attach_entity(record, entity, position, dimension)
        else:
            if alive:
                tx.after(lambda: self.system.DestroyEntity(entity))
            states.detach_entity(record)
            fresh = companion.spawn(tx, position, dimension)
            states.attach_entity(record, fresh, position, dimension)
        tx.after(lambda: self.system.notify(tx.player, u'小修齐回到你身边了。'))

    def view(self, record):
        value = settings(record)
        return {
            'ready': True,
            'values': value,
            'toggles': [{'key': key, 'label': label, 'on': bool(value[key])} for key, label in TOGGLES],
            'numbers': [{'key': key, 'label': label, 'value': value[key], 'min': low, 'max': high, 'step': step,
                         'text': u'%s：%s' % (label, fmt % value[key])}
                        for key, label, low, high, step, fmt in NUMBERS],
            'can_rescue': record['form'] == states.DEPLOYED,
            'is_default': all(value[key] == default for key, default in DEFAULTS.items()),
        }
