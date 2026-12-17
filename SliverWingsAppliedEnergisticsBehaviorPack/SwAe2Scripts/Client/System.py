# -*- coding: utf-8 -*-
"""SwAe2 客户端：注册终端 UI、维护背包快照、转发服务端数据。"""
import mod.client.extraClientApi as clientApi

from SwAe2Scripts.Common import Config
from SwAe2Scripts.Client.Features.Terminal.UI import TerminalUI
from SwAe2Scripts.Client.Features.Drive.UI import DriveUI
from SwAe2Scripts.Client.Features.Drive.EntityRenderer import DriveEntityRenderer

ClientSystemBase = clientApi.GetClientSystemCls()


class ClientSystem(ClientSystemBase):

    def __init__(self, namespace, systemName):
        ClientSystemBase.__init__(self, namespace, systemName)
        self.levelId = clientApi.GetLevelId()
        self.compFactory = clientApi.GetEngineCompFactory()
        self.inventory = [None] * 36
        self.inventoryDirty = False
        self.driveEntity = DriveEntityRenderer(self.levelId, self)
        self.refreshInventory()

        ns = clientApi.GetEngineNamespace()
        sys = clientApi.GetEngineSystemName()
        self.ListenForEvent(ns, sys, "UiInitFinished", self, self.OnUiInitFinished)
        self.ListenForEvent(ns, sys, "InventoryItemChangedClientEvent", self, self.OnInventoryChanged)
        self.ListenForEvent(Config.mod_name, Config.server_system_name, "Ae2OpenTerminal", self, self.OnOpenTerminal)
        self.ListenForEvent(Config.mod_name, Config.server_system_name, "Ae2TerminalData", self, self.OnTerminalData)
        self.ListenForEvent(Config.mod_name, Config.server_system_name, "Ae2OpenDrive", self, self.OnOpenDrive)
        self.ListenForEvent(Config.mod_name, Config.server_system_name, "Ae2DriveData", self, self.OnDriveData)
        self.ListenForEvent(Config.mod_name, Config.server_system_name, "Ae2HeldChanged", self, self.OnHeldChanged)
        self.ListenForEvent(Config.mod_name, Config.server_system_name, "Ae2SelectedChanged", self, self.OnSelectedChanged)
        self.ListenForEvent(Config.mod_name, Config.server_system_name, "Ae2BagChanged", self, self.OnBagChanged)
        self.ListenForEvent(ns, sys, "ModBlockEntityLoadedClientEvent", self, self.OnDriveEntityLoaded)
        self.ListenForEvent(Config.mod_name, Config.server_system_name, "Ae2DriveVisual", self, self.OnDriveVisual)
        self.ListenForEvent(ns, sys, "ModBlockEntityRemoveClientEvent", self, self.OnDriveEntityRemove)


    def OnDriveEntityLoaded(self, args):
        self.driveEntity.onLoaded(args)

    def OnDriveVisual(self, args):
        self.driveEntity.onVisual(args)

    def OnDriveEntityRemove(self, args):
        self.driveEntity.onRemove(args)

    def OnUiInitFinished(self, args):
        clientApi.RegisterUI(Config.mod_name, Config.terminal_ui_name, Config.terminal_ui_path, Config.terminal_ui_def)
        clientApi.RegisterUI(Config.mod_name, Config.drive_ui_name, Config.drive_ui_path, Config.drive_ui_def)

    def refreshInventory(self):
        try:
            itemComp = self.compFactory.CreateItem(self.levelId)
            items = itemComp.GetPlayerAllItems(
                clientApi.GetMinecraftEnum().ItemPosType.INVENTORY, True) or []
            for i in range(36):
                item = items[i] if i < len(items) else None
                if item and item.get("newItemName") not in (None, "", "minecraft:air"):
                    self.inventory[i] = item
                else:
                    self.inventory[i] = None
        except Exception:
            pass

    def OnInventoryChanged(self, args):
        slot = args.get("slot")
        if slot is None or slot < 0 or slot >= 36:
            return
        item = args.get("newItemDict")
        if not item or item.get("newItemName") in (None, "", "minecraft:air"):
            self.inventory[slot] = None
        else:
            self.inventory[slot] = item
        self.inventoryDirty = True

    def OnOpenTerminal(self, args):
        self.refreshInventory()
        try:
            clientApi.PushScreen(Config.mod_name, Config.terminal_ui_name, {
                "isHud": 1,
                "clientSystem": self,
                "pos": args.get("pos"),
                "dim": args.get("dim"),
            })
        except Exception as e:
            self.tip("打开终端失败: %s" % e)

    def OnTerminalData(self, args):
        screen = clientApi.GetTopScreen()
        if isinstance(screen, TerminalUI):
            screen.setItems(args.get("items") or [])
        elif self.inventoryDirty:
            self.inventoryDirty = False

    def OnOpenDrive(self, args):
        self.refreshInventory()
        try:
            clientApi.PushScreen(Config.mod_name, Config.drive_ui_name, {
                "isHud": 1,
                "clientSystem": self,
                "pos": args.get("pos"),
                "dim": args.get("dim"),
            })
        except Exception as e:
            self.tip("打开驱动器失败: %s" % e)

    def OnDriveData(self, args):
        screen = clientApi.GetTopScreen()
        if isinstance(screen, DriveUI):
            screen.setCells(args.get("cells") or [])
            screen.SetHeldItem(args.get("held"))
            screen.SetDriveInfo(args.get("priority") or 0, args.get("capacityText") or "")

    def OnHeldChanged(self, args):
        screen = clientApi.GetTopScreen()
        if isinstance(screen, DriveUI):
            screen.SetHeldItem(args.get("item"), args.get("source"))
        elif isinstance(screen, TerminalUI):
            screen.SetHeldItem(args.get("item"), args.get("source"))

    def OnSelectedChanged(self, args):
        screen = clientApi.GetTopScreen()
        if isinstance(screen, DriveUI):
            screen.SetSelectedSlot(args.get("selected"))
        elif isinstance(screen, TerminalUI):
            screen.SetSelectedSlot(args.get("selected"))

    def OnBagChanged(self, args):
        self.refreshInventory()
        screen = clientApi.GetTopScreen()
        if isinstance(screen, (DriveUI, TerminalUI)):
            screen.UpdateScreen()

    def tip(self, msg):
        try:
            self.compFactory.CreateGame(self.levelId).SetTipMessage(msg)
        except Exception:
            pass
