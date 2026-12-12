# -*- coding: utf-8 -*-
"""服务端系统：只做事件接线和分发，不写玩法逻辑。玩法都在 features/ 里。"""
import traceback
import mod.server.extraServerApi as api
from ..common import config, events, states
from ..common.errors import Refused
from ..common.util import item_name
from .store import RecordStore
from .router import Router
from . import snapshot
from . import record as records
from .features import FEATURES

Base = api.GetServerSystemCls()
Factory = api.GetEngineCompFactory()


class XiuqiServer(Base):
    def __init__(self, namespace, name):
        Base.__init__(self, namespace, name)
        self.level = api.GetLevelId()
        self.ticks = 0
        self.players = set()  # 已握手的玩家
        self.store = RecordStore(self.level)
        self.router = Router(self)
        self.features = [cls(self) for cls in FEATURES]
        self._by_name = dict((f.name, f) for f in self.features)
        for feature in self.features:
            feature.register(self.router)
        self._listen()

    def _listen(self):
        engine = (api.GetEngineNamespace(), api.GetEngineSystemName())
        self._events = [
            (engine, 'OnScriptTickServer', self.on_tick),
            (engine, 'DelServerPlayerEvent', self.on_player_left),
            (engine, 'ServerItemUseOnEvent', self.on_item_use_on),
            (engine, 'PlayerDoInteractServerEvent', self.on_interact),
            (engine, 'ItemDurabilityChangedServerEvent', self.on_durability),
            (engine, 'EntityPlaceBlockAfterServerEvent', self.on_block_placed),
            (engine, 'DamageEvent', self.on_damage),
            (engine, 'ProjectileDoHitEffectEvent', self.on_projectile_hit),
            (engine, 'AddEntityServerEvent', self.on_entity_added),
            ((config.NAMESPACE, config.CLIENT), events.HELLO, self.on_hello),
            ((config.NAMESPACE, config.CLIENT), events.REQUEST, self.on_request),
        ]
        for (namespace, system), event, handler in self._events:
            if getattr(handler, '__self__', None) is not self:
                raise TypeError('event handler must be a method of this system: ' + event)
            self.ListenForEvent(namespace, system, event, self, handler)

    # 网易事件分发按方法名在注册对象（本系统）上查找回调，所以回调必须是本类的方法。
    def on_request(self, args):
        self.router.on_request(args)

    def Destroy(self):
        for (namespace, system), event, handler in self._events:
            self.UnListenForEvent(namespace, system, event, self, handler)

    # ---- 给 feature 用的工具 ----
    def feature(self, name):
        return self._by_name[name]

    def alive(self, entity):
        return bool(Factory.CreateGame(self.level).IsEntityAlive(entity))

    def player_of(self, owner):
        for player, token in self.store.owners.items():
            if token == owner and player in self.players:
                return player
        return None

    def notify(self, player, text):
        self.NotifyToClient(player, events.NOTICE, {'message': text})

    def send_snapshot(self, player, record):
        self.NotifyToClient(player, events.SNAPSHOT, snapshot.build(self, record))

    def publish(self, record):
        """记录变化后推给在线的主人。"""
        player = self.player_of(record['owner'])
        if player:
            self.send_snapshot(player, record)

    def run_quietly(self, player, action, params=None):
        """服务端内部操作：失败只提示玩家，不抛出。"""
        try:
            self.router.run(player, action, params or {})
        except Refused as error:
            self.notify(player, error.message)
        except Exception:
            traceback.print_exc()

    # ---- 引擎事件 ----
    def on_tick(self):
        self.ticks += 1
        for feature in self.features:
            try:
                feature.tick(self.ticks)
            except Exception:
                traceback.print_exc()

    def on_hello(self, args):
        player = args.get('__id__')
        try:
            owner = self.store.owner(player)
        except Refused as error:
            self.notify(player, error.message)
            return
        record = self.store.for_owner(owner)
        if record is None:
            record = records.new_record(owner)
            self.store.save(record)
        self.players.add(player)
        self.NotifyToClient(player, events.WELCOME, {})
        for feature in self.features:
            try:
                feature.player_ready(player, record)
            except Exception:
                traceback.print_exc()
        self.send_snapshot(player, self.store.for_owner(owner))

    def on_player_left(self, args):
        player = args.get('id')
        if player not in self.players:
            return
        record = self.store.for_player(player)
        for feature in self.features:
            try:
                feature.player_left(player, record)
            except Exception:
                traceback.print_exc()
        self.players.discard(player)
        self.store.forget_player(player)

    def on_item_use_on(self, args):
        """对方块使用公仔 = 在方块上表面放出伙伴。这是放出伙伴的唯一入口（面板里的“放出”除外）。"""
        item = args.get('itemDict')
        if item_name(item) != config.ITEM_DOLL:
            return
        args['ret'] = True  # 拦截原版使用
        player = args.get('entityId')
        if args.get('face') != 1:
            self.notify(player, u'对着平坦地面的上表面使用公仔。')
            return
        record = self.store.for_player(player)
        if record is None:
            self.notify(player, u'伙伴数据还没准备好，稍后再试。')
            return
        cid = records.doll_id(item)
        own = cid == record['id']
        if not own and cid is not None and self.store.get(cid) is not None:
            self.notify(player, u'这是别人的伙伴公仔。')
            return
        if record['form'] != states.STORED:
            if not own:
                self.notify(player, u'你的小修齐已经放出来了，先收回再用公仔。')
            return  # 自己的公仔：使用事件可能连发，已经放出就静默忽略
        params = {'block': (int(args['x']), int(args['y']), int(args['z']))}
        if not own:
            # 空白/旧版/失效的公仔：背包里有绑定的公仔就用那只，没有就消耗手上这只
            params['slot'] = Factory.CreateItem(player).GetSelectSlotId()
        self.run_quietly(player, 'companion.deploy', params)

    # 补给需要的玩家事件，转给 supply 模块
    def on_durability(self, args):
        self.feature('supply').on_durability(args)

    def on_block_placed(self, args):
        self.feature('supply').on_block_placed(args)

    # 伙伴干活需要的事件，转给 behavior 模块（战斗伤害过滤、举盾、箭、采掘掉落物）
    def on_damage(self, args):
        self.feature('behavior').on_damage(args)

    def on_projectile_hit(self, args):
        self.feature('behavior').on_projectile_hit(args)

    def on_entity_added(self, args):
        self.feature('behavior').on_entity_added(args)

    def on_interact(self, args):
        """交互伙伴实体：确认是主人后，按手持物分支（server/features/interact.py）。"""
        player = args.get('playerId')
        record = self.store.for_entity(args.get('interactEntityId'))
        if record is None:
            return
        if record['owner'] != self.store.owner(player):
            self.notify(player, u'这是别人的伙伴。')
            return
        try:
            self.feature('interact').on_interact(player, record)
        except Refused as error:
            self.notify(player, error.message)
