# -*- coding: utf-8 -*-
"""SwAe2 服务端：网络、存储总线、输入/输出总线、物品终端。"""
import json
import math

import mod.server.extraServerApi as serverApi
from mod_log import logger

from SwAe2Scripts.Common import Config, ItemUtil, CellUtil
from SwAe2Scripts.Server.Storage.ContainerIO import ContainerIO
from SwAe2Scripts.Server.Network.Graph import MENetwork
from SwAe2Scripts.Common.NetworkRegistry import NetworkRegistry, FACE_DIR
from SwAe2Scripts.Server.Container.Service import ContainerService
from SwAe2Scripts.Server.Features.Drive.Adapter import DriveAdapter
from SwAe2Scripts.Server.Features.Terminal.Adapter import TerminalAdapter
from SwAe2Scripts.Common import DragAllocation

ServerSystemBase = serverApi.GetServerSystemCls()


def _log(msg, *args):
    try:
        logger.info("[SwAe2] " + (msg % args if args else msg))
    except Exception:
        pass


CABLE_STATE = {
    0: "sw_ae2:down_connection",
    1: "sw_ae2:up_connection",
    2: "sw_ae2:north_connection",
    3: "sw_ae2:south_connection",
    4: "sw_ae2:west_connection",
    5: "sw_ae2:east_connection",
}


class _UIBridge(object):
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


