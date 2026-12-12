# -*- coding: utf-8 -*-
"""伙伴干活的纯规则（不调用引擎）：可采方块、敌对/可狩猎生物、工具磨损、采掘几何、树木识别。

从旧版 BP/companion 的 work_rules.py、mining_navigation.py、forestry.py、navigation_rules.py 移植，规则不变。
"""
from __future__ import division
import math
from ...common.util import item_name
from .. import items as I
from ..placement import PASSABLE

# ---- 范围和时间（tick，30 = 1 秒） ----
SEARCH_RADIUS = 12        # 找目标的水平半径
WORK_LEASH = 18           # 跟随类工作离主人最远多少格就放弃目标
TARGET_RETRY = 300        # 走不到/打不到的目标多久之后再试
JOB_TIMEOUT = 900         # 一次任务最长多久

# ---- 物品 ----
def enchant(item, identity):
    return max([int(v[1]) for v in (item or {}).get('enchantData', []) if int(v[0]) == identity] or [0])


def wear(item, maximum, random_value):
    """耐久 -1（耐久附魔按几率免扣）。用坏返回 None。durability 是剩余耐久。"""
    result = I.normalize(item)
    remaining = int(result.get('durability', maximum))
    if random_value < 1.0 / (enchant(item, 17) + 1):
        remaining -= 1
    if remaining <= 0:
        return None
    result['durability'] = remaining
    tag = (result.get('userData') or {}).get('Damage')
    if isinstance(tag, dict) and '__value__' in tag:
        tag['__value__'] = max(0, maximum - remaining)
    return result


def broken(item, maximum):
    return I.empty(item) or int(item.get('durability', maximum)) <= 0


def in_front(origin, yaw, source):
    dx, dz = source[0] - origin[0], source[2] - origin[2]
    length = math.hypot(dx, dz)
    if length < .01:
        return False
    radians = math.radians(yaw)
    return (-math.sin(radians) * dx + math.cos(radians) * dz) / length >= .5


# ---- 生物 ----
HOSTILE = frozenset('minecraft:' + name for name in (
    'zombie', 'husk', 'drowned', 'skeleton', 'stray', 'bogged', 'wither_skeleton', 'creeper', 'spider', 'cave_spider',
    'slime', 'magma_cube', 'witch', 'pillager', 'vindicator', 'evocation_illager', 'evoker', 'ravager', 'vex',
    'blaze', 'ghast', 'phantom', 'silverfish', 'endermite', 'guardian', 'elder_guardian', 'hoglin', 'zoglin',
    'piglin_brute', 'shulker', 'breeze', 'wither', 'ender_dragon', 'warden', 'zombie_villager'))
HUNTABLE = frozenset('minecraft:' + name for name in ('cow', 'pig', 'sheep', 'chicken', 'rabbit', 'mooshroom', 'goat'))

# ---- 方块 ----
TOOL_NAMES = {'pickaxe': u'镐', 'axe': u'斧', 'shovel': u'铲'}
MINING = {}
for _name in ('stone', 'cobblestone', 'mossy_cobblestone', 'deepslate', 'cobbled_deepslate', 'netherrack',
              'end_stone', 'sandstone', 'red_sandstone', 'basalt', 'blackstone', 'tuff', 'calcite', 'coal_ore',
              'nether_quartz_ore', 'quartz_ore', 'nether_gold_ore', 'andesite', 'granite', 'diorite',
              'polished_basalt', 'smooth_basalt', 'dripstone_block'):
    MINING['minecraft:' + _name] = ('pickaxe', 0)
for _name in ('iron_ore', 'copper_ore', 'lapis_ore'):
    MINING['minecraft:' + _name] = ('pickaxe', 1)
for _name in ('gold_ore', 'diamond_ore', 'emerald_ore', 'redstone_ore', 'lit_redstone_ore'):
    MINING['minecraft:' + _name] = ('pickaxe', 2)
for _name in ('obsidian', 'crying_obsidian', 'ancient_debris'):
    MINING['minecraft:' + _name] = ('pickaxe', 3)
for _key, _rule in list(MINING.items()):
    if _key.endswith('_ore') and 'nether_' not in _key and 'quartz' not in _key:
        MINING[_key.replace('minecraft:', 'minecraft:deepslate_')] = _rule
for _name in ('log', 'log2', 'oak_log', 'spruce_log', 'birch_log', 'jungle_log', 'acacia_log', 'dark_oak_log',
              'mangrove_log', 'cherry_log', 'crimson_stem', 'warped_stem'):
    MINING['minecraft:' + _name] = ('axe', 0)
for _name in ('dirt', 'grass', 'grass_block', 'sand', 'gravel', 'clay', 'snow', 'snow_layer', 'soul_sand',
              'soul_soil', 'mud'):
    MINING['minecraft:' + _name] = ('shovel', 0)

NATURAL_STONE = frozenset('minecraft:' + name for name in (
    'stone', 'granite', 'diorite', 'andesite', 'deepslate', 'tuff', 'calcite',
    'netherrack', 'end_stone', 'basalt', 'smooth_basalt', 'blackstone', 'dripstone_block'))
