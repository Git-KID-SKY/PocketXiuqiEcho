# -*- coding: utf-8 -*-
"""命令按钮：照 KID-CameraRevolution 的 TouchButtons（源自 KID-IRLights）。

JSON 里的按钮 button_mappings 为空，原版按键（空格、E、菜单确认）不会误触发；
名字以 ``cmd_`` 开头的按钮由这里绑定原生 按下 / 抬起 / 取消 回调：

* 按下：记住这次按压，显示 touch_feedback 反馈层，不执行命令。
* 在同一个按钮上抬起：执行一次命令。
* 取消（在按钮外松开）：丢弃这次按压。
* 命令推迟到界面下一帧 Update 执行：部分网易客户端在按钮事件分发中调用
  PushScreen / PopScreen 会被忽略。
* 打开二级界面、界面被盖住、关闭时 generation 自增，迟到的抬起一律作废。
* 抬起时再查一次可用状态，置灰的按钮即使收到触摸也不执行。
"""
import time

MARKER = 'cmd_'
SCAN_INTERVAL = 1.0
MAX_SCAN_INTERVAL = 8.0


DEBUG = False  # 实机排查按钮问题时改 True


def log(text):
    if DEBUG:
        print('[xiuqi] touch: ' + text)


class TouchButtons(object):
    def __init__(self, screen, commands, roots, enabled=None, known=None, anchor='window'):
        self.screen = screen
        self.commands = commands      # {event: fn(screen)}
        self.roots = roots            # 根路径候选，按顺序尝试
        self.anchor = anchor          # 候选都找不到时，在整棵树里找以它结尾的路径
        self.known = known or {}      # {相对根的路径: event}，JSON 里写死的按钮
        self.enabled = enabled        # fn(event) -> bool，None 表示都可用
        self.root = None
        self.bound = {}               # path -> event
        self.pressed = None           # (path, event, generation)
        self.generation = 0
        self.queued = []
        self._feedback_parts = {}
        self._next_scan = 0.0
        self._interval = SCAN_INTERVAL
        self._reported = False

    # ---- 绑定 ----
    def soon(self):
        """内容变了（例如列表行）：下一帧重新扫描。"""
        self._next_scan = 0.0
        self._interval = SCAN_INTERVAL

    def scan(self, force=False):
        now = time.time()
        if not force and now < self._next_scan:
            return 0
        added = 0
        root = self._resolve_root()
        if root is not None:
            for relative, event in self.known.items():
                path = root + '/' + relative
                if self.bound.get(path) != event and self._bind(path, event):
                    added += 1
            for path in self._marker_paths(root):
                event = path.rsplit('/', 1)[-1][len(MARKER):]
                if event in self.commands and self.bound.get(path) != event and self._bind(path, event):
                    added += 1
        self._interval = SCAN_INTERVAL if added or not self.bound else min(MAX_SCAN_INTERVAL, self._interval * 2)
        self._next_scan = now + self._interval
        if added or not self._reported:
            self._reported = True
            missing = [rel for rel in self.known if root is None or (root + '/' + rel) not in self.bound]
            log('root=%s bound=%d added=%d missing=%s' % (root, len(self.bound), added, missing))
        return added

    def _resolve_root(self):
        if self.root is not None:
            return self.root
        for candidate in self.roots:
            if self.screen.GetBaseUIControl(candidate) is not None:
                self.root = candidate
                return candidate
        # 候选路径都不对：在整棵控件树里找
        get_paths = getattr(self.screen, 'GetAllChildrenPath', None)
        for base in ('', '/'):
            try:
                paths = (get_paths(base) or ()) if get_paths is not None else ()
            except Exception:
                paths = ()
            for raw in paths:
                tail = '/' + str(raw).strip('/')
                if tail.endswith('/' + self.anchor) and self.screen.GetBaseUIControl(tail) is not None:
                    self.root = tail
                    log('root discovered: ' + tail)
                    return tail
            if paths:
                log('root not found; sample paths: %r' % (list(paths)[:8],))
        return None

    def _marker_paths(self, root):
        found = []
        get_paths = getattr(self.screen, 'GetAllChildrenPath', None)
        if get_paths is None:
            return found
        try:
            paths = get_paths(root) or ()
        except Exception:
            paths = ()
        for raw in paths:
            tail = '/' + str(raw).strip('/')
            if not tail.rsplit('/', 1)[-1].startswith(MARKER):
                continue
            if tail.startswith(root + '/'):
                found.append(tail)  # 实机返回完整路径
            elif self.screen.GetBaseUIControl(root + tail) is not None:
                found.append(root + tail)
        return found

    def _bind(self, path, event):
        control = self.screen.GetBaseUIControl(path)
        if control is None:
            return False
        button = control.asButton()
        if button is None:
            log('not a button: ' + path)
            return False
        button.AddTouchEventParams({'isSwallow': True})
        button.SetButtonTouchDownCallback(lambda args: self._down(path, event))
        button.SetButtonTouchUpCallback(lambda args: self._up(path, event))
        button.SetButtonTouchCancelCallback(lambda args: self._cancel(path))
        self.bound[path] = event
        return True

    # ---- 触摸 ----
    def _down(self, path, event):
        log('down %s interactive=%s' % (event, self.screen.interactive()))
        if not self.screen.interactive():
            return
        self._clear_pressed()
        self.pressed = (path, event, self.generation)
        self._feedback(path, 1.0)

    def _up(self, path, event):
        pressed, self.pressed = self.pressed, None
        log('up %s same=%s interactive=%s' % (event, pressed == (path, event, self.generation),
                                             self.screen.interactive()))
        self._feedback(path, 0.0)
        if pressed != (path, event, self.generation) or not self.screen.interactive():
            return
        self.queued.append((event, self.generation))

    def _cancel(self, path):
        if self.pressed is not None and self.pressed[0] == path:
            self.pressed = None
        self._feedback(path, 0.0)

    def flush(self):
        """在界面 Update 里执行上一帧松开的命令（不在按钮事件里执行）。"""
        queued, self.queued = self.queued, []
        for event, generation in queued:
            if generation != self.generation or not self.screen.interactive():
                continue
            if self.enabled is not None and not self.enabled(event):
                log('skip disabled ' + event)
                continue
            log('run ' + event)
            self.commands[event](self.screen)

    # ---- 按压反馈 ----
    def _feedback(self, path, alpha):
        for control in self._feedback_controls(path):
            control.SetAlpha(alpha)

    def _feedback_controls(self, path):
        controls = self._feedback_parts.get(path)
        if controls is None:
            root = path + '/touch_feedback'
            controls = []
            get_paths = getattr(self.screen, 'GetAllChildrenPath', None)
            try:
                children = (get_paths(root) or ()) if get_paths is not None else ()
            except Exception:
                children = ()
            for raw in children:
                tail = '/' + str(raw).strip('/')
                for candidate in (tail, root + tail):
                    control = self.screen.GetBaseUIControl(candidate)
                    if control is not None:
                        controls.append(control)
                        break
            self._feedback_parts[path] = controls
        return controls

    def _clear_pressed(self):
        if self.pressed is not None:
            self._feedback(self.pressed[0], 0.0)
            self.pressed = None

    def release(self):
        """忘掉按住中的按压和排队的命令（打开二级界面、被盖住、关闭）。"""
        self._clear_pressed()
        self.queued = []
        self.generation += 1

    def close(self):
        self.release()
        self.bound.clear()
        self._feedback_parts.clear()
