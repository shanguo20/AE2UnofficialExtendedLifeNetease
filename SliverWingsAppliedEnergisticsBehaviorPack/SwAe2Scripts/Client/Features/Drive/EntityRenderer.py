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
        componentFactory = clientApi.GetEngineCompFactory()
        self.blockInfoComponent = componentFactory.CreateBlockInfo(levelId)
        self.gameComponent = componentFactory.CreateGame(levelId)
        self.variableCache = {}
        self.retryCount = {}

    def onLoaded(self, args):
        if args.get("blockName") != DRIVE_BLOCK:
            return
        position = (args.get("posX"), args.get("posY"), args.get("posZ"))
        self.variableCache.pop(position, None)
        self.retryCount.pop(position, None)
        self.gameComponent.AddTimer(0.05, lambda: self.readAndApply(position))

    def onRemove(self, args):
        if args.get("blockName") != DRIVE_BLOCK:
            return
        position = (args.get("posX"), args.get("posY"), args.get("posZ"))
        self.variableCache.pop(position, None)
        self.retryCount.pop(position, None)

    def onVisual(self, args):
        position = tuple(args.get("pos") or (0, 0, 0))
        self.applyData(position, args.get("types") or "", args.get("levels") or "")

    def readAndApply(self, position):
        data = self.blockInfoComponent.GetBlockEntityData(position)
        if not data:
            return
        self.applyData(position, data.get("slot_types") or "", data.get("slot_levels") or "")

    def applyData(self, position, slotTypesText, slotLevelsText):
        cacheKey = slotTypesText + "|" + slotLevelsText
        if self.variableCache.get(position) == cacheKey:
            return
        slotTypes = slotTypesText.split(",")
        slotLevels = slotLevelsText.split(",")
        allSucceeded = True
        for index in range(10):
            slotType = int(slotTypes[index]) if index < len(slotTypes) and slotTypes[index] else 0
            capacityLevel = int(slotLevels[index]) if index < len(slotLevels) and slotLevels[index] else 0
            if not self.blockInfoComponent.SetBlockEntityMolangValue(
                    position, "variable.slot%d_type" % (index + 1), slotType):
                allSucceeded = False
            if not self.blockInfoComponent.SetBlockEntityMolangValue(
                    position, "variable.slot%d_level" % (index + 1), capacityLevel):
                allSucceeded = False
        if allSucceeded:
            self.variableCache[position] = cacheKey
            self.retryCount.pop(position, None)
            return
        count = self.retryCount.get(position, 0)
        if count >= 5:
            return
        self.retryCount[position] = count + 1
        self.gameComponent.AddTimer(0.2, lambda: self.applyData(
            position, slotTypesText, slotLevelsText))
