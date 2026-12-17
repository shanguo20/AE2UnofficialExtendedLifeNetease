# -*- coding: utf-8 -*-
"""驱动器：方块实体状态、UI 数据、优先级和元件读写。"""
import mod.server.extraServerApi as serverApi
from mod_log import logger

from SwAe2Scripts.Common import Config, ItemUtil, CellUtil
from SwAe2Scripts.Server.Network.Graph import MENetwork
from SwAe2Scripts.Server.Storage.ContainerIO import ContainerIO


class DriveManager(object):

    def __init__(self, server):
        self.server = server

    def onBlockUse(self, args):
        playerId = args.get("playerId")
        dim = args.get("dimensionId")
        pos = (args.get("x"), args.get("y"), args.get("z"))
        args["cancel"] = True
        if playerId in self.server.driveViewers:
            return
        net = MENetwork.netAt(dim, pos)
        if net is not None and not MENetwork.hasChannel(net, pos):
            self.server.tip(playerId, "频道不足：驱动器没有可用频道")
            return
        self.server.driveViewers.add(playerId)
        self.server.opened[playerId] = {
            "blockPos": pos, "dimension": dim, "blockName": Config.BLOCK_DRIVE}
        self.server.NotifyToClient(playerId, "Ae2OpenDrive", {"pos": pos, "dim": dim})

    def updateDriveStates(self, pos, dim, forceNotify=False):
        data = self.server.blockEntityComp.GetBlockEntityData(dim, tuple(pos))
        if data is None:
            return
        cells = ContainerIO.readDriveCells(pos, dim)
        slotTypes = []
        slotLevels = []
        for i in range(10):
            cell = cells[i] if i < len(cells) else None
            slotType = 0
            level = 0
            if cell and CellUtil.isCell(cell):
                name = ItemUtil.nameOf(cell)
                if name == CellUtil.CELL_1K:
                    slotType = 1
                elif name == CellUtil.CELL_4K:
                    slotType = 2
                elif "16k" in name:
                    slotType = 3
                elif "64k" in name:
                    slotType = 4
                info = CellUtil.load(cell)
                used = CellUtil.usedBytes(info)
                total = int(info.get("bytesMax") or 1)
                if used <= 0:
                    level = 1
                else:
                    level = 1 + min(3, (used * 3) // total)
            slotTypes.append(str(slotType))
            slotLevels.append(str(level))
        typeText = ",".join(slotTypes)
        levelText = ",".join(slotLevels)
        if data["slot_types"] == typeText and data["slot_levels"] == levelText and not forceNotify:
            return
        data["slot_types"] = typeText
        data["slot_levels"] = levelText
        data["powered"] = 1
        payload = {"pos": tuple(pos), "dim": dim, "types": typeText, "levels": levelText}
        for playerId in serverApi.GetPlayerList():
            self.server.NotifyToClient(playerId, "Ae2DriveVisual", payload)

    def driveCellsForUI(self, pos, dim):
        cells = ContainerIO.readDriveCells(pos, dim)
        out = []
        for i in range(10):
            cell = cells[i] if i < len(cells) else None
            out.append(ItemUtil.cleanItem(cell) if cell and CellUtil.isCell(cell) else None)
        return out

    def OnDriveVisualRequest(self, args):
        pos = tuple(args.get("pos") or (0, 0, 0))
        playerId = args.get("__id__")
        dim = args.get("dim")
        if dim is None or dim < 0:
            dim = self.server.compFactory.CreateDimension(playerId).GetEntityDimensionId()
        self.server.updateDriveStates(pos, dim, True)

    def sendDriveData(self, playerId, pos, dim):
        self.server.updateDriveStates(pos, dim, True)
        held = self.server.held.get(playerId)
        data = self.server.blockEntityComp.GetBlockEntityData(dim, tuple(pos))
        try:
            priority = int(data["priority"] or 0) if data is not None else 0
        except Exception:
            priority = 0
        self.server.NotifyToClient(playerId, "Ae2DriveData", {
            "cells": self.server.driveCellsForUI(pos, dim),
            "held": held.get("item") if held else None,
            "priority": priority,
            "capacityText": self.server.driveCapacityText(pos, dim),
            "pos": pos,
            "dim": dim,
        })

    def driveCapacityText(self, pos, dim):
        used = 0
        total = 0
        for cell in ContainerIO.readDriveCells(pos, dim):
            if not CellUtil.isCell(cell):
                continue
            info = CellUtil.load(cell)
            used += CellUtil.usedBytes(info)
            total += int(info.get("bytesMax") or 0)
        return "%d/%d 字节" % (used, total)

    def OnDrivePriority(self, args):
        playerId = args.get("__id__")
        dim = args.get("dim")
        pos = tuple(args.get("pos") or (0, 0, 0))
        data = self.server.blockEntityComp.GetBlockEntityData(dim, tuple(pos))
        if data is None:
            return
        try:
            priority = int(args.get("priority") or 0)
        except Exception:
            priority = 0
        priority = max(Config.DRIVE_PRIORITY_MIN, min(Config.DRIVE_PRIORITY_MAX, priority))
        data["priority"] = priority
        self.server.sendDriveData(playerId, pos, dim)

    def OnDriveRequest(self, args):
        self.server.sendDriveData(args.get("__id__"), tuple(args.get("pos") or (0, 0, 0)), args.get("dim"))

    def OnDrivePut(self, args):
        playerId = args.get("__id__")
        dim = args.get("dim")
        pos = tuple(args.get("pos") or (0, 0, 0))
        slot = int(args.get("slot"))
        itemComp = self.server.compFactory.CreateItem(playerId)
        try:
            held = itemComp.GetPlayerItem(self.server.minecraftEnum.ItemPosType.INVENTORY, slot, True)
        except Exception:
            held = None
        if not held or not CellUtil.isCell(held):
            self.server.sendDriveData(playerId, pos, dim)
            return
        cells = ContainerIO.readDriveCells(pos, dim)
        empty = -1
        for i in range(10):
            if i >= len(cells) or not cells[i]:
                empty = i
                break
        if empty < 0:
            self.server.tip(playerId, "驱动器已满")
            self.server.sendDriveData(playerId, pos, dim)
            return
        while len(cells) <= empty:
            cells.append(None)
        cells[empty] = ItemUtil.cleanItem(held)
        if not ContainerIO.writeDriveCells(pos, dim, cells):
            self.server.tip(playerId, "写入驱动器失败")
            self.server.sendDriveData(playerId, pos, dim)
            return
        try:
            itemComp.SetInvItemNum(slot, 0)
        except Exception as e:
            logger.info("clear drive cell fail %r" % e)
        self.server.sendDriveData(playerId, pos, dim)

    def OnDriveTake(self, args):
        playerId = args.get("__id__")
        dim = args.get("dim")
        pos = tuple(args.get("pos") or (0, 0, 0))
        index = int(args.get("index"))
        cells = ContainerIO.readDriveCells(pos, dim)
        if index < 0 or index >= len(cells) or not cells[index]:
            self.server.sendDriveData(playerId, pos, dim)
            return
        cell = ItemUtil.cleanItem(cells[index])
        cells[index] = None
        if not ContainerIO.writeDriveCells(pos, dim, cells):
            self.server.sendDriveData(playerId, pos, dim)
            return
        try:
            ok = self.server.compFactory.CreateItem(playerId).SpawnItemToPlayerInv(cell, playerId)
        except Exception:
            ok = False
        if not ok:
            self.server.itemComp.SpawnItemToLevel(cell, dim, pos)
        self.server.sendDriveData(playerId, pos, dim)
