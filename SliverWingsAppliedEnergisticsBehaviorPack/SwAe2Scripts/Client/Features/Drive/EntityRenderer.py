# -*- coding: utf-8 -*-
"""驱动器方块实体模型：把槽位数据转成 Molang 变量。"""
import mod.client.extraClientApi as clientApi

DRIVE_BLOCK = "sw_ae2:drive"


class DriveEntityRenderer(object):

    def __init__(self, levelId, clientSystem):
        self.levelId = levelId
        self.clientSystem = clientSystem
        componentFactory = clientApi.GetEngineCompFactory()
        self.blockInfoComponent = componentFactory.CreateBlockInfo(levelId)
        self.gameComponent = componentFactory.CreateGame(levelId)
        self.variableCache = {}
        self.retryCount = {}

    def onLoaded(self, args):
        if args.get("blockName") != DRIVE_BLOCK:
            return
        position = (args.get("posX"), args.get("posY"), args.get("posZ"))
        print("[DriveRenderer] loaded pos=%r" % (position,))
        self.variableCache.pop(position, None)
        self.retryCount.pop(position, None)
        self.requestVisual(position)
        for delay in (0.3, 1.0):
            self.gameComponent.AddTimer(delay, lambda: self.requestVisual(position))
        for delay in (0.05, 0.25, 0.7, 1.4):
            self.gameComponent.AddTimer(delay, lambda: self.refresh(position))

    def onRemove(self, args):
        if args.get("blockName") != DRIVE_BLOCK:
            return
        position = (args.get("posX"), args.get("posY"), args.get("posZ"))
        self.variableCache.pop(position, None)
        self.retryCount.pop(position, None)

    def onVisual(self, args):
        position = tuple(args.get("pos") or (0, 0, 0))
        types = args.get("types") or ""
        levels = args.get("levels") or ""
        print("[DriveRenderer] visual pos=%r types=%r levels=%r" % (position, types, levels))
        self.applyData(position, types, levels)

    def requestVisual(self, position):
        dimension = self.gameComponent.GetCurrentDimension()
        print("[DriveRenderer] request pos=%r dim=%r" % (position, dimension))
        self.clientSystem.NotifyToServer("Ae2DriveVisualRequest", {"pos": position, "dim": dimension})

    def refresh(self, position):
        self.variableCache.pop(position, None)
        self.readAndApply(position)

    def readAndApply(self, position):
        data = self.blockInfoComponent.GetBlockEntityData(position)
        if not data:
            print("[DriveRenderer] read pos=%r data=None" % (position,))
            return
        types = data.get("slot_types") or ""
        levels = data.get("slot_levels") or ""
        print("[DriveRenderer] read pos=%r types=%r levels=%r" % (position, types, levels))
        self.applyData(position, types, levels)

    def applyData(self, position, slotTypesText, slotLevelsText):
        cacheKey = slotTypesText + "|" + slotLevelsText
        if self.variableCache.get(position) == cacheKey:
            return
        slotTypes = slotTypesText.split(",")
        slotLevels = slotLevelsText.split(",")
        failed = []
        for index in range(10):
            slotType = int(slotTypes[index]) if index < len(slotTypes) and slotTypes[index] else 0
            capacityLevel = int(slotLevels[index]) if index < len(slotLevels) and slotLevels[index] else 0
            if not self.blockInfoComponent.SetBlockEntityMolangValue(
                    position, "variable.slot%d_type" % (index + 1), slotType):
                failed.append("type%d" % (index + 1))
            if not self.blockInfoComponent.SetBlockEntityMolangValue(
                    position, "variable.slot%d_level" % (index + 1), capacityLevel):
                failed.append("level%d" % (index + 1))
        print("[DriveRenderer] apply pos=%r failed=%r" % (position, failed))
        if not failed:
            self.variableCache[position] = cacheKey
            self.retryCount.pop(position, None)
            return
        count = self.retryCount.get(position, 0)
        if count >= 5:
            return
        self.retryCount[position] = count + 1
        self.gameComponent.AddTimer(0.2, lambda: self.applyData(
            position, slotTypesText, slotLevelsText))
