# -*- coding: utf-8 -*-
"""控制器：右键显示网络和频道信息。"""
from SwAe2Scripts.Common import Config
from SwAe2Scripts.Server.Network.Graph import MENetwork


class ControllerManager(object):

    def __init__(self, server):
        self.server = server

    def onBlockUse(self, args):
        playerId = args.get("playerId")
        dim = args.get("dimensionId")
        pos = (args.get("x"), args.get("y"), args.get("z"))
        args["cancel"] = True
        net = MENetwork.netAt(dim, pos)
        if net is None:
            self.server.tip(playerId, "控制器没有连上网络")
            return
        used = len(MENetwork.channelDevices(net))
        self.server.tip(playerId, "控制器：方块 %d，频道设备 %d/%d，存储总线 %d" % (
            len(net["blocks"]), used, MENetwork.channelLimit(net), len(net["storages"])))
