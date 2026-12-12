# -*- coding: utf-8 -*-
"""请求路由：客户端的每个操作都经过这里，统一做节流、去重、事务和结果回执。

事务规则（修掉旧版“拒绝前的修改留在内存里”的问题）：
  1. handler 拿到的是记录的副本（draft），随便改。
  2. 对世界的副作用（生成实体、改玩家背包）通过 tx.undo(fn) 登记撤销动作。
  3. handler 正常返回 -> revision+1、写盘、替换内存中的记录。
     handler 抛 Refused 或写盘失败 -> 丢弃 draft，按逆序执行撤销动作。
"""
import traceback
from ..common import timing, events
from ..common.errors import Refused
from ..common.util import clone, string_types

RECENT_OPS = 32


class Transaction(object):
    def __init__(self, system, player, draft):
        self.system = system
        self.player = player
        self.record = draft
        self._undo = []
        self._after = []

    def undo(self, fn):
        """登记一个撤销动作：事务失败时执行。"""
        self._undo.append(fn)

    def after(self, fn):
        """登记一个提交后动作：写盘成功后执行（通知、特效等不需要撤销的事）。"""
        self._after.append(fn)

    def rollback(self):
        for fn in reversed(self._undo):
            try:
                fn()
            except Exception:
                traceback.print_exc()


class Router(object):
    def __init__(self, system):
        self.system = system
        self.handlers = {}
        self.last_request = {}

    def register(self, action, handler, needs_record=True, throttle=True):
        """handler(tx, params)。needs_record=False 时 tx.record 为 None，也不会写盘。
        throttle=False 用于心跳这类后台请求，不占玩家操作的节流间隔。"""
        if action in self.handlers:
            raise ValueError('duplicate action: ' + action)
        self.handlers[action] = (handler, needs_record, throttle)

    # ---- 客户端请求 ----
    def on_request(self, args):
        player = args.get('__id__') or args.get('playerId')
        action = args.get('action')
        op = args.get('op')
        params = args.get('params') or {}
        if not isinstance(action, string_types) or not isinstance(op, string_types):
            return
        entry = self.handlers.get(action)
        if entry is not None and entry[2]:
            ticks = self.system.ticks
            if ticks - self.last_request.get(player, -999) < timing.REQUEST_THROTTLE:
                self.reply(player, op, False, u'操作太快了，稍等一下。')
                return
            self.last_request[player] = ticks
        try:
            self.run(player, action, params, op)
        except Refused as error:
            self.reply(player, op, False, error.message)
            return
        except Exception:
            traceback.print_exc()
            self.reply(player, op, False, u'出了点问题，请重试。')
            return
        self.reply(player, op, True, u'')

    # ---- 服务端内部也走同一条路（比如对地面使用公仔） ----
    def run(self, player, action, params, op=None):
        entry = self.handlers.get(action)
        if entry is None:
            raise Refused(u'未知操作。')
        handler, needs_record = entry[0], entry[1]
        if not needs_record:
            handler(Transaction(self.system, player, None), params)
            return
        self._commit(player, lambda tx: handler(tx, params), op)

    def apply(self, player, fn):
        """服务端内部的记录修改（伙伴干活：磨损工具、收产物、扣箭……）：fn(tx) 走同一套事务，
        但不登记成操作，客户端请求不到。失败抛 Refused，由调用方处理。"""
        self._commit(player, fn, None)

    def _commit(self, player, fn, op):
        current = self.system.store.for_player(player)
        if current is None:
            raise Refused(u'你还没有伙伴。')
        if op and op in current['recent_ops']:
            return  # 重复提交（网络重发、连点），直接当成功
        tx = Transaction(self.system, player, clone(current))
        try:
            fn(tx)
            draft = tx.record
            draft['revision'] += 1
            if op:
                draft['recent_ops'] = (draft['recent_ops'] + [op])[-RECENT_OPS:]
            self.system.store.save(draft)
        except Exception:
            tx.rollback()
            raise
        for done in tx._after:
            try:
                done()
            except Exception:
                traceback.print_exc()
        self.system.publish(tx.record)

    def reply(self, player, op, ok, message):
        self.system.NotifyToClient(player, events.RESULT, {'op': op, 'ok': ok, 'message': message})
