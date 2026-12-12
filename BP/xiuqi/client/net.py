# -*- coding: utf-8 -*-
"""客户端发请求的唯一出口。每个请求带一个 op id，服务端按 op 去重并回执 Result。

和旧版不同：请求在等待回执期间不会被丢弃，UI 可以用 busy(action) 自己决定按钮是否置灰。
"""
import uuid
from ..common import events


class Requester(object):
    def __init__(self, system):
        self.system = system
        self.pending = {}  # op -> action

    def send(self, action, **params):
        op = uuid.uuid4().hex
        self.pending[op] = action
        self.system.NotifyToServer(events.REQUEST, {'action': action, 'op': op, 'params': params})
        return op

    def busy(self, action):
        return action in self.pending.values()

    def on_result(self, args):
        """返回 (action, ok, message)；不是本客户端发的 op 返回 None。"""
        action = self.pending.pop(args.get('op'), None)
        if action is None:
            return None
        return action, bool(args.get('ok')), args.get('message') or u''
