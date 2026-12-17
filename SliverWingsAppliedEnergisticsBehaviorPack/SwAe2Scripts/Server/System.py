# -*- coding: utf-8 -*-
"""SwAe2 服务端：网络、存储总线、输入/输出总线、物品终端。"""
import json
import math

import mod.server.extraServerApi as serverApi
from mod_log import logger

from SwAe2Scripts.Common import Config
from SwAe2Scripts.Server.Storage.ContainerIO import ContainerIO
from SwAe2Scripts.Server.Network.Graph import MENetwork
from SwAe2Scripts.Common.NetworkRegistry import NetworkRegistry
from SwAe2Scripts.Server.Container.Service import ContainerService
from SwAe2Scripts.Server.Features.Drive.Adapter import DriveAdapter
from SwAe2Scripts.Server.Features.Terminal.Adapter import TerminalAdapter
from SwAe2Scripts.Server.Features.Bus.BusManager import BusManager
from SwAe2Scripts.Server.Features.Drive.DriveManager import DriveManager
from SwAe2Scripts.Server.Features.Terminal.TerminalManager import TerminalManager
from SwAe2Scripts.Server.Network.NetworkManager import NetworkManager
from SwAe2Scripts.Server.Features.Controller.ControllerManager import ControllerManager
from SwAe2Scripts.Server.Container.UIBridge import UIBridge

ServerSystemBase = serverApi.GetServerSystemCls()


def _log(msg, *args):
    try:
        logger.info("[SwAe2] " + (msg % args if args else msg))
    except Exception:
        pass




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
        self.uiBridge = UIBridge(self)
        self.smelterUi = self.uiBridge
        self.containerService = ContainerService(self)
        self.containerService.registerAdapter(Config.BLOCK_DRIVE, DriveAdapter)
        self.containerService.registerAdapter(Config.BLOCK_TERMINAL, TerminalAdapter)
        self.busManager = BusManager(self)
        self.driveManager = DriveManager(self)
        self.terminalManager = TerminalManager(self)
        self.networkManager = NetworkManager(self)
        self.controllerManager = ControllerManager(self)
        self.blockUseHandlers = {
            Config.BLOCK_DRIVE: self.driveManager,
            Config.BLOCK_CONTROLLER: self.controllerManager,
            Config.BLOCK_TERMINAL: self.terminalManager,
            Config.BLOCK_IMPORT: self.busManager,
            Config.BLOCK_EXPORT: self.busManager,
            Config.BLOCK_STORAGE: self.busManager,
            Config.BLOCK_CABLE: self.networkManager,
        }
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
        handler = self.blockUseHandlers.get(blockName)
        if handler is not None:
            handler.onBlockUse(args)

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
        self.uiBridge.onSlotAction(args)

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
        self.uiBridge.onClose(args)
