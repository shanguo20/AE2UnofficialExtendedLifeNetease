# -*- coding: utf-8 -*-
"""终端适配器：terminal_grid 是网络虚拟物品列表。"""
from SwAe2Scripts.Server.Container.Adapter import ContainerAdapter
from SwAe2Scripts.Server.Storage.ContainerIO import ContainerIO
from SwAe2Scripts.Common import ItemUtil


class TerminalAdapter(ContainerAdapter):

    def __init__(self, serverSystem, playerId, blockPos, dimension, blockName):
        ContainerAdapter.__init__(self, serverSystem, playerId, blockPos, dimension, blockName)
        self.lastItemKey = None

    def getSlotByCollection(self, collectionName, collectionIndex):
        if collectionName == "terminal_grid":
            return int(collectionIndex)
        return None

    def getActionArgs(self):
        return self.server.lastSlotArgs.get(self.playerId) or {}

    def getCurrentRow(self):
        itemKey = self.getActionArgs().get("itemKey")
        network = self.network()
        if network is None:
            return None, None
        index = ContainerIO.buildIndex(network)
        if itemKey:
            return itemKey, index.get(itemKey)
        selected = self.server.selected.get(self.playerId)
        if selected and selected[0] == "terminal_grid":
            rows = ContainerIO.indexToList(index)
            if 0 <= selected[1] < len(rows):
                item = rows[selected[1]][0]
                itemKey = ItemUtil.keyOf(item)
                return itemKey, index.get(itemKey)
        return None, None

    def network(self):
        import SwAe2Scripts.Server.Network.Graph as Graph
        return Graph.MENetwork.netAt(self.dimension, self.blockPos)

    def readCell(self, slot):
        itemKey, row = self.getCurrentRow()
        self.lastItemKey = itemKey
        held = self.server.held.get(self.playerId)
        if held and itemKey and ItemUtil.keyOf(held["item"]) != itemKey:
            return None
        if not row:
            return None
        item = ItemUtil.cleanItem(row["item"])
        item["count"] = row["count"]
        return item

    def writeCell(self, slot, item):
        itemKey = ItemUtil.keyOf(item) if item else self.getActionArgs().get("itemKey") or self.lastItemKey
        if not itemKey:
            return
        network = self.network()
        if network is None:
            return
        row = ContainerIO.buildIndex(network).get(itemKey)
        current = row["count"] if row else 0
        target = ItemUtil.countOf(item) if item else 0
        if target < current:
            ContainerIO.takeFromNetwork(network, itemKey, current - target)
        elif target > current and item:
            delta = ItemUtil.cleanItem(item)
            delta["count"] = target - current
            ContainerIO.putIntoNetwork(network, delta)

    def canPut(self, slot, item):
        return True

    def getSlotCapacity(self, slot):
        return 64

    def getTargetSlots(self, item):
        return [0]

    def onChanged(self, slot):
        self.server.sendTerminalData(self.playerId)

    def onBagChanged(self):
        self.server.uiBridge.notifyBagChanged(self.playerId)
