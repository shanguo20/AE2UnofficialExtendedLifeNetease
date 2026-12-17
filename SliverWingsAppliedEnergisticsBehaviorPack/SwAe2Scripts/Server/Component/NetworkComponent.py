# -*- coding: utf-8 -*-
"""ME 网络对外的自定义组件。

其他模组可以通过：
    serverApi.CreateComponent(levelId, "SwAe2Mod", "NetworkComponent")
获取网络信息，或者注册自己的 ME 方块。
"""
import mod.server.extraServerApi as serverApi

from SwAe2Scripts.Common import NetworkRegistry
from SwAe2Scripts.Server.Network.Graph import MENetwork

baseServerComponentClass = serverApi.GetComponentCls()


class NetworkComponent(baseServerComponentClass):

    _instance = None

    def __new__(cls, *args, **kwargs):
        if cls._instance is None:
            cls._instance = super(NetworkComponent, cls).__new__(cls, *args, **kwargs)
        return cls._instance

    def __init__(self, levelId):
        self.levelId = levelId

    def GetNetwork(self, dimension, position):
        network = MENetwork.netAt(dimension, tuple(position))
        if network is None:
            return None
        devices = MENetwork.channelDevices(network)
        return {
            "blocks": len(network["blocks"]),
            "devices": len(devices),
            "channelLimit": MENetwork.channelLimit(network),
            "driveCount": len(network["drives"]),
            "storageCount": len(network["storages"]),
            "terminalCount": len(network["terminals"]),
            "importCount": len(network["imports"]),
            "exportCount": len(network["exports"]),
            "controllerCount": len(network["controllers"]),
        }

    def GetNetworkDevices(self, dimension, position):
        network = MENetwork.netAt(dimension, tuple(position))
        if network is None:
            return []
        result = []
        groups = (
            ("drive", network["drives"]),
            ("terminal", network["terminals"]),
            ("import", network["imports"]),
            ("export", network["exports"]),
            ("storage", network["storages"]),
            ("controller", network["controllers"]),
        )
        for blockType, positions in groups:
            for itemPos in positions:
                result.append({"position": tuple(itemPos), "type": blockType})
        return result

    def GetConnectFaceMask(self, dimension, position):
        return NetworkRegistry.faceMask(dimension, tuple(position))

    def RegisterBlockConnectFace(self, blockName, faceFlag):
        NetworkRegistry.registerBlockConnectFace(blockName, faceFlag)

    def RegisterNetworkBlock(self, blockName, blockType):
        NetworkRegistry.registerNetworkBlock(blockName, blockType)
