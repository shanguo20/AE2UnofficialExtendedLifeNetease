# -*- coding: utf-8 -*-
"""物品终端：网络列表、取出、放入。"""
from mod_log import logger

from SwAe2Scripts.Common import Config, ItemUtil
from SwAe2Scripts.Server.Network.Graph import MENetwork
from SwAe2Scripts.Server.Storage.ContainerIO import ContainerIO


class TerminalManager(object):

    def __init__(self, server):
        self.server = server

    def onBlockUse(self, args):
        playerId = args.get("playerId")
        dim = args.get("dimensionId")
        pos = (args.get("x"), args.get("y"), args.get("z"))
        if playerId in self.server.viewers:
            args["cancel"] = True
            return
        net = MENetwork.netAt(dim, pos)
        if net is None:
            self.server.tip(playerId, "终端没有连上 ME 网络")
            return
        if not MENetwork.hasChannel(net, pos):
            self.server.tip(playerId, "频道不足：终端没有可用频道")
            return
        self.server.viewers[playerId] = (pos, dim)
        self.server.opened[playerId] = {
            "blockPos": pos, "dimension": dim, "blockName": Config.BLOCK_TERMINAL}
        args["cancel"] = True
        self.server.NotifyToClient(playerId, "Ae2OpenTerminal", {"pos": pos, "dim": dim})

    def sendTerminalData(self, playerId):
        opened = self.server.opened.get(playerId)
        if not opened:
            return
        pos = opened.get("blockPos")
        dim = opened.get("dimension")
        net = MENetwork.netAt(dim, pos)
        items = []
        if net is not None:
            items = ContainerIO.indexToList(ContainerIO.buildIndex(net))
        self.server.NotifyToClient(playerId, "Ae2TerminalData", {"items": items, "pos": pos, "dim": dim})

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
                logger.info("build index fail %r" % e)
        self.server.NotifyToClient(playerId, "Ae2TerminalData", {"items": items, "pos": pos, "dim": dim})

    def OnTakeItem(self, args):
        playerId = args.get("__id__")
        dim = args.get("dim")
        pos = tuple(args.get("pos") or (0, 0, 0))
        itemKey = args.get("itemKey")
        count = int(args.get("count") or 1)
        net = MENetwork.netAt(dim, pos)
        if net is not None:
            ContainerIO.takeByKey(net, itemKey, count, playerId)
        self.server.OnRequestData({"__id__": playerId, "dim": dim, "pos": pos})

    def OnPutItem(self, args):
        playerId = args.get("__id__")
        dim = args.get("dim")
        pos = tuple(args.get("pos") or (0, 0, 0))
        slot = int(args.get("slot"))
        count = int(args.get("count") or 1)
        net = MENetwork.netAt(dim, pos)
        if net is None:
            return
        itemComp = self.server.compFactory.CreateItem(playerId)
        try:
            item = itemComp.GetPlayerItem(self.server.minecraftEnum.ItemPosType.INVENTORY, slot, True)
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
            logger.info("put item fail %r" % e)
            moved = 0
        if moved > 0:
            try:
                itemComp.SetInvItemNum(slot, oldCount - moved)
            except Exception as e:
                logger.info("set inv num fail %r" % e)
        self.server.OnRequestData({"__id__": playerId, "dim": dim, "pos": pos})
