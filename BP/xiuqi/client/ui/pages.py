# -*- coding: utf-8 -*-
"""面板页面表。页面 = JSON 里 window/content/<key> 下的一组控件 + 这里的一行数据。

显示内容全部通过 ViewBinder 绑定从这里取（panel.py 里的 bind* 方法），
Python 不直接改控件的文字和显隐。

重做某个功能时：在 JSON 里替换该页面的控件，在 panel.py 加它要的绑定和命令，
把这里的 section 换成真正的数据读取。
"""

# (key, 标题, 服务端 view['sections'] 里的段名；None 表示不是占位页)
PAGES = (
    ('overview', u'概览', None),
    ('bag', u'背包', 'inventory'),
    ('work', u'工作', 'work'),
    ('supply', u'补给', 'supply'),
    ('appearance', u'外观', 'appearance'),
    ('settings', u'设置', 'settings'),
)
PAGE_KEYS = tuple(page[0] for page in PAGES)
SECTIONS = dict((page[0], page[2]) for page in PAGES)

# 概览页的操作按钮：按钮名 -> 服务端动作。可不可点完全由 view['actions'] 决定。
ACTIONS = (
    ('deploy', 'companion.deploy'),
    ('recall', 'companion.recall'),
    ('follow', 'companion.follow'),
    ('wait', 'companion.wait'),
)
ACTION_REQUESTS = dict(ACTIONS)


def note(view, key):
    """占位页的说明文字。"""
    section = (view.get('sections') or {}).get(SECTIONS.get(key)) or {}
    return section.get('note') or u''


def action_allowed(view, name):
    return bool((view.get('actions') or {}).get(name, False))
