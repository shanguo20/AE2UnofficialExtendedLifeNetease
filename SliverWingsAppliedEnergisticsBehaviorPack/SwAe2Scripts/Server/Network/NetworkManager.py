# -*- coding: utf-8 -*-
"""网络方块放置/破坏、线缆连接状态和周期刷新。"""
from mod_log import logger

from SwAe2Scripts.Common import Config
from SwAe2Scripts.Common.NetworkRegistry import NetworkRegistry, FACE_DIR
from SwAe2Scripts.Server.Network.Graph import MENetwork
from SwAe2Scripts.Server.Storage.ContainerIO import ContainerIO


class NetworkManager(object):

    def __init__(self, server):
        self.server = server

    def onBlockUse(self, args):
        playerId = args.get("playerId")
        dim = args.get("dimensionId")
        pos = (args.get("x"), args.get("y"), args.get("z"))
        args["cancel"] = True
        net = MENetwork.netAt(dim, pos)
        states = self.server.blockStateComp.GetBlockStates(pos, dim) or {}
        bits = "".join("1" if states.get(Config.CABLE_STATE[i]) else "0" for i in range(6))
        if net is None:
            self.server.tip(playerId, "这根线缆不在任何网络里；连接位 %s" % bits)
        else:
            self.server.tip(playerId, "网络设备 %d，存储总线 %d；连接位 %s" % (
                len(net["blocks"]), len(net["storages"]), bits))

    def OnPlaceBlockEntity(self, args):
        blockName = args.get("blockName")
        dim = args.get("dimension")
        pos = (args.get("posX"), args.get("posY"), args.get("posZ"))
        if blockName not in Config.BLOCK_TYPE:
            return
        data = self.server.ensureData(dim, pos, blockName)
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
                self.server.updateDriveStates(pos, dim)
            elif blockName in (Config.BLOCK_TERMINAL, Config.BLOCK_IMPORT,
                               Config.BLOCK_EXPORT, Config.BLOCK_STORAGE):
                backFace = NetworkRegistry.backFace(dim, pos)
                if backFace is not None:
                    data["network_faces"] = 1 << backFace
        MENetwork.addBlock(dim, pos)
        self.server.refreshAround(dim, pos)
        # 放置事件触发时方块可能还没完全落地，延后一帧再刷一次
        self.server.gameComp.AddTimer(0.1, lambda: self.server.refreshAround(dim, pos))

    def OnTryPlaceBlock(self, args):
        if args.get("fullName") not in Config.BLOCK_TYPE:
            return
        dim = args.get("dimensionId")
        pos = (args.get("x"), args.get("y"), args.get("z"))
        # 放置前事件，等方块真正落地后再刷自己和邻居
        self.server.gameComp.AddTimer(0.2, lambda: self.server.refreshAround(dim, pos))

    def OnTryDestroyBlock(self, args):
        if args.get("fullName") != Config.BLOCK_DRIVE:
            return
        dim = args.get("dimensionId")
        pos = (args.get("x"), args.get("y"), args.get("z"))
        cells = ContainerIO.readDriveCells(pos, dim)
        for cell in cells:
            if cell:
                self.server.itemComp.SpawnItemToLevel(cell, dim, pos)
        ContainerIO.writeDriveCells(pos, dim, [])

    def OnDestroyBlock(self, args):
        blockName = args.get("fullName")
        dim = args.get("dimensionId")
        pos = (args.get("x"), args.get("y"), args.get("z"))
        if blockName in Config.BLOCK_TYPE:
            MENetwork.removeBlock(dim, pos)
            self.server.refreshAround(dim, pos)

    def OnRemoveBlock(self, args):
        blockName = args.get("fullName")
        dim = args.get("dimension")
        pos = (args.get("x"), args.get("y"), args.get("z"))
        if blockName in Config.BLOCK_TYPE:
            MENetwork.removeBlock(dim, pos)
            self.server.refreshAround(dim, pos)

    def OnNeighborChanged(self, args):
        if args.get("blockName") not in Config.BLOCK_TYPE:
            return
        dim = args.get("dimensionId")
        pos = (args.get("posX"), args.get("posY"), args.get("posZ"))
        self.server.refreshAround(dim, pos)

    def refreshCable(self, dim, pos):
        key = (dim, tuple(pos))
        if key in self.server.cableRefreshing:
            return
        try:
            block = self.server.blockInfoComp.GetBlockNew(tuple(pos), dim)
        except Exception:
            return
        if not block or block.get("name") != Config.BLOCK_CABLE:
            self.server.cables.discard(key)
            return
        self.server.cables.add(key)
        self.server.cableRefreshing.add(key)
        try:
            raw = self.server.blockStateComp.GetBlockStates(tuple(pos), dim) or {}
            states = {}
            for stateName in Config.CABLE_STATE.values():
                states[stateName] = bool(raw.get(stateName, False))
            ownMask = NetworkRegistry.faceMask(dim, pos)
            changed = False
            for face, (dx, dy, dz, opposite) in FACE_DIR.items():
                npos = (pos[0] + dx, pos[1] + dy, pos[2] + dz)
                value = bool(ownMask & (1 << face)) and \
                    NetworkRegistry.canConnect(dim, npos, opposite)
                keyName = Config.CABLE_STATE[face]
                if states.get(keyName) != value:
                    states[keyName] = value
                    changed = True
            if changed:
                self.server.blockStateComp.SetBlockStates(tuple(pos), states, dim)
        except Exception as e:
            logger.info("set cable states fail %r" % e)
        finally:
            self.server.cableRefreshing.discard(key)

    def refreshAround(self, dim, pos):
        self.server.refreshCable(dim, pos)
        for dx, dy, dz in Config.DIRECTIONS:
            self.server.refreshCable(dim, (pos[0] + dx, pos[1] + dy, pos[2] + dz))

    def onScriptTick(self):
        self.server.gameTime += 1
        if self.server.gameTime % 10 == 0:
            for dim, pos in list(self.server.cables):
                self.server.refreshCable(dim, pos)

    # ==================== 总线 tick ====================
