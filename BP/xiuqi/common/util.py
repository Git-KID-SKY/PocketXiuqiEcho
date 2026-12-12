# -*- coding: utf-8 -*-
import copy
import math

try:
    string_types = (basestring,)  # noqa: F821  Python 2
    text_type = unicode  # noqa: F821
except NameError:
    string_types = (str,)
    text_type = str


def clone(value):
    return copy.deepcopy(value)


def native(value):
    """网易 Python 2 接口要求字典里的字符串是 UTF-8 字节串。"""
    if text_type is not str and isinstance(value, text_type):
        return value.encode('utf-8')
    if isinstance(value, dict):
        return dict((native(k), native(v)) for k, v in value.items())
    if isinstance(value, list):
        return [native(v) for v in value]
    if isinstance(value, tuple):
        return tuple(native(v) for v in value)
    return value


def distance(a, b):
    return math.sqrt(sum((a[i] - b[i]) ** 2 for i in range(3)))


def item_name(item):
    item = item or {}
    return item.get('newItemName') or item.get('itemName') or 'minecraft:air'
