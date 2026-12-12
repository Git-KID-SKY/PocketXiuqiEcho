# -*- coding: utf-8 -*-
"""外观：皮肤切换、饰品搭配（每类一件）、改名字。随时可以换，不需要衣柜。

record['appearance'] = {'skin': 皮肤编号, 'outfit': {分类: 饰品 id}}
皮肤由 client/render/bridge.py 读 view 里的 skin 切换模型；
饰品现在只存数据，显示等模型会话接（TODO(render)）。
"""
import mod.server.extraServerApi as api
from ...common import config, catalog
from ...common.errors import Refused
from ...common.util import native, string_types
from .base import Feature

Factory = api.GetEngineCompFactory()
Enum = api.GetMinecraftEnum()
NAME_MAX = 12


def skin_of(record):
    skin = (record.get('appearance') or {}).get('skin')
    return skin if isinstance(skin, int) and not isinstance(skin, bool) and 0 <= skin < len(catalog.SKINS) else 0


def outfit_of(record):
    outfit = (record.get('appearance') or {}).get('outfit') or {}
    return dict((category, value) for category, value in outfit.items()
                if category in catalog.CATEGORY_KEYS and catalog.BY_ID.get(value, (None, None))[1] == category)


class AppearanceFeature(Feature):
    name = 'appearance'

    def register(self, router):
        router.register('appearance.skin', self.set_skin)
        router.register('appearance.outfit', self.set_outfit)
        router.register('appearance.rename', self.rename)

    def _appearance(self, record):
        value = {'skin': skin_of(record), 'outfit': outfit_of(record)}
        record['appearance'] = value
        return value

    # ---- 操作 ----
    def set_skin(self, tx, params):
        skin = params.get('skin')
        if not isinstance(skin, int) or isinstance(skin, bool) or not 0 <= skin < len(catalog.SKINS):
            raise Refused(u'请选择外观。')
        appearance = self._appearance(tx.record)
        if appearance['skin'] == skin:
            raise Refused(u'已经是这个外观了。')
        appearance['skin'] = skin

    def set_outfit(self, tx, params):
        """params: category, accessory（None 表示取下这一类）。"""
        category, accessory = params.get('category'), params.get('accessory')
        if category not in catalog.CATEGORY_KEYS:
            raise Refused(u'请选择饰品分类。')
        outfit = self._appearance(tx.record)['outfit']
        if accessory is None:
            if category not in outfit:
                raise Refused(u'这一类本来就没戴。')
            outfit.pop(category)
            return
        entry = catalog.BY_ID.get(accessory)
        if entry is None or entry[1] != category:
            raise Refused(u'没有这件饰品。')
        if outfit.get(category) == accessory:
            raise Refused(u'已经戴着了。')
        outfit[category] = accessory

    def rename(self, tx, params):
        name = params.get('name')
        if not isinstance(name, string_types):
            raise Refused(u'请输入名字。')
        if not isinstance(name, type(u'')):
            name = name.decode('utf-8', 'ignore')
        name = u''.join(name.split())  # 去掉空白和换行
        name = name.replace(u'§', u'')
        if not name:
            raise Refused(u'名字不能为空。')
        if len(name) > NAME_MAX:
            raise Refused(u'名字最多 %d 个字。' % NAME_MAX)
        record = tx.record
        old = record.get('name') or config.DEFAULT_NAME
        if name == old:
            raise Refused(u'名字没有变。')
        record['name'] = name
        entity = record.get('entity')
        if entity and self.system.alive(entity):
            comp = Factory.CreateName(entity)
            comp.SetName(native(name))
            tx.undo(lambda: comp.SetName(native(old)))
        self._rename_doll(tx, name, old)
        tx.after(lambda: self.system.notify(tx.player, u'改名为「%s」。' % name))

    def _rename_doll(self, tx, name, old):
        """背包里的公仔物品提示跟着改（公仔不在背包里就等下次收回时发新的）。"""
        slot = self.system.feature('doll').find_slot(tx.player, tx.record)
        if slot is None:
            return
        comp = Factory.CreateItem(tx.player)
        extra = native(config.DOLL_TAG + tx.record['id'])
        if not comp.ChangePlayerItemTipsAndExtraId(Enum.ItemPosType.INVENTORY, slot, native(name), extra):
            raise Refused(u'公仔名字没改成功，请重试。')
        tx.undo(lambda: comp.ChangePlayerItemTipsAndExtraId(Enum.ItemPosType.INVENTORY, slot, native(old), extra))

    # ---- 视图 ----
    def view(self, record):
        return {
            'ready': True,
            'skin': skin_of(record),
            'outfit': outfit_of(record),
        }
