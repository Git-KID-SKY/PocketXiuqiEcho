# -*- coding: utf-8 -*-
"""落点检查：从旧版 BP/companion/server.py（safe / near_spot / ground_spot）和
work.py（clear 视线检查）移植过来，规则不变。

  safe(position, dimension)        保守的站立检查，返回贴地后的落点或 None
  ground_spot(player, block)       对方块上表面使用公仔时的落点；不合格抛 Refused
  near_spot(player)                玩家身边找一个安全落点（面板放出、重进世界时用）
  facing_yaw(player, position)     伙伴生成时面朝主人的 yaw
"""
from __future__ import division
import math
import mod.server.extraServerApi as api
from ..common.errors import Refused
from ..common.util import distance

Factory = api.GetEngineCompFactory()
Enum = api.GetMinecraftEnum()

# 头顶和身体所在格允许的方块（旧版 navigation_rules.PASSABLE）
PASSABLE = frozenset('minecraft:' + name for name in (
    'air', 'cave_air', 'snow_layer', 'short_grass', 'tallgrass', 'tall_grass', 'fern', 'large_fern',
    'yellow_flower', 'red_flower', 'dandelion', 'poppy', 'oxeye_daisy', 'azure_bluet',
    'cornflower', 'allium', 'blue_orchid', 'lily_of_the_valley', 'orange_tulip',
    'pink_tulip', 'red_tulip', 'white_tulip', 'double_plant', 'sunflower', 'lilac',
    'rose_bush', 'peony', 'deadbush', 'dead_bush', 'pink_petals', 'torchflower'))
# 脚下不能是这些
LIQUIDS = ('minecraft:air', 'minecraft:water', 'minecraft:flowing_water', 'minecraft:lava', 'minecraft:flowing_lava')
UNSAFE_WORDS = ('cactus', 'magma', 'fire', 'campfire', 'fence', 'wall', 'slab', 'stairs', 'leaves',
                'glass_pane', 'door', 'trapdoor', 'berry', 'powder_snow')
# 视线检查时可以穿过的方块
SEE_THROUGH = ('minecraft:water', 'minecraft:flowing_water')
CORNERS = ((-.23, -.23), (-.23, .23), (.23, -.23), (.23, .23))  # 伙伴体型的四个角
HEADROOM = 2
SNAP = .35            # 脚离地面超过这个距离就不贴地，直接拒绝
EYE_HEIGHT = 1.62
REACH = 5.0           # 对地面使用公仔的最远距离
# 身边候选位置（右侧偏移, 前后偏移；负数在身后），按顺序取第一个安全的
NEAR_OFFSETS = ((1, -1.6), (-1, -1.6), (1.4, 0), (-1.4, 0), (0, -2))


class Placement(object):
    def __init__(self, level):
        self.level = level
        self.properties = {}  # 方块名 -> GetBlockBasicInfo 结果

    def foot(self, entity):
        return Factory.CreatePos(entity).GetFootPos()

    def dimension(self, entity):
        return Factory.CreateDimension(entity).GetEntityDimensionId()

    def _solid(self, info, name):
        if name not in self.properties:
            self.properties[name] = info.GetBlockBasicInfo(name) or {}
        return self.properties[name].get('solid') is True

    def safe(self, position, dimension, headroom=HEADROOM):
        """保守的整格站立检查：四个角下面都是实心整块、不是危险/不完整方块，头顶留 headroom 格。"""
        info = Factory.CreateBlockInfo(self.level)
        x, y, z = position
        base_y = int(math.floor(y - .04))
        floor_y = base_y + 1
        if abs(y - floor_y) > SNAP:
            return None
        for dx, dz in CORNERS:
            bx, bz = int(math.floor(x + dx)), int(math.floor(z + dz))
            below = info.GetBlockNew((bx, base_y, bz), dimension)
            if not below:
                return None
            name = below.get('name', '')
            if not self._solid(info, name) or name in LIQUIDS:
                return None
            if any(word in name for word in UNSAFE_WORDS):
                return None
            for by in range(floor_y, floor_y + headroom):
                above = info.GetBlockNew((bx, by, bz), dimension)
                if not above or above.get('name') not in PASSABLE:
                    return None
        return (x, float(floor_y), z)

    def clear(self, dimension, start, end):
        """start 到 end 之间没有方块挡着（草、花、水不算）。"""
        length = distance(start, end)
        if length < .01:
            return True
        direction = tuple((end[i] - start[i]) / length for i in range(3))
        hits = api.getEntitiesOrBlockFromRay(dimension, tuple(start), direction, int(math.ceil(length)), True,
                                             Enum.RayFilterType.OnlyBlocks) or []
        for hit in hits:
            name = hit.get('identifier')
            if name in PASSABLE or name in SEE_THROUGH:
                continue
            if distance(start, hit.get('hitPos', end)) < length - .08:
                return False
        return True

    def ground_spot(self, player, block):
        """block: 被点击的方块坐标（只接受上表面）。"""
        point = (block[0] + .5, block[1] + 1.0, block[2] + .5)
        foot = self.foot(player)
        if distance(foot, point) > REACH:
            raise Refused(u'站近一点，再把它放出来。')
        dimension = self.dimension(player)
        position = self.safe(point, dimension)
        if not position:
            raise Refused(u'这里站不稳，换一块安全地面吧。')
        eye = (foot[0], foot[1] + EYE_HEIGHT, foot[2])
        if not self.clear(dimension, eye, (point[0], point[1] + .03, point[2])):
            raise Refused(u'落点被挡住了，换一块看得见的地面吧。')
        return position

    def near_spot(self, player):
        """玩家左后、右后、左、右、正后依次找安全落点；都不行返回 None。"""
        p = self.foot(player)
        yaw = math.radians(Factory.CreateRot(player).GetRot()[1])
        forward = (-math.sin(yaw), math.cos(yaw))
        right = (-math.cos(yaw), -math.sin(yaw))
        dimension = self.dimension(player)
        for side, back in NEAR_OFFSETS:
            point = (p[0] + right[0] * side + forward[0] * back, p[1], p[2] + right[1] * side + forward[1] * back)
            result = self.safe(point, dimension)
            if result:
                return result
        return None

    def facing_yaw(self, player, position):
        """生成时面朝主人；和主人几乎重合时沿用主人的朝向。"""
        owner = self.foot(player)
        yaw = Factory.CreateRot(player).GetRot()[1]
        if owner and math.hypot(owner[0] - position[0], owner[2] - position[2]) > .05:
            yaw = math.degrees(math.atan2(-(owner[0] - position[0]), owner[2] - position[2]))
        return yaw
