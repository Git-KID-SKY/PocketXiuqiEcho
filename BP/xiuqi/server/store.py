# -*- coding: utf-8 -*-
"""伙伴记录的读写。记录以 JSON 存在世界 ExtraData 里，另有一个索引列出全部 id。

当前每个玩家只有一只伙伴（开局公仔）。以后要支持多只时，只需要改 for_owner。
"""
import json
import uuid
import mod.server.extraServerApi as api
from ..common import config
from ..common.errors import Refused
from ..common.util import native, string_types
from . import record as records

Factory = api.GetEngineCompFactory()


class RecordStore(object):
    def __init__(self, level):
        self.world = Factory.CreateExtraData(level)
        self.records = {}
        self.owners = {}  # playerId -> 持久身份
        index = self.world.GetExtraData(config.KEY_INDEX) or []
        for cid in index:
            value = self.world.GetExtraData(native(config.KEY_RECORD + cid))
            if isinstance(value, string_types):
                value = json.loads(value)
            if value:
                self.records[value['id']] = records.normalize(value)

    # ---- 身份 ----
    def owner(self, player):
        """玩家的持久身份：玩家实体 id 每次进世界都会变，所以另存一个 token 在玩家身上。"""
        if player not in self.owners:
            comp = Factory.CreateExtraData(player)
            token = comp.GetExtraData(config.KEY_OWNER)
            if not token:
                token = uuid.uuid4().hex
                if not comp.SetExtraData(config.KEY_OWNER, token):
                    raise Refused(u'正在准备伙伴资料，请稍后再试。')
            self.owners[player] = token
        return self.owners[player]

    def forget_player(self, player):
        self.owners.pop(player, None)

    # ---- 查询 ----
    def get(self, cid):
        return self.records.get(cid)

    def for_owner(self, owner):
        for value in self.records.values():
            if value['owner'] == owner:
                return value
        return None

    def for_player(self, player):
        return self.for_owner(self.owner(player))

    def for_entity(self, entity):
        for value in self.records.values():
            if value.get('entity') == entity:
                return value
        return None

    # ---- 写入 ----
    def save(self, value):
        """写盘成功后才更新内存。失败抛 Refused，调用方的事务会整体回滚。"""
        cid = value['id']
        data = json.dumps(value, ensure_ascii=True)
        if not self.world.SetExtraData(native(config.KEY_RECORD + cid), data):
            raise Refused(u'伙伴资料保存失败，请稍后再试。')
        if cid not in self.records:
            index = list(self.records.keys()) + [cid]
            if not self.world.SetExtraData(config.KEY_INDEX, native(index)):
                raise Refused(u'伙伴资料保存失败，请稍后再试。')
        self.records[cid] = value
        self.world.SaveExtraData()
