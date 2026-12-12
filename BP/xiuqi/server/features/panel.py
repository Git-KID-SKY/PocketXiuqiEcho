# -*- coding: utf-8 -*-
"""面板会话：谁开着面板、心跳超时、定期推送完整数据。

打开面板只有两条路：客户端发 panel.open（按键、长按公仔），或服务端调用 open_for（比如交互伙伴）。
"""
from ...common import events, timing
from ...common.errors import Refused
from .base import Feature


class PanelFeature(Feature):
    name = 'panel'

    def __init__(self, system):
        Feature.__init__(self, system)
        self.sessions = {}  # playerId -> 最近一次心跳的 tick

    def register(self, router):
        router.register('panel.open', self.open, needs_record=False)
        router.register('panel.close', self.close, needs_record=False, throttle=False)
        router.register('panel.heartbeat', self.heartbeat, needs_record=False, throttle=False)

    def is_open(self, player):
        return player in self.sessions

    def open_for(self, player):
        record = self.system.store.for_player(player)
        if record is None:
            raise Refused(u'你还没有伙伴。')
        self.sessions[player] = self.system.ticks
        self.system.send_snapshot(player, record)
        self.system.NotifyToClient(player, events.OPEN_PANEL, {})

    def open(self, tx, params):
        self.open_for(tx.player)

    def close(self, tx, params):
        self.sessions.pop(tx.player, None)

    def heartbeat(self, tx, params):
        if tx.player in self.sessions:
            self.sessions[tx.player] = self.system.ticks

    def player_left(self, player, record):
        self.sessions.pop(player, None)

    def tick(self, ticks):
        for player, last in list(self.sessions.items()):
            if ticks - last > timing.PANEL_TIMEOUT:
                self.sessions.pop(player, None)
                self.system.NotifyToClient(player, events.CLOSE_PANEL, {})
            elif ticks % timing.PANEL_SNAPSHOT_EVERY == 0:
                record = self.system.store.for_player(player)
                if record:
                    self.system.send_snapshot(player, record)
