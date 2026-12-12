# -*- coding: utf-8 -*-
"""标识符和存档键。所有 id 都只在这里出现一次。"""

NAMESPACE = 'xiuqi'
VERSION = '2.0.0'
SERVER = 'XiuqiServer'
CLIENT = 'XiuqiClient'

# 沿用旧包里已有的物品和实体定义（BP/RP 的 JSON），模型和动画以后再换。
ITEM_DOLL = 'echo:companion_doll'
ENTITY = 'echo:companion'

DEFAULT_NAME = u'小修齐'

# 记录格式版本。旧存档（echo_companion_*）不兼容，也不会被读取。
SCHEMA = 1
KEY_INDEX = 'xq_index'
KEY_RECORD = 'xq_record_'
KEY_OWNER = 'xq_owner'          # 挂在玩家实体上的持久身份
KEY_ENTITY_ID = 'xq_companion'  # 挂在伙伴实体上，用于重进世界后认领
DOLL_TAG = 'xq1:'               # 公仔物品 extraId 前缀

INVENTORY_SIZE = 27

# JSON UI：RP/ui/xiuqi_panel.json 的命名空间和屏幕名
UI_NAMESPACE = 'xiuqi'
UI_PANEL = 'xiuqi.main'
UI_PANEL_KEY = 'panel'
UI_RENAME = 'xiuqi.rename'      # 改名二级界面（从面板外观页 PushScreen）
UI_RENAME_KEY = 'rename'
