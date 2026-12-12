# -*- coding: utf-8 -*-
"""开凿：在伙伴附近找天然石头、矿石、原木、土砂来挖，产物收进伙伴背包。
从旧版 BP/companion/work.py（tick_mine / mine_native / collect）、work_modes.py（stone / descend）移植，规则不变。

  找目标  扫描伙伴周围 12 格（镐往下 12 格、斧往上 8 格）；矿石优先，其次刚挖过的地方附近，再按距离。
          只挖露在外面的方块；镐只挖天然石头和矿石，铲挖土砂，斧砍整棵天然小树（砍完用背包里的树苗补种）。
          埋在石头里的矿石：最多先挖开 2 层天然石头去够它。附近没有矿石时用镐往下挖台阶（最多 8 级）。
  不挖    挨着液体、容器/功能方块、头顶有沙砾的方块；主人和伙伴脚下的方块。
  挖法    站到够得着的位置 -> 按原版硬度和工具算挖掘时间 -> 把伙伴的工具借到主人当前快捷栏格，
          用主人的身份原生破坏方块（领地保护、掉落、附魔、耐久都按原版）-> 工具和主人的物品原样换回。
          掉落物收进伙伴背包，放不下的留在地上。
"""
from __future__ import division
import math
import random
import mod.server.extraServerApi as api
from ...common.errors import Refused
from ...common.util import native, item_name
from .. import items as I
from ..items import PlayerInventory
from . import rules as R

Factory = api.GetEngineCompFactory()
Enum = api.GetMinecraftEnum()

FREE_SLOTS = 4


class TargetUnavailable(Refused):
    """这个方块挖不了，换下一个；模式不变。"""


def block_key(block, dimension):
    return ('block', tuple(block), dimension)


