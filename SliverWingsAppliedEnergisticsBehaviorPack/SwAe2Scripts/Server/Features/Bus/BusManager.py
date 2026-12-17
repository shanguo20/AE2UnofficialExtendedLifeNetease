# -*- coding: utf-8 -*-
"""输入/输出总线：tick、过滤和速度。"""
from mod_log import logger

from SwAe2Scripts.Common import Config, ItemUtil
from SwAe2Scripts.Server.Network.Graph import MENetwork
from SwAe2Scripts.Server.Storage.ContainerIO import ContainerIO


class BusManager(object):

    blocks = (Config.BLOCK_IMPORT, Config.BLOCK_EXPORT)

    def __init__(self, server):
        self.server = server

    def onBlockUse(self, args):
        blockName = args.get("blockName")
        playerId = args.get("playerId")
        dim = args.get("dimensionId")
        pos = (args.get("x"), args.get("y"), args.get("z"))
        if blockName == Config.BLOCK_EXPORT:
            args["cancel"] = True
            self.setExportFilter(playerId, dim, pos, args.get("itemDict"))
            return
        if blockName == Config.BLOCK_IMPORT:
            args["cancel"] = True
            self.setImportFilter(playerId, dim, pos, args.get("itemDict"))
            net = MENetwork.netAt(dim, pos)
            if net is None:
                self.server.tip(playerId, "输入总线没有连上网络")
            elif not net["storages"]:
                self.server.tip(playerId, "网络里没有存储总线，物品无处可放")
            else:
                self.server.tip(playerId, "输入总线已连接：网络存储 %d 个" % len(net["storages"]))
            return
        if blockName == Config.BLOCK_STORAGE:
            args["cancel"] = True
            containers = ContainerIO.adjacentContainers(pos, dim)
            if not containers:
                self.server.tip(playerId, "存储总线面前没有原版容器（箱子/木桶/漏斗）")
            else:
                self.server.tip(playerId, "存储总线已接入 %d 个容器" % len(containers))

    def onBlockEntityTick(self, args):
        blockName = args.get("blockName")
        if blockName not in self.blocks:
            return
        dim = args.get("dimension")
        pos = (args.get("posX"), args.get("posY"), args.get("posZ"))
        if self.server.gameTime % Config.BUS_INTERVAL_TICKS != 0:
            return
        data = self.server.ensureData(dim, pos, blockName)
        if data is None:
            return
        net = MENetwork.netAt(dim, pos)
        if net is None or not MENetwork.hasChannel(net, pos):
            return
        try:
            if blockName == Config.BLOCK_IMPORT:
                self.tickImport(net, pos, dim)
            else:
                self.tickExport(net, pos, dim, data)
        except Exception as e:
            logger.info("[SwAe2] bus tick fail %r" % e)

    def tickImport(self, net, pos, dim):
        data = self.server.ensureData(dim, pos, Config.BLOCK_IMPORT)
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
        for containerPosition in ContainerIO.networkContainers(net):
            storageKeys.add(ContainerIO.containerKey(containerPosition, dim))

        for containerPosition, containerKey in ContainerIO.adjacentContainers(pos, dim):
            if containerKey in storageKeys:
                continue
            size = ContainerIO.containerSize(containerPosition, dim)
            for slot in range(size):
                item = ContainerIO.readSlot(containerPosition, slot, dim)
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
                moved = ContainerIO.putIntoNetwork(net, workItem, excludeKeys={containerKey})
                if moved <= 0:
                    continue
                left = count - moved
                writeItem = ItemUtil.cleanItem(item)
                writeItem["count"] = left
                ContainerIO.writeSlot(containerPosition, slot, dim, writeItem if left > 0 else None)
                return

    def tickExport(self, net, pos, dim, data):
        try:
            raw = data["filter"]
        except Exception:
            raw = None
        if not raw:
            return
        filterItem = ItemUtil.loadSlot(raw)
        if not filterItem:
            return
        itemKey = ItemUtil.keyOf(filterItem)
        want = Config.EXPORT_STACK_LIMIT
        try:
            want *= max(1, int(data["speed"] or 1))
        except Exception:
            pass
        for containerPosition, containerKey in ContainerIO.adjacentContainers(pos, dim):
            item, taken = ContainerIO.takeFromNetwork(net, itemKey, want, excludeKeys={containerKey})
            if taken <= 0:
                continue
            inserted = ContainerIO.insertIntoContainer(containerPosition, dim, item, taken)
            if inserted < taken:
                left = ItemUtil.cleanItem(item)
                left["count"] = taken - inserted
                ContainerIO.putIntoNetwork(net, left)
            return

    def setExportFilter(self, playerId, dim, pos, held):
        data = self.server.ensureData(dim, pos, Config.BLOCK_EXPORT)
        if data is None:
            return
        if not held or ItemUtil.nameOf(held) in ("", "minecraft:air"):
            try:
                held = self.server.compFactory.CreateItem(playerId).GetPlayerItem(
                    self.server.minecraftEnum.ItemPosType.CARRIED, 0, True)
            except Exception:
                held = None
        net = MENetwork.netAt(dim, pos)
        storageCount = len(net["storages"]) if net else 0
        if held and ItemUtil.nameOf(held) not in ("", "minecraft:air"):
            data["filter"] = ItemUtil.dumpSlot(ItemUtil.cleanItem(held))
            self.server.tip(playerId, "输出过滤：%s；网络存储 %d 个" % (
                ItemUtil.nameOf(held), storageCount))
            return
        try:
            hadFilter = bool(data["filter"])
        except Exception:
            hadFilter = False
        if hadFilter:
            data["filter"] = ""
            self.server.tip(playerId, "已清空输出过滤；空手再右键可切速度")
        else:
            self.cycleBusSpeed(playerId, data)

    def setImportFilter(self, playerId, dim, pos, held):
        data = self.server.ensureData(dim, pos, Config.BLOCK_IMPORT)
        if data is None:
            return
        if not held or ItemUtil.nameOf(held) in ("", "minecraft:air"):
            try:
                held = self.server.compFactory.CreateItem(playerId).GetPlayerItem(
                    self.server.minecraftEnum.ItemPosType.CARRIED, 0, True)
            except Exception:
                held = None
        if held and ItemUtil.nameOf(held) not in ("", "minecraft:air"):
            data["filter"] = ItemUtil.dumpSlot(ItemUtil.cleanItem(held))
            self.server.tip(playerId, "输入过滤：%s" % ItemUtil.nameOf(held))
            return
        try:
            hadFilter = bool(data["filter"])
        except Exception:
            hadFilter = False
        if hadFilter:
            data["filter"] = ""
            self.server.tip(playerId, "已清空输入过滤；空手再右键可切速度")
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
        self.server.tip(playerId, "总线速度档位：%d 倍" % speed)