FLUIDS = frozenset('minecraft:' + name for name in (
    'water', 'flowing_water', 'lava', 'flowing_lava', 'bubble_column', 'powder_snow'))
WATER = ('minecraft:water', 'minecraft:flowing_water')
FALLING = frozenset(('minecraft:sand', 'minecraft:gravel', 'minecraft:concrete_powder'))
PROTECTED_WORDS = ('chest', 'barrel', 'furnace', 'hopper', 'dispenser', 'dropper', 'shulker',
                   'spawner', 'command_block', 'portal', 'structure_block', 'jigsaw')


def mining_tool_error(info, kind, tier):
    """装备的工具挖不了这种方块时的原因；能挖返回 None。"""
    if not info:
        return u'先在背包页给它装备工具。'
    if info.get('itemType') != kind:
        return u'这种方块需要%s。' % TOOL_NAMES[kind]
    level = info.get('itemTierLevel')
    if level is None or level < 0:
        return u'读不出这把工具的等级，换一把原版%s试试。' % TOOL_NAMES[kind]
    if level < tier:
        return u'这种方块至少需要%s%s。' % ((u'木', u'石', u'铁', u'钻石')[tier], TOOL_NAMES[kind])
    return None


# ---- 采掘几何 ----
REACH = 2.1             # 伙伴挥工具能够到的距离
SEARCH_BUDGET = 24      # 一次搜索最多仔细检查几个方块
STAND_BUDGET = 32       # 一个方块最多试几个站位
SCAN_TICKS = 90         # 方块扫描结果缓存多久
OPENING_LIMIT = 2       # 为了够到矿石最多先挖开几层天然石头
OPENING_BREAK_LIMIT = 4
STAIR_DEPTH = 8         # 最多往下挖几级台阶
CARDINAL = ((1, 0), (-1, 0), (0, 1), (0, -1))
SIDES = ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, -1, 0), (0, 0, 1), (0, 0, -1))


def squared(a, b):
    return sum((a[i] - b[i]) ** 2 for i in range(3))


def natural(block):
    name = (block or {}).get('name')
    return name in NATURAL_STONE and (name != 'minecraft:stone' or block.get('aux', 0) in (0, 1, 3, 5))


def ore(block):
    name = (block or {}).get('name', '')
    return name.endswith('_ore') or name == 'minecraft:ancient_debris'


def soil(block):
    return (block or {}).get('name') in ('minecraft:dirt', 'minecraft:grass', 'minecraft:grass_block')


def neighbours(block):
    return [tuple(block[i] + delta[i] for i in range(3)) for delta in SIDES]


def exposed(get, block):
    return any((get(p) or {}).get('name') in PASSABLE for p in neighbours(block))


def hazard(get, block):
    """挖开会放出液体、让沙砾掉下来，或者挨着容器/功能方块。"""
    for p in neighbours(block):
        value = get(p)
        if not value:
            return True
        name = value.get('name', '')
        if name in FLUIDS or any(word in name for word in PROTECTED_WORDS):
            return True
        if p[1] > block[1] and name in FALLING:
            return True
    return False


def face(eye, block):
    """瞄准离眼睛最近的那个面（稍微往里一点）。"""
    return tuple(max(block[i] + .03, min(block[i] + .97, eye[i])) for i in range(3))


def stand_cells(block, position):
    points = []
    for dx in range(-2, 3):
        for dz in range(-2, 3):
            if dx == 0 and dz == 0:
                continue
            for dy in (-1, 0, 1):
                p = (block[0] + .5 + dx, float(block[1] + dy), block[2] + .5 + dz)
                eye = (p[0], p[1] + .65, p[2])
                if abs(p[1] - position[1]) <= 4 and squared(eye, face(eye, block)) <= REACH ** 2:
                    points.append(p)
    return sorted(points, key=lambda p: (squared(p, position), abs(p[1] - position[1])))


def stair_step(get, origin, direction):
    """往 direction 下一级台阶：落脚点下面是实心天然方块，要挖开的两格都是天然方块。"""
    x, y, z = origin
    dx, dz = direction
    landing = (x + dx, y - 1, z + dz)
    support = get((landing[0], landing[1] - 1, landing[2]))
    if not (natural(support) or soil(support) or ore(support)):
        return None
    blocks = []
    for height in (1, 0):
        cell = (landing[0], landing[1] + height, landing[2])
        block = get(cell)
        if (block or {}).get('name') in PASSABLE:
            continue
        if not (natural(block) or soil(block) or ore(block)) or hazard(get, cell):
            return None
        blocks.append(cell)
    return landing, blocks