class Mining(object):
    def __init__(self, brain):
        self.brain = brain
        self.capture = None  # 原生破坏方块期间新生成的掉落物

    @property
    def system(self):
        return self.brain.system

    def get_block(self, point, dimension):
        return self.brain.block(point, dimension)

    def tool_info(self, record):
        return self.brain.info.get(record['equipment'].get('main'))

    # ---- 检查 ----
    def matches(self, block, info):
        rule = R.MINING.get((block or {}).get('name'))
        if not rule or R.mining_tool_error(info, *rule):
            return False
        if rule[0] == 'pickaxe':
            return R.ore(block) or R.natural(block)
        return True

    def check(self, player, record, job):
        dimension = job['dimension']
        block = self.get_block(job['block'], dimension)
        if not block or block.get('name') not in R.MINING:
            raise TargetUnavailable(u'这个方块不能挖。')
        if job.get('original') and block != job['original']:
            raise TargetUnavailable(u'目标方块变了。')
        kind, tier = R.MINING[block['name']]
        if job.get('stair') and R.soil(block):
            kind, tier = 'pickaxe', 0
        problem = R.mining_tool_error(self.tool_info(record), kind, tier)
        if problem:
            if job.get('tree_base') or job.get('stair'):
                raise TargetUnavailable(problem)
            raise Refused(problem)
        if sum(1 for item in record['inventory'] if I.empty(item)) < FREE_SLOTS:
            raise Refused(u'伙伴背包快满了（至少留 %d 个空格）。' % FREE_SLOTS)
        for actor in (player, record.get('entity')):
            if not actor or self.brain.dim(actor) != dimension:
                continue
            p = self.brain.pos(actor)
            if p and (int(math.floor(p[0])), int(math.floor(p[1] - .05)), int(math.floor(p[2]))) == tuple(job['block']):
                raise TargetUnavailable(u'有人站在目标方块上。')
        if R.hazard(lambda p: self.get_block(p, dimension), job['block']):
            raise TargetUnavailable(u'目标旁边有液体、沙砾或容器。')
        return block

    def stands(self, record, block, dimension, get=None, budget=None, tree=False):
        """能站上去、并且从那里够得着这个方块的位置，近的在前。"""
        brain = self.brain
        pos = brain.pos(record['entity'])
        get = get or (lambda p: self.get_block(p, dimension))
        headroom = 1 if tree else 2
        points = R.stand_cells(block, pos)
        points.insert(0, tuple(pos))
        result = []
        tested = 0
        for candidate in points:
            x, y, z = [int(math.floor(v)) for v in candidate]
            if any((get((x, y + dy, z)) or {}).get('name') not in R.PASSABLE for dy in range(headroom)):
                continue
            eye = (candidate[0], candidate[1] + .65, candidate[2])
            aim = R.face(eye, block)
            if R.squared(eye, aim) > R.REACH ** 2:
                continue
            if budget is not None:
                if budget['stands'] <= 0:
                    break
                budget['stands'] -= 1
            tested += 1
            point = brain.safe(candidate, dimension, headroom)
            if point and brain.clear(dimension, eye, aim, block):
                result.append(point)
            if tested >= R.STAND_BUDGET or len(result) >= 8:
                break
        return sorted(set(result), key=lambda p: R.distance(p, pos))

    # ---- 找目标 ----
    def tick_mode(self, player, record, rt):
        brain = self.brain
        tool = self.tool_info(record).get('itemType')
        target = None
        if rt.get('stair'):
            target = self.descend(player, record, rt, False)
            if target is None and rt.get('stair'):
                return True
        if target is None:
            target = self.search(player, record, rt)
            if tool == 'pickaxe' and (not target or (not target.get('opening') and not R.ore(target['original']))):
                step = self.descend(player, record, rt, True)
                if step is not None:
                    target = step
                elif rt.get('stair'):
                    return True
        if not target:
            if not rt.get('stair'):
                rt['status'] = u'附近没有能挖的，带它换个地方吧'
            return True
        target.update(kind='mine', player=player, automatic='excavate', started=brain.ticks,
                      key=block_key(target['block'], target['dimension']))
        rt['job'] = target
        rt['status'] = (u'正在挖台阶往下' if target.get('stair') else u'先挖开挡着矿石的石头'
                        if target.get('opening') else u'正在采集附近的资源')
        return True

    def scan(self, record, rt, pos, dimension, info):
        scan = rt.get('scan')
        tool = info.get('itemType')
        if (scan and scan['dimension'] == dimension and scan['tool'] == tool and
                self.brain.ticks - scan['at'] < R.SCAN_TICKS and R.squared(scan['origin'], pos) < 9):
            return scan
        x, y, z = [int(math.floor(v)) for v in pos]
        down = 12 if tool == 'pickaxe' else 4
        up = 8 if tool == 'axe' else 4
        start = (x - R.SEARCH_RADIUS, y - down, z - R.SEARCH_RADIUS)
        end = (x + R.SEARCH_RADIUS, y + up, z + R.SEARCH_RADIUS)
        palette = Factory.CreateBlock(record['entity']).GetBlockPaletteBetweenPos(dimension, start, end, False)
        if not palette:
            return None
        data = palette.SerializeBlockPalette()
        blocks = {}
        candidates = []
        for key, indexes in data['common'].items():
            block = {'name': key[0], 'aux': key[1]}
            wanted = self.matches(block, info)
            for index in indexes:
                position = R.palette_position(index, data['volume'], start)
                blocks[position] = block
                if wanted:
                    candidates.append(position)
        scan = {'dimension': dimension, 'tool': tool, 'at': self.brain.ticks, 'origin': tuple(pos),
                'blocks': blocks, 'candidates': candidates, 'cursor': 0}
        rt['scan'] = scan
        return scan

    def candidate(self, player, record, rt, block, dimension, get, budget, opening=None):
        if not R.exposed(get, block):
            return None
        job = {'block': list(block), 'dimension': dimension}
        try:
            job['original'] = self.check(player, record, job)
        except TargetUnavailable:
            return None
        stands = self.stands(record, block, dimension, get, budget)
        if not stands:
            return None
        job['stands'] = stands
        if opening:
            job['opening'] = opening
        return job

    def open_goal(self, player, record, rt, goal, get, budget, direct=True):
        """埋着的矿石：先试直接挖，再试挖开外面最多 2 层天然石头。"""
        brain = self.brain
        if goal['dimension'] != brain.dim(record['entity']):
            return None
        point = tuple(goal['block'])
        dimension = goal['dimension']
        if self.get_block(point, dimension) != goal['original']:
            return None
        if direct:
            job = self.candidate(player, record, rt, point, dimension, get, budget)
            if job:
                return job
        if goal['remaining'] <= 0:
            return None
        pos = brain.pos(record['entity'])
        routes = R.shallow_routes(get, point, R.OPENING_LIMIT)
        routes.sort(key=lambda route: (len(route), R.squared(route[0], pos)))
        for route in routes[:6]:
            outer = route[0]
            if brain.blocked(rt, block_key(outer, dimension)):
                continue
            if not R.natural(self.get_block(outer, dimension)):
                continue
            job = self.candidate(player, record, rt, outer, dimension, get, budget, dict(goal))
            if job:
                return job
            if budget['stands'] <= 0:
                break
        return None

    def search(self, player, record, rt):
        brain = self.brain
        entity = record['entity']
        pos = brain.pos(entity)
        dimension = brain.dim(entity)
        target = self.tree_job(player, record, rt, pos, dimension)
        if target:
            return target
        info = self.tool_info(record)
        scan = self.scan(record, rt, pos, dimension, info)
        if not scan:
            return None
        cached = dict(scan['blocks'])
        budget = {'stands': 48}

        def get(p):
            p = tuple(p)
            if p not in cached:
                cached[p] = self.get_block(p, dimension)
            return cached[p]
        goal = rt.pop('goal', None)
        if goal:
            target = self.open_goal(player, record, rt, goal, get, budget)
            if target:
                return target
            brain.defer(rt, block_key(goal['block'], dimension))
        last = rt.get('last_mined')

        def priority(p):
            near = bool(last and last['dimension'] == dimension and brain.ticks - last['at'] < 300 and
                        R.squared(p, last['block']) <= 9)
            return (0 if R.ore(get(p)) else 1, 0 if near else 1, R.squared(p, pos), p)
        candidates = sorted(scan['candidates'], key=priority)
        offset = scan['cursor']
        ordered = candidates[offset:] + candidates[:offset]
        examined = 0
        opened = 0
        for index, block in enumerate(ordered):
            if examined >= R.SEARCH_BUDGET or budget['stands'] <= 0:
                scan['cursor'] = (offset + index) % max(1, len(candidates))
                rt['mode_next'] = brain.ticks + 9
                rt['status'] = u'正在换个方向找能挖的'
                return None
            if brain.blocked(rt, block_key(block, dimension)):
                continue
            expected = get(block)
            if not self.matches(expected, info):
                continue
            if not (R.ore(expected) or R.species(expected)) and not R.exposed(get, block):
                continue
            examined += 1
            current = self.get_block(block, dimension)
            if not self.matches(current, info):
                continue
            cached[block] = current
            job = None
            if R.MINING[current['name']][0] == 'axe' and R.species(current):
                tree = R.discover_tree(get, block)
                if tree:
                    tree['dimension'] = dimension
                    trees = rt.setdefault('trees', [])
                    if not any(tree['base'] == old['base'] for old in trees) and len(trees) < 8:
                        trees.append(tree)
                    job = self.tree_job(player, record, rt, pos, dimension)
            else:
                job = self.candidate(player, record, rt, block, dimension, get, budget)
                if not job and R.ore(current) and opened < 2:
                    opened += 1
                    goal = {'block': list(block), 'dimension': dimension, 'original': current,
                            'remaining': R.OPENING_BREAK_LIMIT}
                    job = self.open_goal(player, record, rt, goal, get, budget, False)
            if job:
                scan['cursor'] = 0
                return job
        scan['cursor'] = 0
        rt['status'] = u'附近没有能安全走到的目标，带它换个地方吧'
        return None

    # ---- 砍树 ----
    def tree_job(self, player, record, rt, pos, dimension):
        trees = rt.get('trees') or []
        keep = []
        found = None
        for tree in trees:
            if found is not None or tree['dimension'] != dimension or R.distance(tree['base'], pos) > R.SEARCH_RADIUS + 4:
                if found is not None:
                    keep.append(tree)
                continue
            remaining = False
            for log in tree['logs']:
                if R.species(self.get_block(log, dimension)) != tree['species']:
                    continue
                remaining = True
                job = {'block': list(log), 'dimension': dimension, 'tree_base': tree['base']}
                if self.brain.blocked(rt, block_key(log, dimension)):
                    continue
                try:
                    job['original'] = self.check(player, record, job)
                except TargetUnavailable:
                    self.brain.defer(rt, block_key(log, dimension))
                    continue
                found = job
                break
            if found is not None or remaining:
                keep.append(tree)
            else:
                self.replant(player, tree, dimension)
        rt['trees'] = keep
        return found

    def replant(self, player, tree, dimension):
        base = tuple(tree['base'])
        kind = tree['species']
        if kind == 'dark_oak':
            return  # 深色橡木要 2×2 才能长，不补种
        if (self.get_block(base, dimension) or {}).get('name') != 'minecraft:air':
            return
        if (self.get_block((base[0], base[1] - 1, base[2]), dimension) or {}).get('name') not in R.TREE_SOIL:
            return

        def plant(tx):
            inventory = tx.record['inventory']
            slot = next((i for i, v in enumerate(inventory) if R.is_sapling(v, kind)), None)
            if slot is None:
                raise Refused(u'树砍好了；在伙伴背包放些对应的树苗，下次会帮你补种。')
            seed = inventory[slot]
            inventory[slot] = I.with_count(seed, seed['count'] - 1)
            comp = Factory.CreateBlockInfo(self.system.level)
            if not comp.SetBlockNew(base, {'name': native(item_name(seed)), 'aux': I.aux(seed)}, 0, dimension):
                raise Refused(u'树苗在这里种不下。')
        try:
            self.brain.apply(player, plant)
        except Refused as error:
            self.system.notify(player, error.message)

    # ---- 挖台阶 ----
    def descend(self, player, record, rt, plan_new):
        brain = self.brain
        entity = record['entity']
        pos = brain.pos(entity)
        dimension = brain.dim(entity)

        def get(point):
            return self.get_block(point, dimension)
        plan = rt.get('stair')
        if plan is None:
            if not plan_new:
                return None
            origin = tuple(int(math.floor(v)) for v in pos)
            start = rt.setdefault('stair_origin', origin[1])
            if origin[1] <= start - R.STAIR_DEPTH:
                return None
            if not brain.safe((origin[0] + .5, float(origin[1]), origin[2] + .5), dimension):
                return None
            scan = rt.get('scan') or {}
            below = [p for p in scan.get('candidates', ()) if p[1] < origin[1] - 1 and
                     abs(p[0] - origin[0]) + abs(p[2] - origin[2]) <= 8 and R.ore(scan['blocks'].get(p))]
            goal = min(below, key=lambda p: R.squared(p, origin)) if below else None
            directions = list(R.CARDINAL)
            if goal:
                directions.sort(key=lambda d: R.squared((origin[0] + d[0], origin[1] - 1, origin[2] + d[1]), goal))
            for direction in directions:
                step = R.stair_step(get, origin, direction)
                if not step or (not step[1] and not goal):
                    continue
                landing = step[0]
                if brain.blocked(rt, block_key(landing, dimension)):
                    continue
                plan = {'origin': origin, 'direction': direction, 'landing': landing, 'dimension': dimension,
                        'started': brain.ticks}
                rt['stair'] = plan
                break
        if not plan:
            return None
        landing = plan['landing']
        step = R.stair_step(get, plan['origin'], plan['direction'])
        if plan['dimension'] == dimension and step and brain.ticks - plan['started'] < 300:
            for block in step[1]:
                if brain.blocked(rt, block_key(block, dimension)):
                    break
                job = {'block': list(block), 'dimension': dimension, 'stair': True}
                try:
                    job['original'] = self.check(player, record, job)
                except TargetUnavailable:
                    break
                stands = self.stands(record, block, dimension, get, {'stands': 16})
                if not stands:
                    break
                job['stands'] = stands
                return job
            else:
                target = (landing[0] + .5, float(landing[1]), landing[2] + .5)
                if R.distance(pos, target) < .45:
                    rt.pop('stair', None)
                    rt.pop('scan', None)
                    return None
                if brain.safe(target, dimension):
                    brain.move(rt, entity, target, 1.0)
                    rt['mode_next'] = brain.ticks + 3
                    rt['status'] = u'正在沿台阶往下走'
                    return None
        rt.pop('stair', None)
        brain.defer(rt, block_key(landing, dimension))
        return None

    # ---- 执行 ----
    def tick_job(self, player, record, rt, job):
        brain = self.brain
        entity = record['entity']
        try:
            self._tick_job(player, record, rt, job, entity)
        except TargetUnavailable as error:
            brain.finish(rt, job, error.message, entity)

    def _tick_job(self, player, record, rt, job, entity):
        brain = self.brain
        if job.get('mined'):
            if brain.ticks >= job['swing_end']:
                brain.cancel(rt, entity)
                rt['mode_next'] = brain.ticks
            return
        if I.empty(record['equipment'].get('main')):
            raise Refused(u'工具用坏了。')
        block = self.check(player, record, job)
        b = job['block']
        point = (b[0] + .5, b[1] + .5, b[2] + .5)
        pos = brain.pos(entity)
        eye = (pos[0], pos[1] + .65, pos[2])
        base = job.get('tree_base')
        reach = R.face(eye, base or b)
        reachable = R.distance(eye, reach) <= R.REACH and (not base or abs(pos[1] - base[1]) <= 1.5)
        reachable = reachable and brain.clear(job['dimension'], eye, reach, base or b)
        if not reachable:
            job.pop('impact', None)
            self.approach(record, rt, job, entity, pos, base or b)
            return
        brain.hold(rt, entity)
        brain.turn(entity, point)
        if 'impact' not in job:
            tool = record['equipment']['main']
            seconds = Factory.CreateBlockInfo(self.system.level).GetDestroyTotalTime(
                block['name'] + ':' + str(block.get('aux', 0)), native(item_name(tool)),
                {'mining_efficiency': R.enchant(tool, 15)})
            ticks = R.break_ticks(seconds)
            if ticks is None:
                raise TargetUnavailable(u'这个方块现在挖不动。')
            job['impact'] = brain.ticks + ticks
            job['swing_end'] = job['impact'] + 3
        if brain.ticks < job['impact']:
            return
        self.break_block(player, record, job)
        job['mined'] = True
        rt['last_mined'] = {'block': list(b), 'dimension': job['dimension'], 'at': brain.ticks}
        scan = rt.get('scan')
        if scan and scan['dimension'] == job['dimension']:
            scan['blocks'][tuple(b)] = {'name': 'minecraft:air', 'aux': 0}
        if job.get('opening'):
            goal = dict(job['opening'])
            goal['remaining'] -= 1
            rt['goal'] = goal

    def approach(self, record, rt, job, entity, pos, anchor):
        """依次走向每个站位；寻路失败、走到了还够不着、或 36 tick 没进展就换下一个。"""
        brain = self.brain
        candidates = job.get('stands')
        if candidates is None:
            candidates = self.stands(record, anchor, job['dimension'], tree=bool(job.get('tree_base')))
            job['stands'] = candidates
        if not candidates:
            raise TargetUnavailable(u'方块旁边没有能站的位置。')
        index = job.get('stand_index', 0)
        result = rt.pop('path_result', None)
        recent = rt.get('path_at', brain.ticks) >= job.get('route_at', brain.ticks)
        failed = recent and result in (-3, -2, -1, 1, 2)
        arrived = index < len(candidates) and R.distance(pos, candidates[index]) < .3
        if job.get('route_at') is not None and (failed or arrived):
            job['stand_index'] = index + 1
            job['progress'] = (pos, brain.ticks)
            job.pop('route_at', None)
        progress = job.get('progress')
        if not progress or R.distance(pos, progress[0]) > .25:
            job['progress'] = (pos, brain.ticks)
        elif brain.ticks - progress[1] >= 36:
            job['stand_index'] = job.get('stand_index', 0) + 1
            job['progress'] = (pos, brain.ticks)
            job.pop('route_at', None)
        index = job.get('stand_index', 0)
        if index >= len(candidates):
            raise TargetUnavailable(u'暂时走不到目标旁边。')
        if job.get('route_at') is None:
            job['route_at'] = brain.ticks
        brain.move(rt, entity, candidates[index], 1.2, 500)

    def break_block(self, player, record, job):
        """把伙伴的工具借到主人手上，用主人的身份原生破坏方块，再换回来。整个过程是一次事务。"""
        brain = self.brain
        dimension = job['dimension']
        position = tuple(job['block'])
        slot = Factory.CreateItem(player).GetSelectSlotId()
        if not 0 <= slot < 9:
            raise TargetUnavailable(u'快捷栏还没准备好。')
        game = Factory.CreateGame(self.system.level)
        lower = tuple(v - 2 for v in position)
        upper = tuple(v + 3 for v in position)
        drops = []

        def dig(tx):
            hands = PlayerInventory(tx)
            owner_item = hands.get(slot)
            tool = tx.record['equipment']['main']
            hands.set(slot, tool)
            previous = set(game.GetEntitiesInSquareArea(None, lower, upper, dimension) or [])
            captured = []
            self.capture = (position, dimension, captured)
            brain.borrowing = True
            try:
                ok = Factory.CreateBlockInfo(player).PlayerDestroyBlock(position, 1, True)
            finally:
                brain.borrowing = False
                self.capture = None
            now = self.get_block(position, dimension)
            if not (ok and now and now.get('name') == 'minecraft:air'):
                raise TargetUnavailable(u'方块没挖掉，可能在保护区域里。')
            worn = I.normalize(Factory.CreateItem(player).GetPlayerItem(Enum.ItemPosType.INVENTORY, slot, True))
            creative = game.GetPlayerGameType(player) == 1
            if creative:
                # 创造模式原版不扣耐久也不掉落：照旧版补上
                worn = R.wear(tool, brain.info.get(tool).get('maxDurability', 1), random.random())
            hands.items[slot] = worn
            hands.set(slot, owner_item)
            tx.record['equipment']['main'] = worn
            captured.extend(set(game.GetEntitiesInSquareArea(None, lower, upper, dimension) or []) - previous)
            if creative and not captured:
                original = job['original']
                comp = Factory.CreateBlockInfo(self.system.level)
                if R.enchant(tool, 16):
                    comp.SpawnResourcesSilkTouched(native(original['name']), position, original.get('aux', 0), dimension)
                else:
                    comp.SpawnResources(native(original['name']), position, original.get('aux', 0), 1.0,
                                        R.enchant(tool, 18), dimension, True, True)
                captured.extend(set(game.GetEntitiesInSquareArea(None, lower, upper, dimension) or []) - previous)
            for drop in set(captured):
                item = I.normalize(Factory.CreateItem(self.system.level).GetDroppedItem(drop, True))
                if item and self.insert(tx.record['inventory'], item):
                    drops.append(drop)
            tx.after(lambda: [self.system.DestroyEntity(drop) for drop in drops])
        brain.apply(player, dig)

    def insert(self, inventory, item):
        """整组放得下才放（放不下的留在地上让主人自己捡）。"""
        top = self.brain.info.max_stack(item)
        left = item['count']
        plan = []
        for index, current in enumerate(inventory):
            if left > 0 and I.same_kind(current, item) and current['count'] < top:
                amount = min(left, top - current['count'])
                plan.append((index, I.with_count(current, current['count'] + amount)))
                left -= amount
        for index, current in enumerate(inventory):
            if left > 0 and I.empty(current):
                amount = min(left, top)
                plan.append((index, I.with_count(item, amount)))
                left -= amount
        if left > 0:
            return False
        for index, value in plan:
            inventory[index] = value
        return True

    def on_entity_added(self, args):
        if self.capture and args.get('engineTypeStr') == 'minecraft:item':
            position, dimension, captured = self.capture
            point = (args.get('posX', 0), args.get('posY', 0), args.get('posZ', 0))
            center = tuple(v + .5 for v in position)
            if args.get('dimensionId') == dimension and R.distance(point, center) < 2:
                captured.append(args['id'])
