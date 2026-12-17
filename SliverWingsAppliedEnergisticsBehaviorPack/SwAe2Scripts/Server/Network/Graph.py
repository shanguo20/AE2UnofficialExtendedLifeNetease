# -*- coding: utf-8 -*-
"""ME 网络图：把 6 邻接的 ME 方块看成一个连通分量。

借用工业模组 PowerNetwork 的“懒重建”思路：
  · 放/拆方块只标脏，不立刻全图重扫
  · 下次访问脏网时，从剩余方块 BFS 拆成若干连通块
  · networkOf 缓存 (dimension, x, y, z) -> networkId
"""
from SwAe2Scripts.Common import Config
from SwAe2Scripts.Common.NetworkRegistry import NetworkRegistry

DIRECTIONS = Config.DIRECTIONS
ME_TYPES = (Config.TYPE_CABLE, Config.TYPE_CONTROLLER, Config.TYPE_DRIVE,
            Config.TYPE_TERMINAL, Config.TYPE_IMPORT, Config.TYPE_EXPORT, Config.TYPE_STORAGE)


class MENetwork(object):


    """
    ME网络管理类，负责管理ME网络中的所有方块及其连接关系
    包含网络构建、维护、查询等功能
    """
    networks = {}  # 存储所有网络，key为网络ID，value为网络信息字典
    networkOf = {}  # 存储每个方块所属的网络ID，key为(dimension,x,y,z)，value为网络ID
    nextId = [1]  # 下一个可用的网络ID，使用列表以便在类方法中修改
    version = 0  # 网络版本号，用于跟踪网络变化
    blockEntityComp = None  # 方块实体组件，用于获取方块实体数据
    blockComp = None  # 方块组件，用于获取方块信息

    @staticmethod
    def reset():
        """
        重置网络管理器
        清空所有网络和方块的网络映射，重置网络ID计数器，增加版本号
        """
        MENetwork.networks.clear()
        MENetwork.networkOf.clear()
        MENetwork.nextId[0] = 1
        MENetwork.version += 1

    @staticmethod
    def dataOf(dimension, position):
        if MENetwork.blockEntityComp is None:
            return None
        try:
            return MENetwork.blockEntityComp.GetBlockEntityData(dimension, tuple(position))
        except Exception:
            return None

    @staticmethod
    def typeOf(dimension, position):
        data = MENetwork.dataOf(dimension, position)
        if data is None:
            return None
        try:
            blockType = data["type"]
        except Exception:
            blockType = None
        if blockType:
            return blockType
        # 老方块 / 放置事件没来得及初始化：按方块名补一次
        if MENetwork.blockComp is None:
            return None
        try:
            block = MENetwork.blockComp.GetBlockNew(tuple(position), dimension)
        except Exception:
            return None
        if not block:
            return None
        blockType = NetworkRegistry.blockTypes.get(block.get("name"))
        if blockType:
            try:
                data["type"] = blockType
            except Exception:
                pass
        return blockType

    @staticmethod
    def isMEBlock(dimension, position):
        return MENetwork.typeOf(dimension, position) in NetworkRegistry.networkTypes

    @staticmethod
    def buildFrom(dimension, start):
        networkId = MENetwork.nextId[0]
        MENetwork.nextId[0] += 1
        network = {
            "dim": dimension,
            "blocks": set(),
            "storages": set(),
            "controllers": set(),
            "drives": set(),
            "imports": set(),
            "exports": set(),
            "terminals": set(),
            "dirty": False,
        }
        queue = [tuple(start)]
        visited = set(queue)
        while queue:
            position = queue.pop()
            blockType = MENetwork.typeOf(dimension, position)
            if blockType not in NetworkRegistry.networkTypes:
                continue
            network["blocks"].add(position)
            if blockType == Config.TYPE_STORAGE:
                network["storages"].add(position)
            elif blockType == Config.TYPE_IMPORT:
                network["imports"].add(position)
            elif blockType == Config.TYPE_EXPORT:
                network["exports"].add(position)
            elif blockType == Config.TYPE_TERMINAL:
                network["terminals"].add(position)
            elif blockType == Config.TYPE_CONTROLLER:
                network["controllers"].add(position)
            elif blockType == Config.TYPE_DRIVE:
                network["drives"].add(position)
            for offsetX, offsetY, offsetZ in DIRECTIONS:
                face = NetworkRegistry.faceOfOffset(offsetX, offsetY, offsetZ)
                if not NetworkRegistry.canConnect(dimension, position, face):
                    continue
                nextPosition = (position[0] + offsetX, position[1] + offsetY, position[2] + offsetZ)
                opposite = NetworkRegistry.FACE_DIR[face][3]
                if not NetworkRegistry.canConnect(dimension, nextPosition, opposite):
                    continue
                if nextPosition in visited:
                    continue
                visited.add(nextPosition)
                queue.append(nextPosition)
        MENetwork.networks[networkId] = network
        if not network["blocks"]:
            MENetwork.networks.pop(networkId, None)
            return None
        network["channelEnabled"] = set(
            MENetwork.channelDevices(network)[:MENetwork.channelLimit(network)])
        for position in network["blocks"]:
            key = (dimension, position[0], position[1], position[2])
            oldNetworkId = MENetwork.networkOf.get(key)
            if oldNetworkId is not None and oldNetworkId != networkId:
                oldNetwork = MENetwork.networks.get(oldNetworkId)
                if oldNetwork is not None:
                    oldNetwork["blocks"].discard(position)
                    oldNetwork["storages"].discard(position)
                    oldNetwork["controllers"].discard(position)
                    oldNetwork["drives"].discard(position)
                    oldNetwork["imports"].discard(position)
                    oldNetwork["exports"].discard(position)
                    oldNetwork["terminals"].discard(position)
                    if not oldNetwork["blocks"]:
                        MENetwork.networks.pop(oldNetworkId, None)
            MENetwork.networkOf[key] = networkId
        MENetwork.version += 1
        return networkId

    @staticmethod
    def netOfPos(dimension, position):
        key = (dimension, position[0], position[1], position[2])
        networkId = MENetwork.networkOf.get(key)
        if networkId is not None:
            network = MENetwork.networks.get(networkId)
            if network is not None and network["dirty"]:
                MENetwork.splitIfNeeded(networkId, dimension)
                networkId = MENetwork.networkOf.get(key)
            return networkId
        if not MENetwork.isMEBlock(dimension, position):
            return None
        return MENetwork.buildFrom(dimension, position)

    @staticmethod
    def netAt(dimension, position):
        networkId = MENetwork.netOfPos(dimension, position)
        if networkId is None:
            return None
        return MENetwork.networks.get(networkId)

    @staticmethod
    def channelDevices(network):
        positions = []
        for key in ("drives", "terminals", "imports", "exports", "storages"):
            positions.extend(network.get(key, ()))
        return sorted(positions)

    @staticmethod
    def channelLimit(network):
        controllers = len(network.get("controllers", ()))
        if controllers > 0:
            return Config.CONTROLLER_CHANNELS * controllers
        return Config.NETWORK_BASE_CHANNELS

    @staticmethod
    def hasChannel(network, position):
        enabled = network.get("channelEnabled")
        if enabled is not None:
            return tuple(position) in enabled
        devices = MENetwork.channelDevices(network)
        target = tuple(position)
        if target not in devices:
            return True
        return devices.index(target) < MENetwork.channelLimit(network)

    @staticmethod
    def invalidateAround(dimension, position):
        for offsetX, offsetY, offsetZ in DIRECTIONS:
            key = (dimension, position[0] + offsetX, position[1] + offsetY, position[2] + offsetZ)
            networkId = MENetwork.networkOf.get(key)
            if networkId is None:
                continue
            network = MENetwork.networks.get(networkId)
            if network is not None:
                network["dirty"] = True
        MENetwork.version += 1

    @staticmethod
    def addBlock(dimension, position):
        MENetwork.invalidateAround(dimension, position)

    @staticmethod
    def removeBlock(dimension, position):
        key = (dimension, position[0], position[1], position[2])
        networkId = MENetwork.networkOf.pop(key, None)
        if networkId is not None:
            network = MENetwork.networks.get(networkId)
            if network is not None:
                network["blocks"].discard(tuple(position))
                network["storages"].discard(tuple(position))
                network["controllers"].discard(tuple(position))
                network["drives"].discard(tuple(position))
                network["imports"].discard(tuple(position))
                network["exports"].discard(tuple(position))
                network["terminals"].discard(tuple(position))
                network["dirty"] = True
        MENetwork.invalidateAround(dimension, position)

    @staticmethod
    def splitIfNeeded(networkId, dimension):
        network = MENetwork.networks.pop(networkId, None)
        if network is None:
            return
        for position in network["blocks"]:
            MENetwork.networkOf.pop((dimension, position[0], position[1], position[2]), None)
        remaining = set(network["blocks"])
        while remaining:
            start = remaining.pop()
            newId = MENetwork.buildFrom(dimension, start)
            newNetwork = MENetwork.networks.get(newId)
            if newNetwork:
                remaining -= newNetwork["blocks"]
        MENetwork.version += 1
