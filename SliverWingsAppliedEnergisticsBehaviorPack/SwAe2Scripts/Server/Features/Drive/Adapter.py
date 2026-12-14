# -*- coding: utf-8 -*-
"""驱动器适配器：drive_cells -> 10 个元件槽。"""
from SwAe2Scripts.Server.Container.Adapter import ContainerAdapter
from SwAe2Scripts.Server.Storage.ContainerIO import ContainerIO
from SwAe2Scripts.Common import CellUtil, ItemUtil


class DriveAdapter(ContainerAdapter):

    def getSlotByCollection(self, collectionName, collectionIndex):
        if collectionName == "drive_cells" and collectionIndex is not None:
            index = int(collectionIndex)
            if 0 <= index < 10:
                return index
        return None

    def readCell(self, slot):
        cells = ContainerIO.readDriveCells(self.blockPos, self.dimension)
        if slot < 0 or slot >= len(cells):
            return None
        return ItemUtil.cleanItem(cells[slot])

    def writeCell(self, slot, item):
        cells = ContainerIO.readDriveCells(self.blockPos, self.dimension)
        while len(cells) <= slot:
            cells.append(None)
        clean = ItemUtil.cleanItem(item)
        if CellUtil.isCell(clean):
            clean = CellUtil.refreshTips(clean, ContainerIO.itemDisplayName)
        cells[slot] = clean
        ContainerIO.writeDriveCells(self.blockPos, self.dimension, cells)

    def canPut(self, slot, item):
        return CellUtil.isCell(item)

    def getSlotCapacity(self, slot):
        return 1

    def onChanged(self, slot):
        self.server.updateDriveStates(self.blockPos, self.dimension)
        self.server.uiBridge.notifyDriveChanged(self.playerId, self.blockPos, self.dimension)

    def onBagChanged(self):
        self.server.uiBridge.notifyBagChanged(self.playerId)

    def getTargetSlots(self, item):
        if CellUtil.isCell(item):
            return list(range(10))
        return None
