# -*- coding: utf-8 -*-
"""界面管理：注册、打开、关闭、把服务端数据转给当前界面。界面本身不直接和服务端说话。

打开规则照 KID-CameraRevolution 的 Client.py：
  UI 初始化完成 + 栈顶是 HUD + 自己的界面没开着，才 PushScreen。
关闭只请求界面自己 close()（下一帧 PopScreen），不从外部 SetRemove。
"""
import mod.client.extraClientApi as api
from ...common import config

HUD_SCREENS = ('hud_screen', 'hud.hud_screen')


class ScreenManager(object):
    def __init__(self, system):
        self.system = system
        self.ui_ready = False
        self.panel = None  # 当前的 MainPanel（Create 时回填，Destroy 时清空）

    def register(self):
        """每次 UiInitFinished 都要注册：引擎切维度后会清空 UI 注册表。"""
        api.RegisterUI(config.UI_NAMESPACE, config.UI_PANEL_KEY, 'xiuqi.client.ui.panel.MainPanel', config.UI_PANEL)
        api.RegisterUI(config.UI_NAMESPACE, config.UI_RENAME_KEY, 'xiuqi.client.ui.rename.RenameScreen', config.UI_RENAME)
        self.ui_ready = True

    def is_open(self):
        return self.panel is not None or api.GetUI(config.UI_NAMESPACE, config.UI_PANEL_KEY) is not None

    def can_open(self):
        return self.ui_ready and not self.is_open() and api.GetTopUI() in HUD_SCREENS

    def open(self):
        """服务端同意打开后调用。此时玩家可能已经打开了别的界面：放弃并告诉服务端。"""
        if not self.can_open():
            if not self.is_open():
                self.system.request('panel.close')
            return False
        node = api.PushScreen(config.UI_NAMESPACE, config.UI_PANEL_KEY, {'closed': self._closed})
        if node is None:
            self.system.request('panel.close')
            return False
        return True

    def close(self):
        if self.panel is not None:
            self.panel.close()

    def attached(self, panel):
        self.panel = panel

    def _closed(self, panel):
        """面板销毁（关闭按钮、Esc、返回键、超时都会到这里）：结束服务端会话。"""
        if self.panel is panel:
            self.panel = None
            self.system.request('panel.close')

    def refresh(self, view=None):
        if self.panel is not None:
            self.panel.refresh()

    def message(self, text, ok=True):
        if self.panel is not None:
            self.panel.show_message(text, ok)
