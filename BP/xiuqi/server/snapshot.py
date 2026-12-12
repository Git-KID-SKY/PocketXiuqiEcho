# -*- coding: utf-8 -*-
"""服务端发给客户端的视图数据。UI 只读这里给的字段，不再从中文提示里反推状态。

结构：
  {
    'id', 'name', 'revision',
    'form', 'behavior', 'activity', 'status',   # status 是给玩家看的状态文字
    'actions': {动作名: 是否可用},                # 按钮是否可点，由服务端判定
    'sections': {feature 名: feature.view(record) 的返回值},
  }
"""
from ..common import states


def build(system, record):
    deployed = record['form'] == states.DEPLOYED
    actions = {
        'deploy': not deployed,
        'recall': deployed,
        'follow': deployed and record.get('behavior') != states.FOLLOW,
        'wait': deployed and record.get('behavior') != states.WAIT,
    }
    sections = {}
    for feature in system.features:
        view = feature.view(record)
        if view is not None:
            sections[feature.name] = view
    return {
        'id': record['id'],
        'name': record.get('name'),
        'revision': record['revision'],
        'form': record['form'],
        'behavior': record.get('behavior'),
        'activity': record.get('activity'),
        'status': states.describe(record),
        'actions': actions,
        'sections': sections,
    }
