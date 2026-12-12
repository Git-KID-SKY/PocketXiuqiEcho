# -*- coding: utf-8 -*-
"""所有时间（tick，30 tick = 1 秒）和距离常数集中在这里，代码里不再直接写数字。"""

TICK_RATE = 30

# 面板
PANEL_HEARTBEAT = 60       # 客户端面板打开时多久发一次心跳
PANEL_TIMEOUT = 180        # 服务端多久没收到心跳就认为面板已关
PANEL_SNAPSHOT_EVERY = 60  # 面板打开时服务端定期推送一次完整数据

# 输入
REQUEST_THROTTLE = 3       # 同一玩家两次请求的最小间隔
LONG_PRESS = 14            # 手持公仔按住多久算长按

# 伙伴
STARTER_RETRY = 100        # 开局公仔背包满时多久重试一次
ENTITY_CHECK_EVERY = 30    # 多久检查一次伙伴实体是否还在