def shallow_routes(get, goal, maximum=OPENING_LIMIT):
    """为了够到埋着的矿石，最多穿过 maximum 格天然石头的路线（外层在前）。"""
    queue = [(tuple(goal), [])]
    seen = set([tuple(goal)])
    routes = []
    while queue:
        point, path = queue.pop(0)
        if len(path) >= maximum:
            continue
        for candidate in neighbours(point):
            if candidate in seen:
                continue
            seen.add(candidate)
            if not natural(get(candidate)) or hazard(get, candidate):
                continue
            branch = [candidate] + path
            if exposed(get, candidate):
                routes.append(branch)
            queue.append((candidate, branch))
    for dx, dz in CARDINAL:
        for depth in range(1, maximum + 1):
            lower = (goal[0] + dx * depth, goal[1], goal[2] + dz * depth)
            upper = (lower[0], lower[1] + 1, lower[2])
            if ((get(lower) or {}).get('name') in PASSABLE and natural(get(upper)) and
                    not hazard(get, upper) and exposed(get, upper)):
                routes.append([upper])
    return routes


def break_ticks(seconds):
    if not isinstance(seconds, (int, float)) or math.isnan(seconds) or math.isinf(seconds):
        return None
    if seconds < 0 or seconds > 25:
        return None
    return max(6, int(math.ceil(seconds * 30)))


def palette_position(index, volume, start):
    """GetBlockPaletteBetweenPos 的扁平下标 -> 坐标（volume 是 Z,X,Y）。"""
    depth, width, _height = volume
    return (start[0] + (index % (width * depth)) // depth,
            start[1] + index // (width * depth), start[2] + index % depth)


# ---- 树 ----
SPECIES = ('oak', 'spruce', 'birch', 'jungle', 'acacia', 'dark_oak', 'mangrove', 'cherry')
TREE_SOIL = ('minecraft:dirt', 'minecraft:grass', 'minecraft:grass_block', 'minecraft:podzol',
             'minecraft:mycelium', 'minecraft:rooted_dirt', 'minecraft:mud')


def species(block, leaf=False):
    name = (block or {}).get('name', '').replace('minecraft:', '')
    value = int((block or {}).get('aux', 0))
    if leaf and value & 4:
        return None  # 玩家放的树叶不算活树
    if name == ('leaves' if leaf else 'log'):
        return SPECIES[value & 3]
    if name == ('leaves2' if leaf else 'log2'):
        return SPECIES[4 + (value & 1)]
    suffix = '_leaves' if leaf else '_log'
    if name.endswith(suffix) and name[:-len(suffix)] in SPECIES:
        return name[:-len(suffix)]
    return None


def discover_tree(get, point):
    """长在土上、有树冠的天然小树：返回 {'base','species','logs'}；太大或连成片返回 None。"""
    point = tuple(point)
    kind = species(get(point))
    if not kind:
        return None
    root = point
    for _ in range(25):
        below = (root[0], root[1] - 1, root[2])
        if species(get(below)) != kind:
            break
        root = below
    if (get((root[0], root[1] - 1, root[2])) or {}).get('name') not in TREE_SOIL:
        return None
    queue = [root]
    seen = set()
    logs = []
    while queue:
        p = queue.pop()
        if p in seen:
            continue
        seen.add(p)
        if species(get(p)) != kind:
            continue
        if abs(p[0] - root[0]) > 4 or abs(p[2] - root[2]) > 4 or not 0 <= p[1] - root[1] <= 24:
            return None
        logs.append(p)
        if len(logs) > 96:
            return None
        for dx, dy, dz in SIDES:
            queue.append((p[0] + dx, p[1] + dy, p[2] + dz))
    if len(logs) < 3 or max(p[1] for p in logs) - root[1] < 2:
        return None
    canopy = set()
    for p in logs:
        if p[1] < root[1] + 2:
            continue
        for dx, dy, dz in ((1, 0, 0), (-1, 0, 0), (0, 1, 0), (0, 0, 1), (0, 0, -1),
                           (2, 0, 0), (-2, 0, 0), (0, 0, 2), (0, 0, -2)):
            q = (p[0] + dx, p[1] + dy, p[2] + dz)
            if species(get(q), True) == kind:
                canopy.add(q)
    if len(canopy) < 4:
        return None
    ordered = sorted(logs, key=lambda p: (p[1], abs(p[0] - root[0]) + abs(p[2] - root[2])))
    return {'base': list(root), 'species': kind, 'logs': [list(p) for p in ordered]}


def is_sapling(item, kind):
    name = item_name(item)
    value = I.aux(item)
    return not I.empty(item) and (
        name == 'minecraft:' + kind + '_sapling' or
        name == 'minecraft:sapling' and kind in SPECIES[:6] and (value & 7) == SPECIES.index(kind) or
        kind == 'mangrove' and name == 'minecraft:mangrove_propagule')


# ---- 种田 ----
SEEDS = {'minecraft:wheat_seeds': 'minecraft:wheat', 'minecraft:beetroot_seeds': 'minecraft:beetroot',
         'minecraft:carrot': 'minecraft:carrots', 'minecraft:potato': 'minecraft:potatoes'}
CROPS = frozenset(SEEDS.values())
FARM_SOIL = ('minecraft:dirt', 'minecraft:grass', 'minecraft:grass_block', 'minecraft:farmland')


def distance(a, b):
    return math.sqrt(squared(a, b))
