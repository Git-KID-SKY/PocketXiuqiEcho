# -*- coding: utf-8 -*-


class Feature(object):
    """服务端功能模块的基类。所有钩子都是可选的。

    name       snapshot['sections'] 里的键，也是客户端对应页面读数据的地方
    register   向路由登记本模块处理的操作：router.register('action', self.handler)
    view       返回给客户端的本模块数据（dict），不需要返回 None
    tick       每个服务端 tick 调用一次
    player_ready / player_left   玩家握手完成 / 离开
    """
    name = None

    def __init__(self, system):
        self.system = system

    def register(self, router):
        pass

    def view(self, record):
        return None

    def tick(self, ticks):
        pass

    def player_ready(self, player, record):
        pass

    def player_left(self, player, record):
        pass
