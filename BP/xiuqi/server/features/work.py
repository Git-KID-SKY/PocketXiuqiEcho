# -*- coding: utf-8 -*-
"""工作模式：选择并记住伙伴的工作模式，检查装备是否满足。

记录 record['work']['mode']，面板显示每个模式能不能选、为什么不能。
伙伴按模式干活由 server/features/behavior.py 执行，执行时再用 problem() 复查（装备可能被拿走）。
"""
from ...common import states
from ...common.errors import Refused
from ...common.util import item_name
from .. import items as I
from .base import Feature

# (模式, 名字, 说明)；顺序即面板里的顺序
MODES = (
    ('follow', u'跟随陪伴', u'跟着主人，不主动找活干。'),
    ('protect', u'保护主人', u'跟随主人，反击正在攻击主人的生物。\n需要武器或盾牌；不攻击玩家和宠物。'),
    ('aggressive', u'主动攻击', u'主动寻找附近的怪物。\n需要剑、斧等近战武器，或弓和箭。'),
    ('hunt', u'狩猎生物', u'狩猎附近野生的牛、猪、羊、鸡、兔等。\n需要武器；不攻击玩家和已驯养的生物。'),
    ('stroll', u'散步', u'在附近随意走走。'),
    ('excavate', u'开凿', u'在附近挖掘石头和矿石，收进伙伴背包。\n需要镐、斧或铲，背包至少留 4 个空格。'),
    ('farm', u'种田', u'收割成熟作物并补种。\n需要锄头。'),
    ('shear', u'剪羊毛', u'给附近的羊剪毛。\n需要剪刀。'),
)
MODE_KEYS = tuple(mode[0] for mode in MODES)
MELEE = ('sword', 'axe', 'trident', 'spear', 'mace')
DIGGING = ('pickaxe', 'axe', 'shovel')
EXCAVATE_FREE_SLOTS = 4


class WorkFeature(Feature):
    name = 'work'

    def register(self, router):
        router.register('work.mode', self.choose)

    @property
    def info(self):
        return self.system.feature('inventory').info

    # ---- 规则 ----
    def weapon(self, record):
        """主手武器种类：'melee' / 'bow'（背包里要有箭）/ None。"""
        main = record['equipment'].get('main')
        kind = self.info.kind(main)
        if kind in MELEE:
            return 'melee'
        if kind == 'bow':
            return 'bow' if self.has_arrows(record) else None
        return None

    @staticmethod
    def has_arrows(record):
        return any(item_name(item) == 'minecraft:arrow' and not I.empty(item) for item in record['inventory'])

    def problem(self, record, mode):
        """这个模式现在为什么不能用；能用返回 u''。"""
        if record['form'] != states.DEPLOYED:
            return u'先把小修齐放出来。'
        main = record['equipment'].get('main')
        kind = self.info.kind(main)
        if mode in ('protect', 'aggressive', 'hunt'):
            if kind == 'bow' and not self.has_arrows(record):
                return u'弓需要箭：在伙伴背包里放些箭。'
            if self.weapon(record):
                return u''
            if mode == 'protect' and self.info.kind(record['equipment'].get('off')) == 'shield':
                return u''
            return u'在背包页给它装备武器%s。' % (u'或盾牌' if mode == 'protect' else u'')
        if mode == 'excavate':
            if kind not in DIGGING:
                return u'在背包页给它装备镐、斧或铲。'
            free = sum(1 for item in record['inventory'] if I.empty(item))
            if free < EXCAVATE_FREE_SLOTS:
                return u'伙伴背包至少留 %d 个空格（现在 %d 个）。' % (EXCAVATE_FREE_SLOTS, free)
            return u''
        if mode == 'farm' and kind != 'hoe':
            return u'在背包页给它装备锄头。'
        if mode == 'shear' and kind != 'shears':
            return u'在背包页给它装备剪刀。'
        return u''

    @staticmethod
    def mode(record):
        mode = (record.get('work') or {}).get('mode')
        return mode if mode in MODE_KEYS else 'follow'

    # ---- 操作 ----
    def choose(self, tx, params):
        record = tx.record
        mode = params.get('mode')
        if mode not in MODE_KEYS:
            raise Refused(u'请选择工作模式。')
        if mode == self.mode(record):
            raise Refused(u'已经是这个模式了。')
        problem = self.problem(record, mode)
        if problem:
            raise Refused(problem)
        record['work'] = {'mode': mode}
        label = dict((key, name) for key, name, _hint in MODES)[mode]
        tx.after(lambda: self.system.notify(tx.player, u'工作模式：%s' % label))
        tx.after(lambda: self.system.feature('behavior').reset(record['id']))  # 丢掉旧模式的任务

    # ---- 视图 ----
    def view(self, record):
        current = self.mode(record)
        return {
            'ready': True,
            'mode': current,
            'paused': self.problem(record, current) if current != 'follow' else u'',
            'modes': [{'key': key, 'label': name, 'hint': hint, 'problem': self.problem(record, key)}
                      for key, name, hint in MODES],
        }
