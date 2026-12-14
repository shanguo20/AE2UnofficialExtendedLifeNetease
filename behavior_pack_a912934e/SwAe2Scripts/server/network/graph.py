# -*- coding: utf-8 -*-
"""ME 网络图：把 6 邻接的 ME 方块看成一个连通分量。

借用工业模组 PowerNetwork 的“懒重建”思路：
  · 放/拆方块只标脏，不立刻全图重扫
  · 下次访问脏网时，从剩余方块 BFS 拆成若干连通块
  · netOf 缓存 (dim, x, y, z) -> netId
"""
from SwAe2Scripts.common import config
from SwAe2Scripts.common.network_registry import NetworkRegistry

DIRECTIONS = config.DIRECTIONS
ME_TYPES = (config.TYPE_CABLE, config.TYPE_CONTROLLER, config.TYPE_DRIVE,
            config.TYPE_TERMINAL, config.TYPE_IMPORT, config.TYPE_EXPORT, config.TYPE_STORAGE)


class MENetwork(object):


    """
    ME网络管理类，负责管理ME网络中的所有方块及其连接关系
    包含网络构建、维护、查询等功能
    """
    nets = {}  # 存储所有网络，key为网络ID，value为网络信息字典
    netOf = {}  # 存储每个方块所属的网络ID，key为(dim,x,y,z)，value为网络ID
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
        MENetwork.nets.clear()
        MENetwork.netOf.clear()
        MENetwork.nextId[0] = 1
        MENetwork.version += 1

    @staticmethod
    def dataOf(dim, pos):
        if MENetwork.blockEntityComp is None:
            return None
        try:
            return MENetwork.blockEntityComp.GetBlockEntityData(dim, tuple(pos))
        except Exception:
            return None

    @staticmethod
    def typeOf(dim, pos):
        data = MENetwork.dataOf(dim, pos)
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
            block = MENetwork.blockComp.GetBlockNew(tuple(pos), dim)
        except Exception:
            return None
        if not block:
            return None
        blockType = config.BLOCK_TYPE.get(block.get("name"))
        if blockType:
            try:
                data["type"] = blockType
            except Exception:
                pass
        return blockType

    @staticmethod
    def isMEBlock(dim, pos):
        return MENetwork.typeOf(dim, pos) in ME_TYPES

    @staticmethod
    def buildFrom(dim, start):
        netId = MENetwork.nextId[0]
        MENetwork.nextId[0] += 1
        net = {
            "dim": dim,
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
            pos = queue.pop()
            blockType = MENetwork.typeOf(dim, pos)
            if blockType not in ME_TYPES:
                continue
            net["blocks"].add(pos)
            if blockType == config.TYPE_STORAGE:
                net["storages"].add(pos)
            elif blockType == config.TYPE_IMPORT:
                net["imports"].add(pos)
            elif blockType == config.TYPE_EXPORT:
                net["exports"].add(pos)
            elif blockType == config.TYPE_TERMINAL:
                net["terminals"].add(pos)
            elif blockType == config.TYPE_CONTROLLER:
                net["controllers"].add(pos)
            elif blockType == config.TYPE_DRIVE:
                net["drives"].add(pos)
            for dx, dy, dz in DIRECTIONS:
                face = NetworkRegistry.faceOfOffset(dx, dy, dz)
                if not NetworkRegistry.canConnect(dim, pos, face):
                    continue
                nxt = (pos[0] + dx, pos[1] + dy, pos[2] + dz)
                opposite = NetworkRegistry.FACE_DIR[face][3]
                if not NetworkRegistry.canConnect(dim, nxt, opposite):
                    continue
                if nxt in visited:
                    continue
                visited.add(nxt)
                queue.append(nxt)
        MENetwork.nets[netId] = net
        if not net["blocks"]:
            MENetwork.nets.pop(netId, None)
            return None
        for pos in net["blocks"]:
            key = (dim, pos[0], pos[1], pos[2])
            oldId = MENetwork.netOf.get(key)
            if oldId is not None and oldId != netId:
                old = MENetwork.nets.get(oldId)
                if old is not None:
                    old["blocks"].discard(pos)
                    old["storages"].discard(pos)
                    old["controllers"].discard(pos)
                    old["drives"].discard(pos)
                    old["imports"].discard(pos)
                    old["exports"].discard(pos)
                    old["terminals"].discard(pos)
                    if not old["blocks"]:
                        MENetwork.nets.pop(oldId, None)
            MENetwork.netOf[key] = netId
        MENetwork.version += 1
        return netId

    @staticmethod
    def netOfPos(dim, pos):
        key = (dim, pos[0], pos[1], pos[2])
        netId = MENetwork.netOf.get(key)
        if netId is not None:
            net = MENetwork.nets.get(netId)
            if net is not None and net["dirty"]:
                MENetwork.splitIfNeeded(netId, dim)
                netId = MENetwork.netOf.get(key)
            return netId
        if not MENetwork.isMEBlock(dim, pos):
            return None
        return MENetwork.buildFrom(dim, pos)

    @staticmethod
    def netAt(dim, pos):
        netId = MENetwork.netOfPos(dim, pos)
        if netId is None:
            return None
        return MENetwork.nets.get(netId)

    @staticmethod
    def invalidateAround(dim, pos):
        for dx, dy, dz in DIRECTIONS:
            key = (dim, pos[0] + dx, pos[1] + dy, pos[2] + dz)
            netId = MENetwork.netOf.get(key)
            if netId is None:
                continue
            net = MENetwork.nets.get(netId)
            if net is not None:
                net["dirty"] = True
        MENetwork.version += 1

    @staticmethod
    def addBlock(dim, pos):
        MENetwork.invalidateAround(dim, pos)

    @staticmethod
    def removeBlock(dim, pos):
        key = (dim, pos[0], pos[1], pos[2])
        netId = MENetwork.netOf.pop(key, None)
        if netId is not None:
            net = MENetwork.nets.get(netId)
            if net is not None:
                net["blocks"].discard(tuple(pos))
                net["storages"].discard(tuple(pos))
                net["controllers"].discard(tuple(pos))
                net["drives"].discard(tuple(pos))
                net["imports"].discard(tuple(pos))
                net["exports"].discard(tuple(pos))
                net["terminals"].discard(tuple(pos))
                net["dirty"] = True
        MENetwork.invalidateAround(dim, pos)

    @staticmethod
    def splitIfNeeded(netId, dim):
        net = MENetwork.nets.pop(netId, None)
        if net is None:
            return
        for pos in net["blocks"]:
            MENetwork.netOf.pop((dim, pos[0], pos[1], pos[2]), None)
        remaining = set(net["blocks"])
        while remaining:
            start = remaining.pop()
            newId = MENetwork.buildFrom(dim, start)
            newNet = MENetwork.nets.get(newId)
            if newNet:
                remaining -= newNet["blocks"]
        MENetwork.version += 1
