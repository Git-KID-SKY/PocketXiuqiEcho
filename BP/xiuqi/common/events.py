# -*- coding: utf-8 -*-
"""客户端和服务端之间的全部自定义事件。新增事件只在这里加名字。"""

# 客户端 -> 服务端
HELLO = 'Hello'          # 客户端就绪，请求身份和初始数据
REQUEST = 'Request'      # 所有玩家操作：{'action', 'op', 'params'}

# 服务端 -> 客户端
WELCOME = 'Welcome'      # 握手完成
SNAPSHOT = 'Snapshot'    # 伙伴的完整视图数据（见 server/snapshot.py）
RESULT = 'Result'        # 某次请求的结果：{'op', 'ok', 'message'}
OPEN_PANEL = 'OpenPanel'
CLOSE_PANEL = 'ClosePanel'
NOTICE = 'Notice'        # 屏幕提示文字
