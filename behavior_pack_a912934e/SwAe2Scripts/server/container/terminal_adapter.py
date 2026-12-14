# -*- coding: utf-8 -*-
"""终端适配器：terminal_grid 是网络虚拟物品列表。"""
from SwAe2Scripts.server.container.adapter import ContainerAdapter
from SwAe2Scripts.server.storage.container_io import Ae2Container
from SwAe2Scripts.common import item_util
from mod_log import logger


class TerminalAdapter(ContainerAdapter):

    def __init__(self, serverSystem, playerId, blockPos, dimension, blockName):
        ContainerAdapter.__init__(self, serverSystem, playerId, blockPos, dimension, blockName)
        self.lastKey = None

    def getSlotByCollection(self, collectionName, collectionIndex):
        if collectionName == "terminal_grid":
            return int(collectionIndex)
        return None

    def _args(self):
        return self.server.lastSlotArgs.get(self.playerId) or {}

    def _currentRow(self):
        key = self._args().get("itemKey")
        net = self.network()
        if net is None:
            return None, None
        index = Ae2Container.buildIndex(net)
        if key:
            return key, index.get(key)
        selected = self.server.selected.get(self.playerId)
        if selected and selected[0] == "terminal_grid":
            rows = Ae2Container.indexToList(index)
            if 0 <= selected[1] < len(rows):
                item = rows[selected[1]][0]
                key = item_util.keyOf(item)
                return key, index.get(key)
        return None, None

    def network(self):
        import SwAe2Scripts.server.network.graph as graph
        return graph.MENetwork.netAt(self.dimension, self.blockPos)

    def readCell(self, slot):
        key, row = self._currentRow()
        self.lastKey = key
        held = self.server.held.get(self.playerId)
        if held and key and item_util.keyOf(held["item"]) != key:
            return None
        logger.info("[SwAe2Term] read key=%r row=%r" % (key, bool(row)))
        if not row:
            return None
        item = item_util.cleanItem(row["item"])
        item["count"] = row["count"]
        return item

    def writeCell(self, slot, item):
        key = item_util.keyOf(item) if item else self._args().get("itemKey") or self.lastKey
        if not key:
            return
        net = self.network()
        if net is None:
            return
        row = Ae2Container.buildIndex(net).get(key)
        current = row["count"] if row else 0
        target = item_util.countOf(item) if item else 0
        logger.info("[SwAe2Term] write key=%r current=%r target=%r" % (key, current, target))
        if target < current:
            Ae2Container.takeFromNetwork(net, key, current - target)
        elif target > current and item:
            delta = item_util.cleanItem(item)
            delta["count"] = target - current
            Ae2Container.putIntoNetwork(net, delta)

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
