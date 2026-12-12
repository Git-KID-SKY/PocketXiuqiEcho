# -*- coding: utf-8 -*-
"""还没重做的功能先占位：有名字、有页面数据（ready=False），但不登记任何操作。

逐个重做时：把对应类挪到自己的文件，实现 register/view/tick，再从这里删掉。
旧实现可以参考 BP/companion/ 下的同名模块。
"""
from .base import Feature


class _Placeholder(Feature):
    title = u''

    def view(self, record):
        return {'ready': False, 'note': u'%s正在重做。' % self.title}


class CarryFeature(_Placeholder):
    """手持/抱着/背着/牵手的姿态切换。依赖模型和动画重做，先留空。旧：carry.py、joined_hand.py。"""
    name = 'carry'
    title = u'携带方式'


PLACEHOLDERS = [CarryFeature]
