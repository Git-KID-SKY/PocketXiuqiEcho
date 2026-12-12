# -*- coding: utf-8 -*-
"""服务端功能模块清单。新增功能：写一个 Feature 子类，加到 FEATURES 里。

顺序即初始化、tick 和 snapshot 的顺序。
"""
from .companion import CompanionFeature
from .doll import DollFeature
from .panel import PanelFeature
from .inventory import InventoryFeature, EquipmentFeature
from .work import WorkFeature
from .supply import SupplyFeature
from .appearance import AppearanceFeature
from .settings import SettingsFeature
from .behavior import BehaviorFeature
from .health import HealthFeature
from .interact import InteractFeature
from .placeholders import PLACEHOLDERS

FEATURES = [DollFeature, CompanionFeature, PanelFeature, InventoryFeature, EquipmentFeature, WorkFeature, SupplyFeature,
            AppearanceFeature, SettingsFeature, BehaviorFeature,
            HealthFeature, InteractFeature] + PLACEHOLDERS
