# -*- coding: utf-8 -*-
"""客户端系统：事件接线 + 保存最近一次服务端视图。玩法判断都在服务端。"""
import mod.client.extraClientApi as api
from ..common import config, events, timing
from ..common.util import native
from .net import Requester
from .input import InputRouter
from .ui.screens import ScreenManager
from .render.bridge import RenderBridge
from .native_settings import NativeSettings

Base = api.GetClientSystemCls()
Factory = api.GetEngineCompFactory()


class XiuqiClient(Base):
    def __init__(self, namespace, name):
        Base.__init__(self, namespace, name)
        self.level = api.GetLevelId()
        self.player = api.GetLocalPlayerId()
        self.ticks = 0
        self.view = None  # 最近一次 Snapshot
        self.net = Requester(self)
        self.input = InputRouter(self)
        self.screens = ScreenManager(self)
        self.render = RenderBridge(self)
        self.native_settings = NativeSettings(self)  # 网易原生“模组设置”菜单
        self._listen()

    def _listen(self):
        engine = (api.GetEngineNamespace(), api.GetEngineSystemName())
        server = (config.NAMESPACE, config.SERVER)
        self._events = [
            (engine, 'UiInitFinished', self.on_ui_ready),
            (engine, 'OnScriptTickClient', self.on_tick),
            (engine, 'OnKeyPressInGame', self.on_key),
            (engine, 'HoldBeforeClientEvent', self.on_hold),
            (engine, 'PopScreenAfterClientEvent', self.on_screen_popped),
            (engine, 'AddEntityClientEvent', self.on_entity_added),
            (engine, 'AddPlayerCreatedClientEvent', self.on_player_added),
            (engine, 'RemoveEntityClientEvent', self.on_entity_removed),
            (server, events.WELCOME, self.on_welcome),
            (server, events.SNAPSHOT, self.on_snapshot),
            (server, events.RESULT, self.on_result),
            (server, events.OPEN_PANEL, self.on_open_panel),
            (server, events.CLOSE_PANEL, self.on_close_panel),
            (server, events.NOTICE, self.on_notice),
        ]
        for (namespace, system), event, handler in self._events:
            if getattr(handler, '__self__', None) is not self:
                raise TypeError('event handler must be a method of this system: ' + event)
            self.ListenForEvent(namespace, system, event, self, handler)

    # 网易事件分发按方法名在注册对象（本系统）上查找回调，所以回调必须是本类的方法，
    # 不能直接传别的对象的方法。这里转发给输入模块。
    def on_key(self, args):
        self.input.on_key(args)

    def on_hold(self, args):
        self.input.on_hold(args)

    def on_screen_popped(self, args=None):
        self.input.reset()

    def Destroy(self):
        for (namespace, system), event, handler in self._events:
            self.UnListenForEvent(namespace, system, event, self, handler)

    # ---- 给 UI 和输入用的动作 ----
    def request(self, action, **params):
        self.net.send(action, **params)
        if self.view:
            self.screens.refresh(self.view)  # 立刻把发出去的按钮置灰

    def open_panel(self):
        if self.screens.can_open():
            self.request('panel.open')

    def close_panel(self):
        # 面板下一帧出栈，Destroy 时由 ScreenManager 通知服务端 panel.close
        self.screens.close()

    def tip(self, text):
        Factory.CreateGame(self.level).SetTipMessage(native(text))

    # ---- 引擎事件 ----
    def on_ui_ready(self, args=None):
        self.screens.register()
        self.render.ui_ready()
        self.native_settings.register()
        self.NotifyToServer(events.HELLO, {})

    def on_tick(self):
        self.ticks += 1
        if self.screens.is_open() and self.ticks % timing.PANEL_HEARTBEAT == 0:
            self.request('panel.heartbeat')
        self.render.tick()
        self.native_settings.tick(self.ticks)

    def on_entity_added(self, args):
        if args.get('engineTypeStr') == config.ENTITY:
            self.render.entity_added(args.get('id'))

    def on_player_added(self, args):
        self.render.player_added(args.get('playerId'))

    def on_entity_removed(self, args):
        self.render.entity_removed(args.get('id'))

    # ---- 服务端事件 ----
    def on_welcome(self, args):
        pass

    def on_snapshot(self, view):
        self.view = view
        self.render.apply_snapshot(view)
        self.native_settings.apply_snapshot(view)
        self.screens.refresh(view)

    def on_result(self, args):
        result = self.net.on_result(args)
        if result is None:
            return
        action, ok, message = result
        if message:
            if self.screens.is_open():
                self.screens.message(message, ok)
            else:
                self.tip(message)
        if self.view:
            self.screens.refresh(self.view)

    def on_open_panel(self, args):
        self.screens.open()

    def on_close_panel(self, args):
        self.screens.close()

    def on_notice(self, args):
        message = args.get('message') or u''
        if self.screens.is_open():
            self.screens.message(message)
        else:
            self.tip(message)
