# -*- coding: utf-8 -*-
"""改名二级界面：主面板 PushScreen 打开，createParams 带当前名字和确认回调。

交互同主面板：按钮 cmd_ok / cmd_cancel 由 TouchButtons 绑定，命令推迟到 Update；
Esc / 返回键映射到 %xq_rename_cancel；关闭只用 PopScreen（下一帧）。
输入框是原生 edit_box，文字变化走 %xq_rename_changed 回调，初始文字由 #xq_rename_text 绑定给出。
"""
import mod.client.extraClientApi as api
from ...common.util import native
from .touch import TouchButtons

Screen = api.GetScreenNodeCls()
Binder = api.GetViewBinderCls()
Request = api.GetViewViewRequestCls()

# common.base_screen 的安全区画布（同 panel.py）
SAFE_CONTENT = ('/variables_button_mappings_and_controls/safezone_screen_matrix/inner_matrix'
                '/safezone_screen_panel/root_screen_panel')
ROOTS = (SAFE_CONTENT + '/dialog', '/dialog')
KNOWN_BUTTONS = {'actions/cmd_ok': 'ok', 'actions/cmd_cancel': 'cancel'}
NAME_MAX = 12


def _text(value):
    if isinstance(value, type(u'')):
        return value
    return (value or '').decode('utf-8', 'ignore')


class RenameScreen(Screen):
    def __init__(self, namespace, name, param):
        Screen.__init__(self, namespace, name, param)
        self.params = dict(param or {})
        self.text = _text(self.params.get('name'))
        self.error = u''
        self._ready = False
        self._active = True
        self._closing = False
        self._dirty = True
        commands = {'ok': lambda screen: screen.confirm(), 'cancel': lambda screen: screen.close()}
        self.buttons = TouchButtons(self, commands, ROOTS, None, KNOWN_BUTTONS, anchor='dialog')

    def Create(self):
        self._ready = True
        self.buttons.scan(force=True)

    def OnDeactive(self):
        self._active = False
        self.buttons.release()

    def OnActive(self):
        self._active = True
        self._dirty = True

    def Update(self):
        if not self._ready or not self._active:
            return
        if self._closing:
            self._pop_now()
            return
        self.buttons.flush()
        if self._closing:
            self._pop_now()
            return
        self.buttons.scan()
        if self._dirty:
            self._dirty = False
            self.UpdateScreen(True)

    def Destroy(self):
        self._ready = self._active = False
        self.buttons.close()

    def interactive(self):
        return self._ready and self._active and not self._closing

    def close(self):
        if self._ready and not self._closing:
            self._closing = True
            self.buttons.release()

    def _pop_now(self):
        self._ready = False
        if api.PopScreen() is False:
            self._ready = True
            self._closing = False

    def confirm(self):
        name = u''.join(self.text.split())
        if not name:
            self.error = u'名字不能为空。'
        elif len(name) > NAME_MAX:
            self.error = u'名字最多 %d 个字。' % NAME_MAX
        else:
            callback = self.params.get('confirm')
            if callback is not None:
                callback(name)
            self.close()
            return
        self._dirty = True

    # ---- 原生绑定 ----
    @Binder.binding(Binder.BF_ButtonClickUp, '%xq_rename_cancel')
    def bindCancel(self, _args):
        self.close()
        return Request.Nothing

    @Binder.binding(Binder.BF_EditChanged | Binder.BF_EditFinished, '%xq_rename_changed')
    def bindChanged(self, args):
        if self._ready:
            self.text = _text(args.get('Text'))
            self.error = u''
            self._dirty = True
        return Request.Nothing

    @Binder.binding(Binder.BF_BindString, '#xq_rename_text')
    def bindText(self):
        return native(self.text)

    @Binder.binding(Binder.BF_BindString, '#xq_rename_hint')
    def bindHint(self):
        if self.error:
            return native(u'§c' + self.error)
        return native(u'最多 %d 个字，确定后小修齐和公仔都会改名。' % NAME_MAX)
