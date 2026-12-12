# -*- coding: utf-8 -*-
"""伙伴状态机。状态只由这里的函数改写，其他代码只读。

两层状态，各自只有一个字段：
  form      形态：stored（公仔在玩家背包里）/ deployed（实体在世界里）
  behavior  行为：只在 deployed 时有值。follow 跟随 / wait 原地等候 / hand 牵手
另有 activity（工作、补给递物等临时活动），由各自的 feature 管理，不影响上面两层。

旧版的 waiting/following/hand_in_hand/offering/working/... 混在一个 state 字段里，
这里拆开后，不会再出现“state 是 following 但 movement 是 wait”这类不一致。
"""
from .errors import Refused

STORED = 'stored'
DEPLOYED = 'deployed'

FOLLOW = 'follow'
WAIT = 'wait'
HAND = 'hand'
BEHAVIORS = (FOLLOW, WAIT, HAND)

FORM_NAMES = {STORED: u'公仔在背包里', DEPLOYED: u'在你身边'}
BEHAVIOR_NAMES = {FOLLOW: u'跟随中', WAIT: u'原地等候', HAND: u'牵手中'}


def describe(record):
    if record['form'] == STORED:
        return FORM_NAMES[STORED]
    if record.get('entity') is None:
        return u'等你回来'
    return BEHAVIOR_NAMES.get(record.get('behavior'), FORM_NAMES[DEPLOYED])


def require_stored(record):
    if record['form'] != STORED:
        raise Refused(u'它已经在你身边啦。')


def require_deployed(record):
    if record['form'] != DEPLOYED:
        raise Refused(u'先把公仔放出来。')


def deploy(record, entity, position, dimension):
    require_stored(record)
    record['form'] = DEPLOYED
    record['behavior'] = FOLLOW
    record['entity'] = entity
    record['position'] = list(position)
    record['dimension'] = dimension


def store(record):
    require_deployed(record)
    record['form'] = STORED
    record['behavior'] = None
    record['activity'] = None
    record['entity'] = None


def set_behavior(record, behavior):
    require_deployed(record)
    if behavior not in BEHAVIORS:
        raise Refused(u'未知的行为。')
    record['behavior'] = behavior


def detach_entity(record):
    """实体暂时不在（玩家下线、换维度）：保持 deployed，等玩家回来再生成。"""
    record['entity'] = None


def attach_entity(record, entity, position, dimension):
    require_deployed(record)
    record['entity'] = entity
    record['position'] = list(position)
    record['dimension'] = dimension
