# -*- coding: utf-8 -*-
"""玩家输入 -> 意图。每种意图只有一个入口，避免旧版“同一动作三处判断”的问题。

  打开面板：按 P / 手持公仔长按（触屏 HoldBefore）—— 只在栈顶是 HUD 时
  关闭面板：界面自己处理（关闭按钮；Esc 和安卓返回键经 JSON 的 button.menu_cancel 映射）
  放出伙伴：对地面使用公仔 —— 由服务端 ServerItemUseOnEvent 处理，客户端不管
  交互伙伴：点实体 —— 由服务端 PlayerDoInteractServerEvent 处理，客户端不管

按键处理照 KID-CameraRevolution：键码转 int，记录按住的键，按住不放的重复按下不再触发。

TODO(input): 牵手、喂食、换装备等交互细节重做时，在这里加新的意图。
"""
import mod.client.extraClientApi as api
from ..common import config
from ..common.util import item_name

Factory = api.GetEngineCompFactory()
KEY_PANEL = 80  # P


class InputRouter(object):
    def __init__(self, system):
        self.system = system
        self.pressed = set()

    def holding_doll(self):
        item = Factory.CreateItem(self.system.player).GetPlayerItem(api.GetMinecraftEnum().ItemPosType.CARRIED, 0, False)
        return item_name(item) == config.ITEM_DOLL

    def on_key(self, args):
        try:
            key = int(args.get('key', '-1'))
        except (TypeError, ValueError):
            return
        down = args.get('isDown')
        if down in (0, '0', False):
            self.pressed.discard(key)
            return
        if down not in (1, '1', True):
            return
        repeated = key in self.pressed
        self.pressed.add(key)
        if repeated or not self.system.screens.can_open():
            return
        if key == KEY_PANEL:
            self.system.open_panel()

    def on_hold(self, args):
        """触屏长按。手持公仔时打开面板并吃掉这次长按（否则会触发原版使用）。"""
        if not self.system.screens.can_open() or not self.holding_doll():
            return
        args['cancel'] = True
        self.system.open_panel()

    def reset(self):
        """界面出栈后：被界面吞掉的松开事件不会再来，清掉按住记录。"""
        self.pressed.clear()
