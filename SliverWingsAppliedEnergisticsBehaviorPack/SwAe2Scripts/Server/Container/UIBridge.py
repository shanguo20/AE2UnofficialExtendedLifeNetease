# -*- coding: utf-8 -*-
"""容器 UI 桥：光标、选中、拖拽分配和 UI 生命周期。"""
from SwAe2Scripts.Common import Config, DragAllocation, ItemUtil
from SwAe2Scripts.Server.Network.Graph import MENetwork
from SwAe2Scripts.Server.Storage.ContainerIO import ContainerIO


class UIBridge(object):
    def __init__(self, server):
        self.server = server

    def notifyHeldChanged(self, playerId):
        held = self.server.held.get(playerId)
        self.server.NotifyToClient(playerId, "Ae2HeldChanged", {
            "item": held.get("item") if held else None,
            "source": held.get("source") if held else None,
        })
        opened = self.server.opened.get(playerId)
        if opened and opened.get("blockName") == Config.BLOCK_DRIVE:
            self.server.sendDriveData(playerId, opened.get("blockPos"), opened.get("dimension"))

    def notifySelected(self, playerId):
        self.server.NotifyToClient(playerId, "Ae2SelectedChanged", {
            "selected": self.server.selected.get(playerId),
        })

    def notifyBagChanged(self, playerId):
        self.server.NotifyToClient(playerId, "Ae2BagChanged", {})

    def notifyDriveChanged(self, playerId, pos, dimension):
        self.server.sendDriveData(playerId, pos, dimension)

    def handleDragAllocate(self, playerId, args, blockPos, dimension, blockName):
        service = self.server.containerService
        adapter = service.makeAdapter(blockName, playerId, blockPos, dimension)
        if adapter is None:
            return
        frozen = args.get("frozen") or {}
        candidates = args.get("candidates") or []
        if not frozen or not candidates:
            return
        result = DragAllocation.allocate(
            frozen.get("cursorKey"), candidates, frozen.get("item"),
            frozen.get("count", 0), 64, frozen.get("mode", DragAllocation.MODE_MOUSE))
        itemComp = self.server.getPlayerItemComp(playerId)
        for change in result.get("changes") or []:
            parsed = DragAllocation.parseSlotKey(change.get("slotKey"))
            if not parsed:
                continue
            item = change.get("item")
            if parsed[0] == "drive":
                adapter.writeCell(parsed[1], item)
            elif parsed[0] == "bag":
                index = parsed[1]
                if item:
                    itemComp.SpawnItemToPlayerInv(item, playerId, index)
                else:
                    itemComp.SetInvItemNum(index, 0)
        cursor = result.get("cursor")
        cursorItem = cursor.get("item") if cursor else None
        if frozen.get("mode") == DragAllocation.MODE_TOUCH:
            self.server.held.pop(playerId, None)
        elif cursorItem:
            self.server.held[playerId] = {"item": cursorItem, "from": None, "source": None}
        else:
            self.server.held.pop(playerId, None)
        adapter.onChanged(0)
        adapter.onBagChanged()
        self.notifyHeldChanged(playerId)

    def handleSelect(self, playerId, collectionName, collectionIndex, slot,
                     blockPos, dimension, blockName, args):
        service = self.server.containerService
        adapter = service.makeAdapter(blockName, playerId, blockPos, dimension)
        if adapter is None:
            return
        selected = self.server.selected.get(playerId)
        if not selected:
            if slot is not None:
                sourceItem = adapter.readCell(slot)
            else:
                bagIndex = service.bagIndex(collectionName, collectionIndex)
                sourceItem = service.bagItem(playerId, bagIndex) if bagIndex is not None else None
            if sourceItem:
                self.server.selected[playerId] = (collectionName, collectionIndex)
            self.notifySelected(playerId)
            return
        if selected == (collectionName, collectionIndex):
            self.server.selected.pop(playerId, None)
            self.notifySelected(playerId)
            return
        sourceCollection, sourceIndex = selected
        service.moveTouchTo(adapter, sourceCollection, sourceIndex,
                            collectionName, collectionIndex)
        self.server.selected.pop(playerId, None)
        self.notifySelected(playerId)



    def onSlotAction(self, args):
        if args.get("action") == "deposit":
            self.depositToNetwork(args.get("playerId"), tuple(args.get("blockPos") or (0, 0, 0)),
                                  args.get("dimension"))
            return
        self.server.lastSlotArgs[args.get("playerId")] = args
        self.server.containerService.onSlotAction(args)

    def depositToNetwork(self, playerId, pos, dim):
        net = MENetwork.netAt(dim, pos)
        if net is None:
            return
        held = self.server.held.get(playerId)
        if held:
            item = held["item"]
            moved = ContainerIO.putIntoNetwork(net, item)
            left = ItemUtil.countOf(item) - moved
            if left > 0:
                item["count"] = left
            else:
                self.server.held.pop(playerId, None)
            self.server.uiBridge.notifyHeldChanged(playerId)
            self.server.sendTerminalData(playerId)
            return
        selected = self.server.selected.get(playerId)
        if not selected:
            return
        sourceCollection, sourceIndex = selected
        index = self.server.containerService.bagIndex(sourceCollection, sourceIndex)
        if index is None:
            self.server.selected.pop(playerId, None)
            return
        item = self.server.containerService.bagItem(playerId, index)
        if not item:
            self.server.selected.pop(playerId, None)
            return
        moved = ContainerIO.putIntoNetwork(net, item)
        left = ItemUtil.countOf(item) - moved
        self.server.containerService.bagSetCount(playerId, index, left if left > 0 else 0)
        self.server.selected.pop(playerId, None)
        self.server.uiBridge.notifySelected(playerId)
        self.server.sendTerminalData(playerId)

    def onClose(self, args):
        playerId = args.get("__id__")
        self.server.viewers.pop(playerId, None)
        self.server.driveViewers.discard(playerId)
        opened = self.server.opened.pop(playerId, None)
        if self.server.held.get(playerId):
            dimension = opened.get("dimension") if opened else 0
            self.server.containerService.dropHeld(playerId, None, dimension)
        self.server.selected.pop(playerId, None)
