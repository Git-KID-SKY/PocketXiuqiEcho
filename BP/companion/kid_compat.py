# -*- coding: utf-8 -*-
"""Optional link with KID 动作优化 NEXT. Every call is a no-op when it is absent.

When KID is loaded, the doll attachable switches to KID's first-person rig:
query.mod.ec_kid_loaded selects held_first_kid and the KID react/inspect/photo
controllers, which read KID's own query.mod.kid_next_* nodes on the owner.
"""
import traceback
import mod.client.extraClientApi as api

OPENAPI = 'KID_ORL_NEXT.OpenAPI'
SYSTEM = ('Qu_KID_ORL_NEXT', 'KID_ORL_NEXT::QLoaderSystem')


class KidCompat(object):
    def __init__(self, items):
        self.items = tuple(items)
        self.loaded = False
        self.whitelisted = False

    def refresh(self):
        try:
            self.loaded = bool(api.GetSystem(*SYSTEM))
        except Exception:
            self.loaded = False
        # KID treats non-vanilla items as "mod items" and skips its first-person
        # hold/inspect for them; the whitelist lets our doll use those rules.
        # ImportModule returns None until KID has finished loading, so retry.
        if self.loaded and not self.whitelisted:
            try:
                module = api.ImportModule(OPENAPI)
                if module:
                    module.addModItemWhitelist(*self.items)
                    self.whitelisted = True
            except Exception:
                traceback.print_exc()
                self.whitelisted = True
        return self.loaded
