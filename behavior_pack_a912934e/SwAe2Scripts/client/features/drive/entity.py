# -*- coding: utf-8 -*-
"""驱动器方块实体模型：把槽位数据转成 Molang 变量。

不再每 tick 读方块实体：方块加载时读一次，之后由服务端
Ae2DriveVisual 事件推送变化。
"""
import mod.client.extraClientApi as clientApi

DRIVE_BLOCK = "sw_ae2:drive"


class DriveEntityRenderer(object):

    def __init__(self, levelId):
        self.levelId = levelId
        factory = clientApi.GetEngineCompFactory()
        self.dataComp = factory.CreateBlockEntityData(levelId)
        self.blockInfoComp = factory.CreateBlockInfo(levelId)
        self.cache = {}

    def onLoaded(self, args):
        if args.get("blockName") != DRIVE_BLOCK:
            return
        pos = (args.get("posX"), args.get("posY"), args.get("posZ"))
        data = self.dataComp.GetBlockEntityData(pos)
        if not data:
            return
        self.cache.pop(pos, None)
        self.applyData(pos, data["slot_types"] or "", data["slot_levels"] or "")

    def onRemove(self, args):
        if args.get("blockName") != DRIVE_BLOCK:
            return
        self.cache.pop((args.get("posX"), args.get("posY"), args.get("posZ")), None)

    def onVisual(self, args):
        self.applyData(tuple(args.get("pos") or (0, 0, 0)),
                       args.get("types") or "", args.get("levels") or "")

    def applyData(self, pos, types, levels):
        key = types + "|" + levels
        if self.cache.get(pos) == key:
            return
        self.cache[pos] = key
        typeList = types.split(",")
        levelList = levels.split(",")
        for i in range(10):
            slotType = int(typeList[i]) if i < len(typeList) and typeList[i] else 0
            level = int(levelList[i]) if i < len(levelList) and levelList[i] else 0
            self.blockInfoComp.SetBlockEntityMolangValue(
                pos, "variable.slot%d_type" % (i + 1), slotType)
            self.blockInfoComp.SetBlockEntityMolangValue(
                pos, "variable.slot%d_level" % (i + 1), level)
