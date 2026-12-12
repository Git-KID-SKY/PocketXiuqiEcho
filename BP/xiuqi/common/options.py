# -*- coding: utf-8 -*-
"""伙伴设置项的定义，两端共用：服务端校验和保存（server/features/settings.py），
客户端面板设置页和网易原生“模组设置”菜单（client/ui/settings.py、client/native_settings.py）照这里生成。"""

# (键, 名字)；顺序即面板和原生菜单里的顺序
TOGGLES = (
    ('fall_reaction', u'手持下落反应'),
    ('inspect_animation', u'第一人称检视小动作'),
    ('random_carry', u'切换快捷栏时随机手持/抱着'),
    ('particles', u'粒子效果'),
    ('auto_eat', u'受伤时自己吃东西回血'),
    ('speech_enabled', u'显示对话气泡'),
)
# (键, 名字, 最小, 最大, 步长, 单位格式)
NUMBERS = (
    ('carry_scale', u'背负大小', 60, 150, 10, u'%d%%'),
    ('speech_offset_x', u'气泡左右', -60, 60, 10, u'%+d'),
    ('speech_offset_y', u'气泡上下', -30, 100, 10, u'%+d'),
)
DEFAULTS = {'fall_reaction': True, 'inspect_animation': True, 'random_carry': True, 'particles': True,
            'auto_eat': False, 'speech_enabled': True,
            'carry_scale': 100, 'speech_offset_x': 0, 'speech_offset_y': 0}
NUMBER_RANGES = dict((key, (low, high, step)) for key, _label, low, high, step, _fmt in NUMBERS)
