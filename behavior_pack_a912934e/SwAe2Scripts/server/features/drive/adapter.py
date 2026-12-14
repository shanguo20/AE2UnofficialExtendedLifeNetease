# -*- coding: utf-8 -*-
"""驱动器适配器：drive_cells -> 10 个元件槽。"""
from SwAe2Scripts.server.container.adapter import ContainerAdapter
from SwAe2Scripts.server.storage.container_io import Ae2Container
from SwAe2Scripts.common import cell_util, item_util


class DriveAdapter(ContainerAdapter):

    def getSlotByCollection(self, collectionName, collectionIndex):
        if collectionName == "drive_cells" and collectionIndex is not None:
            index = int(collectionIndex)
            if 0 <= index < 10:
                return index
        return None

    def readCell(self, slot):
        cells = Ae2Container.readDriveCells(self.blockPos, self.dimension)
        if slot < 0 or slot >= len(cells):
            return None
        return item_util.cleanItem(cells[slot])

    def writeCell(self, slot, item):
        cells = Ae2Container.readDriveCells(self.blockPos, self.dimension)
        while len(cells) <= slot:
            cells.append(None)
        clean = item_util.cleanItem(item)
        if cell_util.isCell(clean):
            clean = cell_util.refreshTips(clean, Ae2Container.itemDisplayName)
        cells[slot] = clean
        Ae2Container.writeDriveCells(self.blockPos, self.dimension, cells)

    def canPut(self, slot, item):
        return cell_util.isCell(item)

    def getSlotCapacity(self, slot):
        return 1

    def onChanged(self, slot):
        self.server.updateDriveStates(self.blockPos, self.dimension)
        self.server.uiBridge.notifyDriveChanged(self.playerId, self.blockPos, self.dimension)

    def onBagChanged(self):
        self.server.uiBridge.notifyBagChanged(self.playerId)

    def getTargetSlots(self, item):
        if cell_util.isCell(item):
            return list(range(10))
        return None