class ServerSystem(ServerSystemBase):

    def __init__(self, namespace, systemName):
        ServerSystemBase.__init__(self, namespace, systemName)
        self.levelId = serverApi.GetLevelId()
        self.compFactory = serverApi.GetEngineCompFactory()
        self.blockEntityComp = self.compFactory.CreateBlockEntityData(self.levelId)
        self.blockInfoComp = self.compFactory.CreateBlockInfo(self.levelId)
        self.blockStateComp = self.compFactory.CreateBlockState(self.levelId)
        self.gameComp = self.compFactory.CreateGame(self.levelId)
        self.itemComp = self.compFactory.CreateItem(self.levelId)
        self.engineCompFactory = self.compFactory
        self.gameComp = self.compFactory.CreateGame(self.levelId)
        self.minecraftEnum = serverApi.GetMinecraftEnum()
        self.networkComponent = serverApi.CreateComponent(
            self.levelId, Config.mod_name, Config.network_component_name)
        self.storageComponent = serverApi.CreateComponent(
            self.levelId, Config.mod_name, Config.storage_component_name)

        MENetwork.blockEntityComp = self.blockEntityComp
        MENetwork.blockComp = self.blockInfoComp
        NetworkRegistry.blockComp = self.blockInfoComp
        NetworkRegistry.blockEntityComp = self.blockEntityComp
        NetworkRegistry.blockStateComp = self.blockStateComp
        NetworkRegistry.registerBlockConnectFace(Config.BLOCK_CABLE, 0x3F)
        NetworkRegistry.registerBlockConnectFace(Config.BLOCK_CONTROLLER, 0x3F)
        NetworkRegistry.registerBlockConnectFace(Config.BLOCK_DRIVE, 0x3F)
        NetworkRegistry.registerBlockConnectFace(Config.BLOCK_TERMINAL, NetworkRegistry.backFaceMask)
        NetworkRegistry.registerBlockConnectFace(Config.BLOCK_IMPORT, NetworkRegistry.backFaceMask)
        NetworkRegistry.registerBlockConnectFace(Config.BLOCK_EXPORT, NetworkRegistry.backFaceMask)
        NetworkRegistry.registerBlockConnectFace(Config.BLOCK_STORAGE, NetworkRegistry.backFaceMask)
        ContainerIO.blockComponent = self.blockInfoComp
        ContainerIO.itemComponent = self.itemComp
        ContainerIO.blockEntityComponent = self.blockEntityComp
        ContainerIO.chestComponent = self.compFactory.CreateChestBlock(self.levelId)
        ContainerIO.playerPosFunc = self._playerPos
        ContainerIO.driveChanged = self.updateDriveStates

        self.gameTime = 0
        self.held = {}
        self.selected = {}
        self.opened = {}
        self.lastSlotArgs = {}
        self.uiBridge = _UIBridge(self)
        self.smelterUi = self.uiBridge
        self.containerService = ContainerService(self)
        self.containerService.registerAdapter(Config.BLOCK_DRIVE, DriveAdapter)
        self.containerService.registerAdapter(Config.BLOCK_TERMINAL, TerminalAdapter)
        self.viewers = {}
        self.driveViewers = set()
        self.useCooldown = {}
        self.cableRefreshing = set()
        self.cables = set()
        self.ListenEvents()

    def _playerPos(self, playerId):
        try:
            return self.compFactory.CreatePos(playerId).GetPos()
        except Exception:
            return (0, 0, 0)

    def ListenEvents(self):
        ns = serverApi.GetEngineNamespace()
        sys = serverApi.GetEngineSystemName()
        self.ListenForEvent(ns, sys, "ServerPlaceBlockEntityEvent", self, self.OnPlaceBlockEntity)
        self.ListenForEvent(ns, sys, "ServerEntityTryPlaceBlockEvent", self, self.OnTryPlaceBlock)
        self.ListenForEvent(ns, sys, "ServerBlockEntityTickEvent", self, self.OnBlockEntityTick)
        self.ListenForEvent(ns, sys, "ServerBlockUseEvent", self, self.OnBlockUse)
        self.ListenForEvent(ns, sys, "DestroyBlockEvent", self, self.OnDestroyBlock)
        self.ListenForEvent(ns, sys, "ServerPlayerTryDestroyBlockEvent", self, self.OnTryDestroyBlock)
        self.ListenForEvent(ns, sys, "BlockRemoveServerEvent", self, self.OnRemoveBlock)
        self.ListenForEvent(ns, sys, "BlockNeighborChangedServerEvent", self, self.OnNeighborChanged)
        self.ListenForEvent(ns, sys, "OnScriptTickServer", self, self.onScriptTick)

        self.ListenForEvent(Config.mod_name, Config.client_system_name, "Ae2RequestData", self, self.OnRequestData)
        self.ListenForEvent(Config.mod_name, Config.client_system_name, "Ae2TakeItem", self, self.OnTakeItem)
        self.ListenForEvent(Config.mod_name, Config.client_system_name, "Ae2PutItem", self, self.OnPutItem)
        self.ListenForEvent(Config.mod_name, Config.client_system_name, "Ae2Close", self, self.OnClose)
        self.ListenForEvent(Config.mod_name, Config.client_system_name, "Ae2DriveRequest", self, self.OnDriveRequest)
        self.ListenForEvent(Config.mod_name, Config.client_system_name, "Ae2DriveVisualRequest", self, self.OnDriveVisualRequest)
        self.ListenForEvent(Config.mod_name, Config.client_system_name, "Ae2DrivePriority", self, self.OnDrivePriority)
        self.ListenForEvent(Config.mod_name, Config.client_system_name, "Ae2DrivePut", self, self.OnDrivePut)
        self.ListenForEvent(Config.mod_name, Config.client_system_name, "Ae2DriveTake", self, self.OnDriveTake)
        self.ListenForEvent(Config.mod_name, Config.client_system_name, "Ae2SlotAction", self, self.OnSlotAction)


    def Destroy(self):
        self.UnListenAllEvents()
        MENetwork.reset()
        ContainerIO.playerPosFunc = None

    # ==================== 方块实体 ====================

    def ensureData(self, dim, pos, blockName=None):
        data = self.blockEntityComp.GetBlockEntityData(dim, tuple(pos))
        if data is None:
            return None
        expected = Config.BLOCK_TYPE.get(blockName) if blockName else None
        try:
            current = data["type"]
        except Exception:
            current = None
        if current is None and expected:
            data["type"] = expected
        return data

    def OnPlaceBlockEntity(self, args):
        blockName = args.get("blockName")
        dim = args.get("dimension")
        pos = (args.get("posX"), args.get("posY"), args.get("posZ"))
        if blockName not in Config.BLOCK_TYPE:
            return
        data = self.ensureData(dim, pos, blockName)
        if data is not None:
            data["type"] = Config.BLOCK_TYPE[blockName]
            if blockName == Config.BLOCK_EXPORT:
                try:
                    data["filter"]
                except Exception:
                    data["filter"] = ""
                try:
                    data["speed"]
                except Exception:
                    data["speed"] = 1
            elif blockName == Config.BLOCK_IMPORT:
                try:
                    data["filter"]
                except Exception:
                    data["filter"] = ""
                try:
                    data["speed"]
                except Exception:
                    data["speed"] = 1
            if blockName == Config.BLOCK_DRIVE:
                try:
                    data["cells"]
                except Exception:
                    data["cells"] = "[]"
                try:
                    data["priority"]
                except Exception:
                    data["priority"] = 0
                self.updateDriveStates(pos, dim)
            elif blockName in (Config.BLOCK_TERMINAL, Config.BLOCK_IMPORT,
                               Config.BLOCK_EXPORT, Config.BLOCK_STORAGE):
                backFace = NetworkRegistry.backFace(dim, pos)
                if backFace is not None:
                    data["network_faces"] = 1 << backFace
        MENetwork.addBlock(dim, pos)
        self.refreshAround(dim, pos)
        # 放置事件触发时方块可能还没完全落地，延后一帧再刷一次
        self.gameComp.AddTimer(0.1, lambda: self.refreshAround(dim, pos))

    def OnTryPlaceBlock(self, args):
        if args.get("fullName") not in Config.BLOCK_TYPE:
            return
        dim = args.get("dimensionId")
        pos = (args.get("x"), args.get("y"), args.get("z"))
        # 放置前事件，等方块真正落地后再刷自己和邻居
        self.gameComp.AddTimer(0.2, lambda: self.refreshAround(dim, pos))

    def OnTryDestroyBlock(self, args):
        if args.get("fullName") != Config.BLOCK_DRIVE:
            return
        dim = args.get("dimensionId")
        pos = (args.get("x"), args.get("y"), args.get("z"))
        cells = ContainerIO.readDriveCells(pos, dim)
        for cell in cells:
            if cell:
                self.itemComp.SpawnItemToLevel(cell, dim, pos)
        ContainerIO.writeDriveCells(pos, dim, [])

    def OnDestroyBlock(self, args):
        blockName = args.get("fullName")
        dim = args.get("dimensionId")
        pos = (args.get("x"), args.get("y"), args.get("z"))
        if blockName in Config.BLOCK_TYPE:
            MENetwork.removeBlock(dim, pos)
            self.refreshAround(dim, pos)

    def OnRemoveBlock(self, args):
        blockName = args.get("fullName")
        dim = args.get("dimension")
        pos = (args.get("x"), args.get("y"), args.get("z"))
        if blockName in Config.BLOCK_TYPE:
            MENetwork.removeBlock(dim, pos)
            self.refreshAround(dim, pos)

    def OnNeighborChanged(self, args):
        if args.get("blockName") not in Config.BLOCK_TYPE:
            return
        dim = args.get("dimensionId")
        pos = (args.get("posX"), args.get("posY"), args.get("posZ"))
        self.refreshAround(dim, pos)

    def refreshCable(self, dim, pos):
        key = (dim, tuple(pos))
        if key in self.cableRefreshing:
            return
        try:
            block = self.blockInfoComp.GetBlockNew(tuple(pos), dim)
        except Exception:
            return
        if not block or block.get("name") != Config.BLOCK_CABLE:
            self.cables.discard(key)
            return
        self.cables.add(key)
        self.cableRefreshing.add(key)
        try:
            raw = self.blockStateComp.GetBlockStates(tuple(pos), dim) or {}
            states = {}
            for stateName in CABLE_STATE.values():
                states[stateName] = bool(raw.get(stateName, False))
            ownMask = NetworkRegistry.faceMask(dim, pos)
            changed = False
            for face, (dx, dy, dz, opposite) in FACE_DIR.items():
                npos = (pos[0] + dx, pos[1] + dy, pos[2] + dz)
                value = bool(ownMask & (1 << face)) and \
                    NetworkRegistry.canConnect(dim, npos, opposite)
                keyName = CABLE_STATE[face]
                if states.get(keyName) != value:
                    states[keyName] = value
                    changed = True
            if changed:
                self.blockStateComp.SetBlockStates(tuple(pos), states, dim)
        except Exception as e:
            _log("set cable states fail %r", e)
        finally:
            self.cableRefreshing.discard(key)

    def refreshAround(self, dim, pos):
        self.refreshCable(dim, pos)
        for dx, dy, dz in Config.DIRECTIONS:
            self.refreshCable(dim, (pos[0] + dx, pos[1] + dy, pos[2] + dz))

    def onScriptTick(self):
        self.gameTime += 1
        if self.gameTime % 10 == 0:
            for dim, pos in list(self.cables):
                self.refreshCable(dim, pos)

    # ==================== 总线 tick ====================

    def OnBlockEntityTick(self, args):
        blockName = args.get("blockName")
        if blockName not in (Config.BLOCK_IMPORT, Config.BLOCK_EXPORT):
            return
        dim = args.get("dimension")
        pos = (args.get("posX"), args.get("posY"), args.get("posZ"))
        if self.gameTime % Config.BUS_INTERVAL_TICKS != 0:
            return
        data = self.ensureData(dim, pos, blockName)
        if data is None:
            return
        net = MENetwork.netAt(dim, pos)
        if net is None:
            return
        if not MENetwork.hasChannel(net, pos):
            return
        try:
            if blockName == Config.BLOCK_IMPORT:
                self.tickImport(net, pos, dim)
            else:
                self.tickExport(net, pos, dim, data)
        except Exception as e:
            _log("bus tick fail %r", e)

    def tickImport(self, net, pos, dim):
        data = self.ensureData(dim, pos, Config.BLOCK_IMPORT)
        filterItem = None
        if data is not None:
            try:
                rawFilter = data["filter"]
            except Exception:
                rawFilter = None
            if rawFilter:
                filterItem = ItemUtil.loadSlot(rawFilter)
        filterKey = ItemUtil.keyOf(filterItem) if filterItem else None
        storageKeys = set()
        for cpos in ContainerIO.networkContainers(net):
            storageKeys.add(ContainerIO.containerKey(cpos, dim))

        for cpos, ckey in ContainerIO.adjacentContainers(pos, dim):
            if ckey in storageKeys:
                continue
            size = ContainerIO.containerSize(cpos, dim)
            for slot in range(size):
                item = ContainerIO.readSlot(cpos, slot, dim)
                if not item:
                    continue
                if filterKey and ItemUtil.keyOf(item) != filterKey:
                    continue
                count = ItemUtil.countOf(item)
                try:
                    speed = max(1, int(data["speed"] or 1))
                except Exception:
                    speed = 1
                workItem = ItemUtil.cleanItem(item)
                workCount = min(count, Config.IMPORT_STACK_LIMIT * speed)
                workItem["count"] = workCount
                moved = ContainerIO.putIntoNetwork(net, workItem, excludeKeys={ckey})
                if moved <= 0:
                    continue
                left = count - moved
                writeItem = ItemUtil.cleanItem(item)
                writeItem["count"] = left
                ContainerIO.writeSlot(cpos, slot, dim, writeItem if left > 0 else None)
                return

    def tickExport(self, net, pos, dim, data):
        raw = None
        try:
            raw = data["filter"]
        except Exception:
            raw = None
        if not raw:
            return
        filterItem = ItemUtil.loadSlot(raw)
        if not filterItem:
            return
        key = ItemUtil.keyOf(filterItem)
        want = Config.EXPORT_STACK_LIMIT
        try:
            want *= max(1, int(data["speed"] or 1))
        except Exception:
            pass
        targets = ContainerIO.adjacentContainers(pos, dim)
        for cpos, ckey in targets:
            item, taken = ContainerIO.takeFromNetwork(net, key, want, excludeKeys={ckey})
            if taken <= 0:
                continue
            inserted = ContainerIO.insertIntoContainer(cpos, dim, item, taken)
            if inserted < taken:
                left = ItemUtil.cleanItem(item)
                left["count"] = taken - inserted
                ContainerIO.putIntoNetwork(net, left)
            return

    # ==================== 终端 ====================

    def OnBlockUse(self, args):
        blockName = args.get("blockName")
        playerId = args.get("playerId")
        dim = args.get("dimensionId")
        pos = (args.get("x"), args.get("y"), args.get("z"))
        key = (playerId, pos, dim)
        if self.gameTime - self.useCooldown.get(key, -100) < 10:
            return
        self.useCooldown[key] = self.gameTime
        if blockName == Config.BLOCK_DRIVE:
            args["cancel"] = True
            if playerId in self.driveViewers:
                return
            net = MENetwork.netAt(dim, pos)
            if net is not None and not MENetwork.hasChannel(net, pos):
                self.tip(playerId, "频道不足：驱动器没有可用频道")
                return
            self.driveViewers.add(playerId)
            self.opened[playerId] = {"blockPos": pos, "dimension": dim, "blockName": Config.BLOCK_DRIVE}
            self.NotifyToClient(playerId, "Ae2OpenDrive", {"pos": pos, "dim": dim})
            return
        if blockName == Config.BLOCK_CONTROLLER:
            args["cancel"] = True
            net = MENetwork.netAt(dim, pos)
            if net is None:
                self.tip(playerId, "控制器没有连上网络")
            else:
                used = len(MENetwork.channelDevices(net))
                self.tip(playerId, "控制器：方块 %d，频道设备 %d/%d，存储总线 %d" % (
                    len(net["blocks"]), used, MENetwork.channelLimit(net), len(net["storages"])))
            return
        if blockName == Config.BLOCK_TERMINAL:
            if playerId in self.viewers:
                args["cancel"] = True
                return
            net = MENetwork.netAt(dim, pos)
            if net is None:
                self.tip(playerId, "终端没有连上 ME 网络")
                return
            if not MENetwork.hasChannel(net, pos):
                self.tip(playerId, "频道不足：终端没有可用频道")
                return
            self.viewers[playerId] = (pos, dim)
            self.opened[playerId] = {"blockPos": pos, "dimension": dim, "blockName": Config.BLOCK_TERMINAL}
            args["cancel"] = True
            self.NotifyToClient(playerId, "Ae2OpenTerminal", {"pos": pos, "dim": dim})
            return
        if blockName == Config.BLOCK_EXPORT:
            args["cancel"] = True
            self.setExportFilter(playerId, dim, pos, args.get("itemDict"))
            return
        if blockName == Config.BLOCK_IMPORT:
            args["cancel"] = True
            self.setImportFilter(playerId, dim, pos, args.get("itemDict"))
            net = MENetwork.netAt(dim, pos)
            if net is None:
                self.tip(playerId, "输入总线没有连上网络")
            elif not net["storages"]:
                self.tip(playerId, "网络里没有存储总线，物品无处可放")
            else:
                self.tip(playerId, "输入总线已连接：网络存储 %d 个" % len(net["storages"]))
        elif blockName == Config.BLOCK_STORAGE:
            args["cancel"] = True
            containers = ContainerIO.adjacentContainers(pos, dim)
            if not containers:
                self.tip(playerId, "存储总线面前没有原版容器（箱子/木桶/漏斗）")
            else:
                self.tip(playerId, "存储总线已接入 %d 个容器" % len(containers))
        elif blockName == Config.BLOCK_CABLE:
            args["cancel"] = True
            net = MENetwork.netAt(dim, pos)
            states = self.blockStateComp.GetBlockStates(pos, dim) or {}
            bits = "".join("1" if states.get(CABLE_STATE[i]) else "0" for i in range(6))
            if net is None:
                self.tip(playerId, "这根线缆不在任何网络里；连接位 %s" % bits)
            else:
                self.tip(playerId, "网络设备 %d，存储总线 %d；连接位 %s" % (
                    len(net["blocks"]), len(net["storages"]), bits))

    def updateDriveStates(self, pos, dim, forceNotify=False):
        data = self.blockEntityComp.GetBlockEntityData(dim, tuple(pos))
        if data is None:
            return
        cells = ContainerIO.readDriveCells(pos, dim)
        slotTypes = []
        slotLevels = []
        for i in range(10):
            cell = cells[i] if i < len(cells) else None
            slotType = 0
            level = 0
            if cell and CellUtil.isCell(cell):
                name = ItemUtil.nameOf(cell)
                if name == CellUtil.CELL_1K:
                    slotType = 1
                elif name == CellUtil.CELL_4K:
                    slotType = 2
                elif "16k" in name:
                    slotType = 3
                elif "64k" in name:
                    slotType = 4
                info = CellUtil.load(cell)
                used = CellUtil.usedBytes(info)
                total = int(info.get("bytesMax") or 1)
                if used <= 0:
                    level = 1
                else:
                    level = 1 + min(3, (used * 3) // total)
            slotTypes.append(str(slotType))
            slotLevels.append(str(level))
        typeText = ",".join(slotTypes)
        levelText = ",".join(slotLevels)
        if data["slot_types"] == typeText and data["slot_levels"] == levelText and not forceNotify:
            return
        data["slot_types"] = typeText
        data["slot_levels"] = levelText
        data["powered"] = 1
        payload = {"pos": tuple(pos), "dim": dim, "types": typeText, "levels": levelText}
        for playerId in serverApi.GetPlayerList():
            self.NotifyToClient(playerId, "Ae2DriveVisual", payload)

    def driveCellsForUI(self, pos, dim):
        cells = ContainerIO.readDriveCells(pos, dim)
        out = []
        for i in range(10):
            cell = cells[i] if i < len(cells) else None
            out.append(ItemUtil.cleanItem(cell) if cell and CellUtil.isCell(cell) else None)
        return out

    def OnDriveVisualRequest(self, args):
        pos = tuple(args.get("pos") or (0, 0, 0))
        playerId = args.get("__id__")
        dim = args.get("dim")
        if dim is None or dim < 0:
            dim = self.compFactory.CreateDimension(playerId).GetEntityDimensionId()
        self.updateDriveStates(pos, dim, True)

    def sendDriveData(self, playerId, pos, dim):
        self.updateDriveStates(pos, dim, True)
        held = self.held.get(playerId)
        data = self.blockEntityComp.GetBlockEntityData(dim, tuple(pos))
        try:
            priority = int(data["priority"] or 0) if data is not None else 0
        except Exception:
            priority = 0
        self.NotifyToClient(playerId, "Ae2DriveData", {
            "cells": self.driveCellsForUI(pos, dim),
            "held": held.get("item") if held else None,
            "priority": priority,
            "capacityText": self.driveCapacityText(pos, dim),
            "pos": pos,
            "dim": dim,
        })

    def driveCapacityText(self, pos, dim):
        used = 0
        total = 0
        for cell in ContainerIO.readDriveCells(pos, dim):
            if not CellUtil.isCell(cell):
                continue
            info = CellUtil.load(cell)
            used += CellUtil.usedBytes(info)
            total += int(info.get("bytesMax") or 0)
        return "%d/%d 字节" % (used, total)

    def OnDrivePriority(self, args):
        playerId = args.get("__id__")
        dim = args.get("dim")
        pos = tuple(args.get("pos") or (0, 0, 0))
        data = self.blockEntityComp.GetBlockEntityData(dim, tuple(pos))
        if data is None:
            return
        try:
            priority = int(args.get("priority") or 0)
        except Exception:
            priority = 0
        priority = max(Config.DRIVE_PRIORITY_MIN, min(Config.DRIVE_PRIORITY_MAX, priority))
        data["priority"] = priority
        self.sendDriveData(playerId, pos, dim)

    def OnSlotAction(self, args):
        if args.get("action") == "deposit":
            self.depositToNetwork(args.get("playerId"), tuple(args.get("blockPos") or (0, 0, 0)),
                                  args.get("dimension"))
            return
        self.lastSlotArgs[args.get("playerId")] = args
        self.containerService.onSlotAction(args)

    def depositToNetwork(self, playerId, pos, dim):
        net = MENetwork.netAt(dim, pos)
        if net is None:
            return
        held = self.held.get(playerId)
        if held:
            item = held["item"]
            moved = ContainerIO.putIntoNetwork(net, item)
            left = ItemUtil.countOf(item) - moved
            if left > 0:
                item["count"] = left
            else:
                self.held.pop(playerId, None)
            self.uiBridge.notifyHeldChanged(playerId)
            self.sendTerminalData(playerId)
            return
        selected = self.selected.get(playerId)
        if not selected:
            return
        sourceCollection, sourceIndex = selected
        index = self.containerService.bagIndex(sourceCollection, sourceIndex)
        if index is None:
            self.selected.pop(playerId, None)
            return
        item = self.containerService.bagItem(playerId, index)
        if not item:
            self.selected.pop(playerId, None)
            return
        moved = ContainerIO.putIntoNetwork(net, item)
        left = ItemUtil.countOf(item) - moved
        self.containerService.bagSetCount(playerId, index, left if left > 0 else 0)
        self.selected.pop(playerId, None)
        self.uiBridge.notifySelected(playerId)
        self.sendTerminalData(playerId)

    def getPlayerItemComp(self, playerId):
        return self.compFactory.CreateItem(playerId)

    def CreateEngineItemEntity(self, item, dimension, pos):
        return ServerSystem.CreateEngineItemEntity(self, item, dimension, pos)

    def throwDrop(self, entityId, playerId):
        if not entityId:
            return
        try:
            rot = self.compFactory.CreateRot(playerId).GetRot()
            direction = serverApi.GetDirFromRot(rot)
            self.compFactory.CreateActorMotion(entityId).SetMotion((direction[0] * 0.3, direction[1] * 0.3, direction[2] * 0.3))
        except Exception as e:
            _log("throw drop fail %r", e)

    def bagIndexFromCollection(self, collectionName, collectionIndex):
        if collectionName == "inventory_items":
            return int(collectionIndex) + 9
        if collectionName == "hotbar_items":
            return int(collectionIndex)
        return None

    def isTouchPlayer(self, playerId):
        try:
            return self.compFactory.CreatePlayerView(playerId).GetToggleOption("INPUT_MODE") == 1
        except Exception:
            return False

    def OnDriveRequest(self, args):
        self.sendDriveData(args.get("__id__"), tuple(args.get("pos") or (0, 0, 0)), args.get("dim"))

    def OnDrivePut(self, args):
        playerId = args.get("__id__")
        dim = args.get("dim")
        pos = tuple(args.get("pos") or (0, 0, 0))
        slot = int(args.get("slot"))
        itemComp = self.compFactory.CreateItem(playerId)
        try:
            held = itemComp.GetPlayerItem(self.minecraftEnum.ItemPosType.INVENTORY, slot, True)
        except Exception:
            held = None
        if not held or not CellUtil.isCell(held):
            self.sendDriveData(playerId, pos, dim)
            return
        cells = ContainerIO.readDriveCells(pos, dim)
        empty = -1
        for i in range(10):
            if i >= len(cells) or not cells[i]:
                empty = i
                break
        if empty < 0:
            self.tip(playerId, "驱动器已满")
            self.sendDriveData(playerId, pos, dim)
            return
        while len(cells) <= empty:
            cells.append(None)
        cells[empty] = ItemUtil.cleanItem(held)
        if not ContainerIO.writeDriveCells(pos, dim, cells):
            self.tip(playerId, "写入驱动器失败")
            self.sendDriveData(playerId, pos, dim)
            return
        try:
            itemComp.SetInvItemNum(slot, 0)
        except Exception as e:
            _log("clear drive cell fail %r", e)
        self.sendDriveData(playerId, pos, dim)

    def OnDriveTake(self, args):
        playerId = args.get("__id__")
        dim = args.get("dim")
        pos = tuple(args.get("pos") or (0, 0, 0))
        index = int(args.get("index"))
        cells = ContainerIO.readDriveCells(pos, dim)
        if index < 0 or index >= len(cells) or not cells[index]:
            self.sendDriveData(playerId, pos, dim)
            return
        cell = ItemUtil.cleanItem(cells[index])
        cells[index] = None
        if not ContainerIO.writeDriveCells(pos, dim, cells):
            self.sendDriveData(playerId, pos, dim)
            return
        try:
            ok = self.compFactory.CreateItem(playerId).SpawnItemToPlayerInv(cell, playerId)
        except Exception:
            ok = False
        if not ok:
            self.itemComp.SpawnItemToLevel(cell, dim, pos)
        self.sendDriveData(playerId, pos, dim)

    def setExportFilter(self, playerId, dim, pos, held):
        data = self.ensureData(dim, pos, Config.BLOCK_EXPORT)
        if data is None:
            return
        if not held or ItemUtil.nameOf(held) in ("", "minecraft:air"):
            try:
                held = self.compFactory.CreateItem(playerId).GetPlayerItem(
                    self.minecraftEnum.ItemPosType.CARRIED, 0, True)
            except Exception:
                held = None
        net = MENetwork.netAt(dim, pos)
        storageCount = len(net["storages"]) if net else 0
        if held and ItemUtil.nameOf(held) not in ("", "minecraft:air"):
            data["filter"] = ItemUtil.dumpSlot(ItemUtil.cleanItem(held))
            self.tip(playerId, "输出过滤：%s；网络存储 %d 个" % (
                ItemUtil.nameOf(held), storageCount))
        else:
            try:
                hadFilter = bool(data["filter"])
            except Exception:
                hadFilter = False
            if hadFilter:
                data["filter"] = ""
                self.tip(playerId, "已清空输出过滤；空手再右键可切速度")
            else:
                self.cycleBusSpeed(playerId, data)

    def setImportFilter(self, playerId, dim, pos, held):
        data = self.ensureData(dim, pos, Config.BLOCK_IMPORT)
        if data is None:
            return
        if not held or ItemUtil.nameOf(held) in ("", "minecraft:air"):
            try:
                held = self.compFactory.CreateItem(playerId).GetPlayerItem(
                    self.minecraftEnum.ItemPosType.CARRIED, 0, True)
            except Exception:
                held = None
        if held and ItemUtil.nameOf(held) not in ("", "minecraft:air"):
            data["filter"] = ItemUtil.dumpSlot(ItemUtil.cleanItem(held))
            self.tip(playerId, "输入过滤：%s" % ItemUtil.nameOf(held))
        else:
            try:
                hadFilter = bool(data["filter"])
            except Exception:
                hadFilter = False
            if hadFilter:
                data["filter"] = ""
                self.tip(playerId, "已清空输入过滤；空手再右键可切速度")
            else:
                self.cycleBusSpeed(playerId, data)

    def cycleBusSpeed(self, playerId, data):
        levels = Config.BUS_SPEED_LEVELS
        try:
            speed = max(1, int(data["speed"] or 1))
        except Exception:
            speed = 1
        try:
            index = levels.index(speed)
        except ValueError:
            index = 0
        speed = levels[(index + 1) % len(levels)]
        data["speed"] = speed
        self.tip(playerId, "总线速度档位：%d 倍" % speed)

    def tip(self, playerId, msg):
        try:
            self.compFactory.CreateMsg(playerId).NotifyOneMessage(playerId, msg)
        except Exception:
            pass

    def sendTerminalData(self, playerId):
        opened = self.opened.get(playerId)
        if not opened:
            return
        pos = opened.get("blockPos")
        dim = opened.get("dimension")
        net = MENetwork.netAt(dim, pos)
        items = []
        if net is not None:
            items = ContainerIO.indexToList(ContainerIO.buildIndex(net))
        self.NotifyToClient(playerId, "Ae2TerminalData", {"items": items, "pos": pos, "dim": dim})

    def OnRequestData(self, args):
        playerId = args.get("__id__")
        dim = args.get("dim")
        pos = tuple(args.get("pos") or (0, 0, 0))
        net = MENetwork.netAt(dim, pos)
        items = []
        if net is not None:
            try:
                items = ContainerIO.indexToList(ContainerIO.buildIndex(net))
            except Exception as e:
                _log("build index fail %r", e)
        self.NotifyToClient(playerId, "Ae2TerminalData", {"items": items, "pos": pos, "dim": dim})

    def OnTakeItem(self, args):
        playerId = args.get("__id__")
        dim = args.get("dim")
        pos = tuple(args.get("pos") or (0, 0, 0))
        itemKey = args.get("itemKey")
        count = int(args.get("count") or 1)
        net = MENetwork.netAt(dim, pos)
        if net is not None:
            ContainerIO.takeByKey(net, itemKey, count, playerId)
        self.OnRequestData({"__id__": playerId, "dim": dim, "pos": pos})

    def OnPutItem(self, args):
        playerId = args.get("__id__")
        dim = args.get("dim")
        pos = tuple(args.get("pos") or (0, 0, 0))
        slot = int(args.get("slot"))
        count = int(args.get("count") or 1)
        net = MENetwork.netAt(dim, pos)
        if net is None:
            return
        itemComp = self.compFactory.CreateItem(playerId)
        try:
            item = itemComp.GetPlayerItem(self.minecraftEnum.ItemPosType.INVENTORY, slot, True)
        except Exception:
            item = None
        if not item:
            return
        oldCount = ItemUtil.countOf(item)
        want = min(count, oldCount)
        putItem = ItemUtil.cleanItem(item)
        putItem["count"] = want
        try:
            moved = ContainerIO.putIntoNetwork(net, putItem)
        except Exception as e:
            _log("put item fail %r", e)
            moved = 0
        if moved > 0:
            try:
                itemComp.SetInvItemNum(slot, oldCount - moved)
            except Exception as e:
                _log("set inv num fail %r", e)
        self.OnRequestData({"__id__": playerId, "dim": dim, "pos": pos})

    def OnClose(self, args):
        playerId = args.get("__id__")
        self.viewers.pop(playerId, None)
        self.driveViewers.discard(playerId)
        opened = self.opened.pop(playerId, None)
        if self.held.get(playerId):
            dimension = opened.get("dimension") if opened else 0
            self.containerService.dropHeld(playerId, None, dimension)
        self.selected.pop(playerId, None)
