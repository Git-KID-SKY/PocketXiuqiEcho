# -*- coding: utf-8 -*-
"""伙伴记录的数据结构。新增字段在 new_record 里给默认值，并在 normalize 里补齐。"""
import uuid
from ..common import config, states


def new_record(owner):
    return {
        'schema': config.SCHEMA,
        'id': uuid.uuid4().hex,
        'owner': owner,
        'name': config.DEFAULT_NAME,
        'revision': 0,
        'recent_ops': [],
        # 状态机（只由 common/states.py 改写）
        'form': states.STORED,
        'behavior': None,
        'activity': None,
        # 世界中的位置；form 为 deployed 但 entity 为 None 表示“等玩家回来再生成”
        'entity': None,
        'position': None,
        'dimension': None,
        'doll_issued': False,
        # 以下由各 feature 自己维护，框架只保证字段存在
        'inventory': [None] * config.INVENTORY_SIZE,
        'equipment': {'main': None, 'off': None, 'head': None, 'chest': None, 'legs': None, 'feet': None},
        'appearance': {'skin': 0, 'outfit': {}},  # 外观（server/features/appearance.py）
        'settings': {},
        'work': {'mode': 'follow'},  # 工作模式（server/features/work.py）
        'supply': {},  # 补给设置（server/features/supply.py，缺的键用 DEFAULTS 补）
        'health': 20,  # 血量和倒下（server/features/health.py）
        'fallen': False,
    }


def normalize(record):
    """读档后补齐缺失字段，旧版本记录升到当前 schema。"""
    defaults = new_record(record.get('owner'))
    for key, value in defaults.items():
        if key not in record:
            record[key] = value
    record['schema'] = config.SCHEMA
    return record


def doll_item(record):
    return {
        'newItemName': config.ITEM_DOLL,
        'newAuxValue': 0,
        'count': 1,
        'extraId': config.DOLL_TAG + record['id'],
        'customTips': record.get('name') or config.DEFAULT_NAME,
    }


def doll_id(item):
    """从公仔物品上读出伙伴 id；不是本模组的公仔返回 None。"""
    extra = (item or {}).get('extraId') or ''
    if extra.startswith(config.DOLL_TAG):
        return extra[len(config.DOLL_TAG):]
    return None
