# -*- coding: utf-8 -*-
"""新框架入口：只注册服务端和客户端两个系统，其余都挂在系统下面的 feature 上。"""
from mod.common.mod import Mod
import mod.server.extraServerApi as serverApi
import mod.client.extraClientApi as clientApi
from .common import config


@Mod.Binding(name=config.NAMESPACE, version=config.VERSION)
class XiuqiMod(object):
    @Mod.InitServer()
    def init_server(self):
        serverApi.RegisterSystem(config.NAMESPACE, config.SERVER, 'xiuqi.server.system.XiuqiServer')

    @Mod.InitClient()
    def init_client(self):
        clientApi.RegisterSystem(config.NAMESPACE, config.CLIENT, 'xiuqi.client.system.XiuqiClient')

    @Mod.DestroyServer()
    def destroy_server(self):
        pass

    @Mod.DestroyClient()
    def destroy_client(self):
        pass
