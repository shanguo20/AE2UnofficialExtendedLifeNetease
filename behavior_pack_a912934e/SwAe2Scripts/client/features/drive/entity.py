# -*- coding: utf-8 -*-
"""驱动器方块实体模型：把槽位数据转成 Molang 变量。

同步策略：
- 方块实体加载时读一次持久化数据
- 服务端数据变化时发 Ae2DriveVisual
- 设置失败（区块还没加载好/模型还没初始化）时短延迟重试
- 缓存只在全部设置成功后更新，避免“以为同步了其实没设上”
"""
import mod.client.extraClientApi as clientApi

DRIVE_BLOCK = "sw_ae2:drive"


class DriveEntityRenderer(object):

    def __init__(self, levelId):
        self.levelId = levelId
        factory = clientApi.GetEngineCompFactory()
        self.dataComp = factory.CreateBlockEntityData(levelId)
        self.blockInfoComp = factory.CreateBlockInfo(levelId)
        self.gameComp = factory.CreateGame(levelId)
        self.cache = {}
        self.retryCount = {}

    def onLoaded(self, args):
        if args.get("blockName") != DRIVE_BLOCK:
            return
        pos = (args.get("posX"), args.get("posY"), args.get("posZ"))
        self.cache.pop(pos, None)
        self.retryCount.pop(pos, None)
        self.gameComp.AddTimer(0.05, lambda: self.readAndApply(pos))

    def onRemove(self, args):
        if args.get("blockName") != DRIVE_BLOCK:
            return
        pos = (args.get("posX"), args.get("posY"), args.get("posZ"))
        self.cache.pop(pos, None)
        self.retryCount.pop(pos, None)

    def onVisual(self, args):
        pos = tuple(args.get("pos") or (0, 0, 0))
        self.applyData(pos, args.get("types") or "", args.get("levels") or "")

    def readAndApply(self, pos):
        data = self.dataComp.GetBlockEntityData(pos)
        if not data:
            return
        self.applyData(pos, data["slot_types"] or "", data["slot_levels"] or "")

    def applyData(self, pos, types, levels):
        key = types + "|" + levels
        if self.cache.get(pos) == key:
            return
        typeList = types.split(",")
        levelList = levels.split(",")
        success = True
        for i in range(10):
            slotType = int(typeList[i]) if i < len(typeList) and typeList[i] else 0
            level = int(levelList[i]) if i < len(levelList) and levelList[i] else 0
            if not self.blockInfoComp.SetBlockEntityMolangValue(
                    pos, "variable.slot%d_type" % (i + 1), slotType):
                success = False
            if not self.blockInfoComp.SetBlockEntityMolangValue(
                    pos, "variable.slot%d_level" % (i + 1), level):
                success = False
        if success:
            self.cache[pos] = key
            self.retryCount.pop(pos, None)
            return
        count = self.retryCount.get(pos, 0)
        if count >= 5:
            return
        self.retryCount[pos] = count + 1
        self.gameComp.AddTimer(0.2, lambda: self.applyData(pos, types, levels))
