# -*- coding: utf-8 -*-


class Refused(Exception):
    """玩家可见的拒绝。message 直接显示给玩家。

    在请求路由里抛出时，本次请求对记录的所有修改都会被丢弃，已登记的副作用会按逆序撤销。
    """

    def __init__(self, message):
        Exception.__init__(self, message)
        self.message = message
