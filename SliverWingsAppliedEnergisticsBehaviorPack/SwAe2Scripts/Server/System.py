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
from SwAe2Scripts.Server.Features.Bus.BusManager import BusManager
from SwAe2Scripts.Server.Features.Drive.DriveManager import DriveManager
from SwAe2Scripts.Server.Features.Terminal.TerminalManager import TerminalManager
from SwAe2Scripts.Server.Network.NetworkManager import NetworkManager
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
        self.busManager = BusManager(self)
        self.driveManager = DriveManager(self)
        self.terminalManager = TerminalManager(self)
        self.networkManager = NetworkManager(self)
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
        self.networkManager.OnPlaceBlockEntity(args)

    def OnTryPlaceBlock(self, args):
        self.networkManager.OnTryPlaceBlock(args)

    def OnTryDestroyBlock(self, args):
        self.networkManager.OnTryDestroyBlock(args)

    def OnDestroyBlock(self, args):
        self.networkManager.OnDestroyBlock(args)

    def OnRemoveBlock(self, args):
        self.networkManager.OnRemoveBlock(args)

    def OnNeighborChanged(self, args):
        self.networkManager.OnNeighborChanged(args)

    def refreshCable(self, dim, pos):
        self.networkManager.refreshCable(dim, pos)

    def refreshAround(self, dim, pos):
        self.networkManager.refreshAround(dim, pos)

    def onScriptTick(self):
        self.networkManager.onScriptTick()

    def OnBlockEntityTick(self, args):
        self.busManager.onBlockEntityTick(args)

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
        self.driveManager.updateDriveStates(pos, dim, forceNotify)

    def driveCellsForUI(self, pos, dim):
        return self.driveManager.driveCellsForUI(pos, dim)

    def OnDriveVisualRequest(self, args):
        self.driveManager.OnDriveVisualRequest(args)

    def sendDriveData(self, playerId, pos, dim):
        self.driveManager.sendDriveData(playerId, pos, dim)

    def driveCapacityText(self, pos, dim):
        return self.driveManager.driveCapacityText(pos, dim)

    def OnDrivePriority(self, args):
        self.driveManager.OnDrivePriority(args)

    def OnDriveRequest(self, args):
        self.driveManager.OnDriveRequest(args)

    def OnDrivePut(self, args):
        self.driveManager.OnDrivePut(args)

    def OnDriveTake(self, args):
        self.driveManager.OnDriveTake(args)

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

    def setExportFilter(self, playerId, dim, pos, held):
        self.busManager.setExportFilter(playerId, dim, pos, held)

    def setImportFilter(self, playerId, dim, pos, held):
        self.busManager.setImportFilter(playerId, dim, pos, held)

    def cycleBusSpeed(self, playerId, data):
        self.busManager.cycleBusSpeed(playerId, data)

    def tip(self, playerId, msg):
        try:
            self.compFactory.CreateMsg(playerId).NotifyOneMessage(playerId, msg)
        except Exception:
            pass

    def sendTerminalData(self, playerId):
        self.terminalManager.sendTerminalData(playerId)

    def OnRequestData(self, args):
        self.terminalManager.OnRequestData(args)

    def OnTakeItem(self, args):
        self.terminalManager.OnTakeItem(args)

    def OnPutItem(self, args):
        self.terminalManager.OnPutItem(args)

    def OnClose(self, args):
        playerId = args.get("__id__")
        self.viewers.pop(playerId, None)
        self.driveViewers.discard(playerId)
        opened = self.opened.pop(playerId, None)
        if self.held.get(playerId):
            dimension = opened.get("dimension") if opened else 0
            self.containerService.dropHeld(playerId, None, dimension)
        self.selected.pop(playerId, None)
