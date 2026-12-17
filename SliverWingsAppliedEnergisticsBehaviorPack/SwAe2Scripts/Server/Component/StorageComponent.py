# -*- coding: utf-8 -*-
"""ME 存储对外的自定义组件。

供其他模组查询网络物品、读写驱动器/存储网络。
"""
import mod.server.extraServerApi as serverApi

from SwAe2Scripts.Common import CellUtil, ItemUtil
from SwAe2Scripts.Server.Network.Graph import MENetwork
from SwAe2Scripts.Server.Storage.ContainerIO import ContainerIO

baseServerComponentClass = serverApi.GetComponentCls()


class StorageComponent(baseServerComponentClass):

    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super(StorageComponent, cls).__new__(cls, *args, **kwargs)
        return cls._instance

    def __init__(self, levelId):
        self.levelId = levelId

    def GetNetworkItems(self, dimension, position):
        network = MENetwork.netAt(dimension, tuple(position))
        if network is None:
            return []
        return ContainerIO.indexToList(ContainerIO.buildIndex(network))

    def GetNetworkItemCount(self, dimension, position, itemKey):
        network = MENetwork.netAt(dimension, tuple(position))
        if network is None:
            return 0
        row = ContainerIO.buildIndex(network).get(itemKey)
        return int(row["count"]) if row else 0

    def TakeItem(self, dimension, position, itemKey, count):
        network = MENetwork.netAt(dimension, tuple(position))
        if network is None:
            return None
        item, taken = ContainerIO.takeFromNetwork(network, itemKey, int(count))
        if taken <= 0:
            return None
        return item

    def PutItem(self, dimension, position, item):
        network = MENetwork.netAt(dimension, tuple(position))
        if network is None:
            return 0
        return ContainerIO.putIntoNetwork(network, item)

    def GetDriveCells(self, dimension, position):
        cells = ContainerIO.readDriveCells(position, dimension)
        return [ItemUtil.cleanItem(cell) if cell and CellUtil.isCell(cell) else None for cell in cells]

    def GetDrivePriority(self, dimension, position):
        return ContainerIO.drivePriority(position, dimension)

    def SetDrivePriority(self, dimension, position, priority):
        data = ContainerIO.blockEntityComponent.GetBlockEntityData(dimension, tuple(position))
        if data is None:
            return False
        data["priority"] = int(priority)
        return True
