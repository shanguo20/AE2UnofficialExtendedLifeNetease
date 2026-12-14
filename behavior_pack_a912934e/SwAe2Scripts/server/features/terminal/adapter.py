# -*- coding: utf-8 -*-
"""终端适配器：terminal_grid 是网络虚拟物品列表。"""
from SwAe2Scripts.server.container.adapter import ContainerAdapter
from SwAe2Scripts.server.storage.container_io import Ae2Container
from SwAe2Scripts.common import item_util


class Ae2TerminalAdapter(ContainerAdapter):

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
        index = Ae2Container.buildIndex(network)
        if itemKey:
            return itemKey, index.get(itemKey)
        selected = self.server.selected.get(self.playerId)
        if selected and selected[0] == "terminal_grid":
            rows = Ae2Container.indexToList(index)
            if 0 <= selected[1] < len(rows):
                item = rows[selected[1]][0]
                itemKey = item_util.keyOf(item)
                return itemKey, index.get(itemKey)
        return None, None

    def network(self):
        import SwAe2Scripts.server.network.graph as graph
        return graph.MENetwork.netAt(self.dimension, self.blockPos)

    def readCell(self, slot):
        itemKey, row = self.getCurrentRow()
        self.lastItemKey = itemKey
        held = self.server.held.get(self.playerId)
        if held and itemKey and item_util.keyOf(held["item"]) != itemKey:
            return None
        if not row:
            return None
        item = item_util.cleanItem(row["item"])
        item["count"] = row["count"]
        return item

    def writeCell(self, slot, item):
        itemKey = item_util.keyOf(item) if item else self.getActionArgs().get("itemKey") or self.lastItemKey
        if not itemKey:
            return
        network = self.network()
        if network is None:
            return
        row = Ae2Container.buildIndex(network).get(itemKey)
        current = row["count"] if row else 0
        target = item_util.countOf(item) if item else 0
        if target < current:
            Ae2Container.takeFromNetwork(network, itemKey, current - target)
        elif target > current and item:
            delta = item_util.cleanItem(item)
            delta["count"] = target - current
            Ae2Container.putIntoNetwork(network, delta)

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
