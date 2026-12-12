# -*- coding: utf-8 -*-
"""种田和剪羊毛。从旧版 BP/companion/utility_work.py 移植，规则不变。

  种田    先收 10 格内长熟的作物（原生破坏 -> 掉落收进伙伴背包），耕地上原地补种同种作物；
          没有可收的就用伙伴背包里的种子（小麦/甜菜种子、胡萝卜、土豆）在 4 格内靠水（4 格内有水）的
          泥土/草地/耕地上开垦种下，每次锄头扣 1 点耐久。
  剪羊毛  18 格内没剪过的成年野生羊（或主人的羊）：走过去剪，羊毛按羊的颜色进伙伴背包，剪刀扣 1 点耐久。
找不到活干时提示一次；目标走不到 8 秒后换一个（10 秒内不再选它）。
"""
from __future__ import division
import math
import random
import mod.server.extraServerApi as api
from ...common.errors import Refused
from ...common.util import native, item_name
from .. import items as I
from . import rules as R

Factory = api.GetEngineCompFactory()

UTILITY_EVERY = 30
UTILITY_REST = 45
SHEEP_RANGE = 18
CROP_RANGE = 10
PLANT_RANGE = 4
TARGET_LIFE = 240


class Utility(object):
    def __init__(self, brain):
        self.brain = brain

    @property
    def system(self):
        return self.brain.system

    def tick(self, player, record, rt, mode):
        brain = self.brain
        problem = brain.work.problem(record, mode)
        if problem:
            brain.fail(player, record, problem)
            return False
        entity = record['entity']
        pos = brain.pos(entity)
        target = rt.get('utility')
        if target:
            return self.work_on(player, record, rt, mode, target, entity, pos)
        if brain.ticks < rt.get('utility_next', 0):
            return True
        rt['utility_next'] = brain.ticks + UTILITY_EVERY
        dimension = brain.dim(entity)
        if mode == 'shear':
            rt['utility'] = self.find_sheep(player, rt, pos, dimension)
        else:
            rt['utility'] = self.find_crop(record, rt, pos, dimension) or self.find_soil(record, rt, pos, dimension)
        if rt.get('utility'):
            rt['idle_told'] = False
            rt['status'] = u'正在剪羊毛' if mode == 'shear' else u'正在种田'
        else:
            text = u'附近没有长好毛的羊，带它去找找吧。' if mode == 'shear' else u'附近没有熟了的作物，也没有靠水的空地或种子。'
            rt['status'] = text
            if not rt.get('idle_told'):
                rt['idle_told'] = True
                self.system.notify(player, text)
        return True

    def work_on(self, player, record, rt, mode, target, entity, pos):
        brain = self.brain
        if mode == 'shear':
            if not self.system.alive(target['entity']):
                rt.pop('utility', None)
                return True
            target['point'] = brain.pos(target['entity'])
        point = target['point']
        if brain.ticks > target['until']:
            brain.defer(rt, target['key'])
            rt.pop('utility', None)
            return True
        if R.distance(pos, point) > 1.8:
            brain.move(rt, entity, point, 1.2)
            return True
        dimension = brain.dim(entity)
        eye = (pos[0], pos[1] + .65, pos[2])
        if target.get('block'):
            x, y, z = target['block']
            aim = (x + .5, y + .4, z + .5) if target.get('harvest') else (x + .5, y + 1, z + .5)
        else:
            aim = (point[0], point[1] + .5, point[2])
        if not brain.clear(dimension, eye, aim, target.get('block')):
            brain.defer(rt, target['key'])
            rt.pop('utility', None)
            return True
        brain.hold(rt, entity)
        brain.turn(entity, aim)
        rt.pop('utility', None)
        rt['utility_next'] = brain.ticks + UTILITY_REST
        try:
            if mode == 'shear':
                self.shear(player, target['entity'])
            elif target.get('harvest'):
                self.harvest(player, record, target)
            else:
                self.plant(player, target['block'], dimension)
        except Refused as error:
            brain.defer(rt, target['key'])
            rt['status'] = error.message
        return True

    # ---- 找目标 ----
    def find_sheep(self, player, rt, pos, dimension):
        brain = self.brain
        x, y, z = pos
        found = Factory.CreateGame(self.system.level).GetEntitiesInSquareArea(
            None, (x - SHEEP_RANGE, y - 4, z - SHEEP_RANGE), (x + SHEEP_RANGE, y + 4, z + SHEEP_RANGE), dimension) or []
        sheep = []
        for other in found:
            if Factory.CreateEngineType(other).GetEngineTypeStr() != 'minecraft:sheep' or brain.blocked(rt, other):
                continue
            if Factory.CreateActorOwner(other).GetEntityOwner() not in (None, '-1', player):
                continue
            definition = Factory.CreateEntityDefinitions(other)
            if definition.IsSheared() or definition.IsBaby():
                continue
            point = brain.pos(other)
            if point and R.distance(pos, point) <= SHEEP_RANGE:
                sheep.append((R.distance(pos, point), other, point))
        if not sheep:
            return None
        _gap, other, point = min(sheep)
        return {'entity': other, 'key': other, 'point': point, 'until': brain.ticks + TARGET_LIFE}

    def find_crop(self, record, rt, pos, dimension):
        brain = self.brain
        x, y, z = [int(math.floor(v)) for v in pos]
        start = (x - CROP_RANGE, y - 2, z - CROP_RANGE)
        end = (x + CROP_RANGE, y + 2, z + CROP_RANGE)
        palette = Factory.CreateBlock(record['entity']).GetBlockPaletteBetweenPos(dimension, start, end, False)
        if not palette:
            return None
        data = palette.SerializeBlockPalette()
        cells = []
        for (name, _aux), indexes in data['common'].items():
            if name in R.CROPS:
                cells.extend(R.palette_position(i, data['volume'], start) for i in indexes)
        states = Factory.CreateBlockState(self.system.level)
        for cell in sorted(cells, key=lambda p: R.distance(pos, p)):
            key = ('block', tuple(cell), dimension)
            if brain.blocked(rt, key):
                continue
            if (states.GetBlockStates(cell, dimension) or {}).get('growth') != 7:
                continue
            stand = brain.safe((cell[0] + .5, cell[1], cell[2] + .5), dimension)
            if not stand:
                for dx, dz in R.CARDINAL:
                    stand = brain.safe((cell[0] + dx + .5, cell[1], cell[2] + dz + .5), dimension)
                    if stand:
                        break
            if stand:
                return {'block': list(cell), 'key': key, 'point': stand, 'harvest': True,
                        'until': brain.ticks + TARGET_LIFE}
        return None

    def find_soil(self, record, rt, pos, dimension):
        brain = self.brain
        if not any(item_name(v) in R.SEEDS for v in record['inventory'] if not I.empty(v)):
            return None
        x, z = int(math.floor(pos[0])), int(math.floor(pos[2]))
        y = int(math.floor(pos[1] + .1))  # 站在湿耕地上时脚比整格低 1/16
        offsets = sorted(((a, b) for a in range(-PLANT_RANGE, PLANT_RANGE + 1) for b in range(-PLANT_RANGE, PLANT_RANGE + 1)),
                         key=lambda q: q[0] ** 2 + q[1] ** 2)
        for dx, dz in offsets:
            ground = (x + dx, y - 1, z + dz)
            key = ('block', ground, dimension)
            if brain.blocked(rt, key):
                continue
            soil = brain.block(ground, dimension)
            above = brain.block((ground[0], y, ground[2]), dimension)
            if not soil or soil['name'] not in R.FARM_SOIL or not above or above['name'] != 'minecraft:air':
                continue
            if not self.near_water(ground, dimension):
                continue
            return {'block': list(ground), 'key': key, 'point': (ground[0] + .5, y, ground[2] + .5),
                    'until': brain.ticks + 180}
        return None

    def near_water(self, ground, dimension):
        for distance in range(1, 5):
            for dx, dz in R.CARDINAL:
                name = (self.brain.block((ground[0] + dx * distance, ground[1], ground[2] + dz * distance), dimension) or {}).get('name')
                if name in R.WATER:
                    return True
        return False

    # ---- 干活 ----
    def wear_tool(self, tx):
        tool = tx.record['equipment'].get('main')
        info = self.brain.info.get(tool)
        tx.record['equipment']['main'] = R.wear(tool, info.get('maxDurability', 1), random.random())

    def shear(self, player, sheep):
        definition = Factory.CreateEntityDefinitions(sheep)
        if not self.system.alive(sheep) or definition.IsSheared():
            return
        color = int(definition.GetMobColor() or 0) & 15
        wool = {'newItemName': 'minecraft:wool', 'newAuxValue': color, 'count': random.randint(1, 3)}

        def cut(tx):
            if not self.brain.mining.insert(tx.record['inventory'], wool):
                raise Refused(u'伙伴背包满了，放不下羊毛。')
            self.wear_tool(tx)
            if not Factory.CreateEntityEvent(sheep).TriggerCustomEvent(sheep, 'minecraft:on_sheared'):
                raise Refused(u'这只羊剪不了。')
            tx.undo(lambda: definition.SetSheared(False))
            definition.SetSheared(True)
        self.brain.apply(player, cut)

    def harvest(self, player, record, target):
        cell = tuple(target['block'])
        dimension = self.brain.dim(record['entity'])
        crop = self.brain.block(cell, dimension) or {}
        states = Factory.CreateBlockState(self.system.level)
        if crop.get('name') not in R.CROPS or (states.GetBlockStates(cell, dimension) or {}).get('growth') != 7:
            return
        job = {'block': list(cell), 'dimension': dimension, 'original': crop}
        self.brain.mining.break_block(player, record, job)
        soil = (cell[0], cell[1] - 1, cell[2])
        if ((self.brain.block(cell, dimension) or {}).get('name') == 'minecraft:air' and
                (self.brain.block(soil, dimension) or {}).get('name') == 'minecraft:farmland'):
            Factory.CreateBlockInfo(self.system.level).SetBlockNew(cell, {'name': crop['name'], 'aux': 0}, 0, dimension)

    def plant(self, player, ground, dimension):
        ground = tuple(ground)
        above = (ground[0], ground[1] + 1, ground[2])
        comp = Factory.CreateBlockInfo(self.system.level)
        soil = comp.GetBlockNew(ground, dimension)
        if not soil or soil['name'] not in R.FARM_SOIL or (comp.GetBlockNew(above, dimension) or {}).get('name') != 'minecraft:air':
            return

        def sow(tx):
            inventory = tx.record['inventory']
            slot = next((i for i, v in enumerate(inventory) if not I.empty(v) and item_name(v) in R.SEEDS), None)
            if slot is None:
                raise Refused(u'伙伴背包里没有种子了。')
            seed = inventory[slot]
            crop = R.SEEDS[item_name(seed)]
            inventory[slot] = I.with_count(seed, seed['count'] - 1)
            self.wear_tool(tx)
            if soil['name'] != 'minecraft:farmland':
                if not comp.SetBlockNew(ground, {'name': 'minecraft:farmland', 'aux': 7}, 0, dimension):
                    raise Refused(u'这里开垦不了。')
                tx.undo(lambda: comp.SetBlockNew(ground, {'name': native(soil['name']), 'aux': soil.get('aux', 0)}, 0, dimension))
            if not comp.SetBlockNew(above, {'name': crop, 'aux': 0}, 0, dimension):
                raise Refused(u'这里种不下。')
        self.brain.apply(player, sow)
