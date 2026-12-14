# -*- coding: utf-8 -*-
"""物品终端界面：网络物品列表 + 玩家背包 + 搜索/排序。"""
import time

import mod.client.extraClientApi as clientApi
from mod_log import logger

from SwAe2Scripts.common import config, item_util as Ae2Util
from SwAe2Scripts.common import drag_allocation as DragAllocation

ViewBinder = clientApi.GetViewBinderCls()
ScreenNode = clientApi.GetScreenNodeCls()

NETWORK_COLLECTION = "terminal_grid"
INVENTORY_COLLECTION = "inventory_items"
HOTBAR_COLLECTION = "hotbar_items"

SORT_TEXT = ("名称", "数量", "名称倒序")
SORT_BUTTON_PATH = ("/variables_button_mappings_and_controls/safezone_screen_matrix/"
                    "inner_matrix/safezone_screen_panel/root_screen_panel/sort_button")


class Ae2TerminalUI(ScreenNode):

    def __init__(self, namespace, name, param):
        ScreenNode.__init__(self, namespace, name, param)
        param = param or {}
        self.clientSystem = param.get("clientSystem")
        self.position = tuple(param.get("pos") or (0, 0, 0))
        self.dimension = param.get("dim")
        self.itemComponent = clientApi.GetEngineCompFactory().CreateItem(clientApi.GetLevelId())

        self.allNetworkItems = []
        self.items = []
        self.searchText = ""
        self.sortType = 0
        self.frameCount = 0
        self.shiftMode = False
        self.sortButton = None
        self.sortLabel = None
        self.playerTakeItem = None
        self.selectedSlot = None
        self.touchPending = None
        self.gestureDownCell = None
        self.touchSelectedOnce = False
        self.buttonDown = False
        self.dragSource = None
        self.dragSlots = []
        self.dragSnapshot = None
        self.dragArmed = False
        self.dragPendingPlace = None
        self.dragStamp = 0.0

    # ==================== 生命周期 ====================

    def Create(self):
        self.hookSortButton()
        self.requestData()

    def Update(self):
        self.frameCount += 1
        if self.clientSystem and self.clientSystem.inventoryDirty and self.frameCount % 10 == 0:
            self.clientSystem.inventoryDirty = False
            self.UpdateScreen()

    def Destroy(self):
        self.clientSystem.NotifyToServer("Ae2Close", {"pos": self.position, "dim": self.dimension})

    @ViewBinder.binding(ViewBinder.BF_ButtonClickUp, "button.close")
    def onCloseButton(self, args):
        clientApi.PopScreen()

    def requestData(self):
        self.clientSystem.NotifyToServer("Ae2RequestData", {"pos": self.position, "dim": self.dimension})

    def setItems(self, items):
        self.allNetworkItems = items or []
        self.applyFilter()
        self.UpdateScreen()

    def SetHeldItem(self, item, source=None):
        self.playerTakeItem = item
        self.UpdateScreen()

    def SetSelectedSlot(self, selected):
        self.selectedSlot = selected
        self.UpdateScreen()

    def _cursorItem(self):
        return self.playerTakeItem

    def hookSortButton(self):
        try:
            self.sortButton = self.GetBaseUIControl(SORT_BUTTON_PATH).asButton()
            self.sortButton.AddTouchEventParams({"isSwallow": True})
            self.sortButton.SetButtonTouchDownCallback(self.changeSort)
            self.sortLabel = self.GetBaseUIControl(SORT_BUTTON_PATH + "/button_label").asLabel()
            self.sortLabel.SetText(SORT_TEXT[self.sortType])
        except Exception:
            self.sortButton = None

    def changeSort(self, args):
        self.sortType = (self.sortType + 1) % len(SORT_TEXT)
        if self.sortLabel:
            self.sortLabel.SetText(SORT_TEXT[self.sortType])
        self.applyFilter()
        self.UpdateScreen()

    def applyFilter(self):
        text = (self.searchText or "").strip().lower()
        rows = []
        for row in self.allNetworkItems:
            item = row[0]
            if text:
                hay = (Ae2Util.nameOf(item) + " " + self.hoverTextOf(item)).lower()
                if text not in hay:
                    continue
            rows.append(row)
        if self.sortType == 0:
            rows.sort(key=lambda x: (Ae2Util.nameOf(x[0]), Ae2Util.auxOf(x[0])))
        elif self.sortType == 1:
            rows.sort(key=lambda x: -int(x[1]))
        else:
            rows.sort(key=lambda x: (Ae2Util.nameOf(x[0]), Ae2Util.auxOf(x[0])), reverse=True)
        self.items = rows

    # ==================== 槽位点击 ====================

    @ViewBinder.binding(ViewBinder.BF_ButtonClickDown, "button.container_take_all_place_all")
    def onSlotTakeAll(self, args):
        if self._isTouchMode():
            self.touchPending = (args.get("#collection_name"), args.get("#collection_index"))
            self.gestureDownCell = self.touchPending
            return
        self.buttonDown = True
        self.dragSource = (args.get("#collection_name"), args.get("#collection_index"))
        self._resetDrag()
        if self.playerTakeItem is not None:
            self.dragPendingPlace = self.dragSource
        else:
            self.handleSlot(args, 64)

    @ViewBinder.binding(ViewBinder.BF_ButtonClickUp, "button.container_take_all_place_all")
    def onSlotTakeAllUp(self, args):
        if self._isTouchMode():
            upCell = (args.get("#collection_name"), args.get("#collection_index"))
            moved = self.gestureDownCell is not None and self.gestureDownCell != upCell
            pending = self.touchPending
            self.touchPending = None
            self.gestureDownCell = None
            dragged = self.dragArmed or len(self.dragSlots) > 1
            if dragged:
                if self.selectedSlot:
                    self.sendSelect(self.selectedSlot[0], self.selectedSlot[1])
                    self.selectedSlot = None
                self._resetDrag()
            elif pending and not moved and not self.touchSelectedOnce:
                self.sendSelect(pending[0], pending[1])
            self.touchSelectedOnce = False
            return
        self._finishDrag()

    @ViewBinder.binding(ViewBinder.BF_ButtonClickDown, "button.container_take_half_place_one")
    def onSlotTakeOne(self, args):
        if self._isTouchMode():
            self.touchPending = (args.get("#collection_name"), args.get("#collection_index"))
            return
        self.handleSlot(args, 1, half=True)

    @ViewBinder.binding(ViewBinder.BF_ButtonClickDown, "button.container_auto_place")
    def onAutoPlace(self, args):
        self.sendAction("auto", args)

    @ViewBinder.binding(ViewBinder.BF_ButtonClickDown, "button.coalesce_stack")
    def onCoalesce(self, args):
        self.sendAction("coalesce", args)

    @ViewBinder.binding(ViewBinder.BF_ButtonClickDown, "button.cursor_drop_one")
    def onCursorDropOne(self, args):
        if self._isTouchMode():
            self.touchDrop(1)
            return
        self.sendAction("drop_held", args, 1)

    @ViewBinder.binding(ViewBinder.BF_ButtonClickDown, "button.cursor_drop_all")
    def onCursorDropAll(self, args):
        if self._isTouchMode():
            self.touchDrop(None)
            return
        self.sendAction("drop_held", args, None)

    def touchDrop(self, count):
        if not self.selectedSlot:
            return
        collection, index = self.selectedSlot
        self.sendAction("drop", {
            "#collection_name": collection,
            "#collection_index": index,
        }, count)
        self.sendSelect(collection, index)

    def _isTouchMode(self):
        try:
            viewComp = clientApi.GetEngineCompFactory().CreatePlayerView(
                clientApi.GetLocalPlayerId())
            return viewComp.GetToggleOption("INPUT_MODE") == 1
        except Exception:
            return False

    def sendDeposit(self):
        self.clientSystem.NotifyToServer("Ae2SlotAction", {
            "action": "deposit",
            "playerId": clientApi.GetLocalPlayerId(),
            "blockPos": self.position,
            "dimension": self.dimension,
        })

    def sendSelect(self, collection, index):
        if collection == NETWORK_COLLECTION and index >= len(self.items):
            self.sendDeposit()
            return
        payload = {
            "action": "select",
            "collectionName": collection,
            "collectionIndex": index,
            "playerId": clientApi.GetLocalPlayerId(),
            "blockPos": self.position,
            "dimension": self.dimension,
            "blockName": "sw_ae2:item_terminal",
        }
        if collection == NETWORK_COLLECTION and 0 <= index < len(self.items):
            payload["itemKey"] = Ae2Util.keyOf(self.items[index][0])
        self.clientSystem.NotifyToServer("Ae2SlotAction", payload)

    def sendAction(self, action, args, count=None, extra=None):
        collection = args.get("#collection_name")
        index = args.get("#collection_index")
        payload = {
            "action": action,
            "collectionName": collection,
            "collectionIndex": index,
            "playerId": clientApi.GetLocalPlayerId(),
            "blockPos": self.position,
            "dimension": self.dimension,
            "blockName": "sw_ae2:item_terminal",
        }
        if collection == NETWORK_COLLECTION and index is not None and 0 <= index < len(self.items):
            payload["itemKey"] = Ae2Util.keyOf(self.items[index][0])
        if count is not None:
            payload["count"] = count
        if extra:
            payload.update(extra)
        self.clientSystem.NotifyToServer("Ae2SlotAction", payload)

    @ViewBinder.binding(ViewBinder.BF_ButtonClick, "button.shape_drawing")
    def onShapeDrawing(self, args):
        if self._isTouchMode():
            self._onTouchShapeDrawing(args.get("#collection_name"), args.get("#collection_index"))
            return
        if not self.buttonDown or not self.playerTakeItem:
            return
        collection = args.get("#collection_name")
        index = args.get("#collection_index")
        if collection not in (INVENTORY_COLLECTION, HOTBAR_COLLECTION):
            return
        if not self.dragArmed:
            self.dragArmed = True
            self.dragPendingPlace = None
            self.dragSnapshot = {
                "slotKey": DragAllocation.slotKeyOf(collection, index),
                "item": dict(self.playerTakeItem),
                "count": Ae2Util.countOf(self.playerTakeItem),
            }
            self.dragSlots = []
        if any(d["collectionName"] == collection and d["collectionIndex"] == index
               for d in self.dragSlots):
            return
        if not self.dragSlots and self.dragSource:
            sourceCollection, sourceIndex = self.dragSource
            self.dragSlots.append({
                "slotKey": DragAllocation.slotKeyOf(sourceCollection, sourceIndex),
                "collectionName": sourceCollection,
                "collectionIndex": sourceIndex,
                "item": None,
                "baseCount": 0,
            })
            if (collection, index) == (sourceCollection, sourceIndex):
                return
        self.dragSlots.append({
            "slotKey": DragAllocation.slotKeyOf(collection, index),
            "collectionName": collection,
            "collectionIndex": index,
            "item": self._itemAt(collection, index),
            "baseCount": Ae2Util.countOf(self._itemAt(collection, index)),
        })
        self._applyDrag()

    def _resetDrag(self):
        self.dragSlots = []
        self.dragSnapshot = None
        self.dragArmed = False
        self.dragPendingPlace = None

    def _itemAt(self, collection, index):
        inv = self.clientSystem.inventory if self.clientSystem else []
        slot = index + 9 if collection == INVENTORY_COLLECTION else index
        return inv[slot] if 0 <= slot < len(inv) else None

    def _applyDrag(self, touch=False):
        if not self.dragSnapshot or len(self.dragSlots) < 2:
            return
        self.dragStamp = time.time()
        mode = DragAllocation.MODE_TOUCH if touch else DragAllocation.MODE_MOUSE
        candidates = [{
            "slotKey": d["slotKey"], "item": d["item"], "baseCount": d["baseCount"],
        } for d in self.dragSlots]
        result = DragAllocation.allocate(
            self.dragSnapshot["slotKey"], candidates, self.dragSnapshot["item"],
            self.dragSnapshot["count"], 64, mode)
        if not touch:
            cursor = result.get("cursor")
            self.playerTakeItem = (cursor or {}).get("item")
        self.UpdateScreen()
        self.sendAction("drag_allocate", {
            "#collection_name": None, "#collection_index": None}, extra={
            "frozen": {
                "cursorKey": result.get("remainderKey") or self.dragSnapshot["slotKey"],
                "count": self.dragSnapshot["count"],
                "item": dict(self.dragSnapshot["item"]),
                "mode": mode,
            },
            "candidates": candidates,
        })

    def _onTouchShapeDrawing(self, collection, index):
        if collection not in (INVENTORY_COLLECTION, HOTBAR_COLLECTION):
            return
        if self.gestureDownCell == (collection, index):
            return
        item = self._itemAt(collection, index)
        if not self.selectedSlot:
            if item is not None:
                self.sendSelect(collection, index)
                self.touchSelectedOnce = True
            return
        sourceCollection, sourceIndex = self.selectedSlot
        if sourceCollection not in (INVENTORY_COLLECTION, HOTBAR_COLLECTION):
            return
        slotKey = DragAllocation.slotKeyOf(collection, index)
        if not slotKey:
            return
        for data in self.dragSlots:
            if data["slotKey"] == slotKey:
                return
        if not self.dragArmed:
            sourceItem = self._itemAt(sourceCollection, sourceIndex)
            if sourceItem is None:
                return
            self.dragArmed = True
            self.dragSnapshot = {
                "slotKey": DragAllocation.slotKeyOf(sourceCollection, sourceIndex),
                "item": dict(sourceItem),
                "count": Ae2Util.countOf(sourceItem),
            }
            self.dragSlots = [{
                "slotKey": self.dragSnapshot["slotKey"],
                "collectionName": sourceCollection,
                "collectionIndex": sourceIndex,
                "item": sourceItem,
                "baseCount": Ae2Util.countOf(sourceItem),
            }]
        if item is not None and not Ae2Util.sameItem(item, self.dragSnapshot["item"]):
            return
        self.dragSlots.append({
            "slotKey": slotKey,
            "collectionName": collection,
            "collectionIndex": index,
            "item": item,
            "baseCount": Ae2Util.countOf(item) if item else 0,
        })
        self.touchSelectedOnce = True
        self._applyDrag(touch=True)

    def _finishDrag(self):
        pending = self.dragPendingPlace
        armed = self.dragArmed
        chainLength = len(self.dragSlots)
        self.buttonDown = False
        self._resetDrag()
        if pending and not armed and chainLength <= 1 and self.playerTakeItem is not None:
            self.sendAction("place", {
                "#collection_name": pending[0], "#collection_index": pending[1]})

    def handleSlot(self, args, count, half=False):
        collection = args.get("#collection_name")
        index = args.get("#collection_index")
        if collection is None or index is None:
            return
        if collection == NETWORK_COLLECTION and index >= len(self.items):
            self.sendDeposit()
            return
        action = "half" if half else ("place" if self.playerTakeItem is not None else "take")
        payload = {
            "action": action,
            "collectionName": collection,
            "collectionIndex": index,
            "playerId": clientApi.GetLocalPlayerId(),
            "blockPos": self.position,
            "dimension": self.dimension,
            "blockName": "sw_ae2:item_terminal",
        }
        if collection == NETWORK_COLLECTION:
            if index < 0 or index >= len(self.items):
                return
            item, total = self.items[index]
            payload["itemKey"] = Ae2Util.keyOf(item)
        logger.info("[SwAe2Term] action=%r coll=%r idx=%r held=%r key=%r" % (
            action, collection, index, bool(self.playerTakeItem), payload.get("itemKey")))
        self.clientSystem.NotifyToServer("Ae2SlotAction", payload)

    # ==================== 光标物品绑定 ====================

    @ViewBinder.binding(ViewBinder.BF_BindInt, "#inventory_selected_item")
    def OnCursorItemIdAux(self):
        return self.itemIdAux(self._cursorItem())

    @ViewBinder.binding(ViewBinder.BF_BindString, "#inventory_selected_item_stack_count")
    def OnCursorStackCount(self):
        return self.stackText(self._cursorItem())

    @ViewBinder.binding(ViewBinder.BF_BindInt, "#inventory_selected_item_charged_item")
    def OnCursorChargedItem(self):
        return 0

    @ViewBinder.binding(ViewBinder.BF_BindInt, "#inventory_selected_item_color")
    def OnCursorCustomColor(self):
        return -1

    @ViewBinder.binding(ViewBinder.BF_BindInt, "#inventory_selected_banner_type")
    def OnCursorBannerType(self):
        return 0

    @ViewBinder.binding(ViewBinder.BF_BindString, "#inventory_selected_banner_patterns")
    def OnCursorBannerPatterns(self):
        return ""

    @ViewBinder.binding(ViewBinder.BF_BindString, "#inventory_selected_banner_colors")
    def OnCursorBannerColors(self):
        return ""

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#inventory_selected_item_lock_in_inventory")
    def OnCursorLockInInventory(self):
        return self.lockValue(self._cursorItem()) == 2

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#inventory_selected_item_lock_in_slot")
    def OnCursorLockInSlot(self):
        return self.lockValue(self._cursorItem()) == 1

    # ==================== 网络物品绑定 ====================

    @ViewBinder.binding(ViewBinder.BF_BindInt, "#terminal_grid_count")
    def itemCount(self):
        return len(self.items) + 1

    @ViewBinder.binding_collection(ViewBinder.BF_BindInt, NETWORK_COLLECTION, "#item_id_aux")
    def networkItemIdAux(self, index):
        item = self.networkItem(index)
        if not item:
            return 0
        try:
            info = self.itemComponent.GetItemBasicInfo(
                Ae2Util.nameOf(item), Ae2Util.auxOf(item), Ae2Util.isEnchanted(item))
            return info.get("id_aux") or 0
        except Exception:
            return 0

    @ViewBinder.binding_collection(ViewBinder.BF_BindString, NETWORK_COLLECTION, "#inventory_stack_count")
    def networkItemCount(self, index):
        if index < 0 or index >= len(self.items):
            return ""
        count = int(self.items[index][1])
        return str(count) if count > 1 else ""

    @ViewBinder.binding_collection(ViewBinder.BF_BindString, NETWORK_COLLECTION, "#hover_text")
    def networkHoverText(self, index):
        if index >= len(self.items):
            return u"点击存入网络"
        item = self.networkItem(index)
        return self.hoverTextOf(item) if item else None

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, NETWORK_COLLECTION, "#is_selected_slot")
    def networkSelected(self, index):
        return self.selectedSlot == (NETWORK_COLLECTION, index)

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, NETWORK_COLLECTION, "#deposit_slot_visible")
    def depositSlotVisible(self, index):
        return index >= len(self.items)


    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, NETWORK_COLLECTION, "#item_durability_visible")
    def networkDurabilityVisible(self, index):
        item = self.networkItem(index)
        return self.durabilityVisible(item)

    @ViewBinder.binding_collection(ViewBinder.BF_BindInt, NETWORK_COLLECTION, "#item_durability_total_amount")
    def networkDurabilityTotal(self, index):
        return self.durabilityTotal(self.networkItem(index))

    @ViewBinder.binding_collection(ViewBinder.BF_BindInt, NETWORK_COLLECTION, "#item_durability_current_amount")
    def networkDurabilityCurrent(self, index):
        return self.durabilityCurrent(self.networkItem(index))

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, NETWORK_COLLECTION, "#bundle_selected_item_visible")
    def networkBundleVisible(self, index):
        return False

    # ==================== 背包/快捷栏绑定 ====================

    @ViewBinder.binding_collection(ViewBinder.BF_BindInt, INVENTORY_COLLECTION, "#item_id_aux")
    def inventoryItemIdAux(self, index):
        return self.itemIdAux(self.bagItem(index + 9))

    @ViewBinder.binding_collection(ViewBinder.BF_BindString, INVENTORY_COLLECTION, "#inventory_stack_count")
    def inventoryItemCount(self, index):
        return self.stackText(self.bagItem(index + 9))

    @ViewBinder.binding_collection(ViewBinder.BF_BindString, INVENTORY_COLLECTION, "#hover_text")
    def inventoryHoverText(self, index):
        item = self.bagItem(index + 9)
        return self.hoverTextOf(item) if item else None

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, INVENTORY_COLLECTION, "#is_selected_slot")
    def inventorySelected(self, index):
        return self.selectedSlot == (INVENTORY_COLLECTION, index)

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, INVENTORY_COLLECTION, "#item_durability_visible")
    def inventoryDurabilityVisible(self, index):
        return self.durabilityVisible(self.bagItem(index + 9))

    @ViewBinder.binding_collection(ViewBinder.BF_BindInt, INVENTORY_COLLECTION, "#item_durability_total_amount")
    def inventoryDurabilityTotal(self, index):
        return self.durabilityTotal(self.bagItem(index + 9))

    @ViewBinder.binding_collection(ViewBinder.BF_BindInt, INVENTORY_COLLECTION, "#item_durability_current_amount")
    def inventoryDurabilityCurrent(self, index):
        return self.durabilityCurrent(self.bagItem(index + 9))

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, INVENTORY_COLLECTION, "#bundle_selected_item_visible")
    def inventoryBundleVisible(self, index):
        return False

    @ViewBinder.binding_collection(ViewBinder.BF_BindInt, HOTBAR_COLLECTION, "#item_id_aux")
    def hotbarItemIdAux(self, index):
        return self.itemIdAux(self.bagItem(index))

    @ViewBinder.binding_collection(ViewBinder.BF_BindString, HOTBAR_COLLECTION, "#inventory_stack_count")
    def hotbarItemCount(self, index):
        return self.stackText(self.bagItem(index))

    @ViewBinder.binding_collection(ViewBinder.BF_BindString, HOTBAR_COLLECTION, "#hover_text")
    def hotbarHoverText(self, index):
        item = self.bagItem(index)
        return self.hoverTextOf(item) if item else None

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, HOTBAR_COLLECTION, "#is_selected_slot")
    def hotbarSelected(self, index):
        return self.selectedSlot == (HOTBAR_COLLECTION, index)

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, HOTBAR_COLLECTION, "#item_durability_visible")
    def hotbarDurabilityVisible(self, index):
        return self.durabilityVisible(self.bagItem(index))

    @ViewBinder.binding_collection(ViewBinder.BF_BindInt, HOTBAR_COLLECTION, "#item_durability_total_amount")
    def hotbarDurabilityTotal(self, index):
        return self.durabilityTotal(self.bagItem(index))

    @ViewBinder.binding_collection(ViewBinder.BF_BindInt, HOTBAR_COLLECTION, "#item_durability_current_amount")
    def hotbarDurabilityCurrent(self, index):
        return self.durabilityCurrent(self.bagItem(index))

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, HOTBAR_COLLECTION, "#bundle_selected_item_visible")
    def hotbarBundleVisible(self, index):
        return False

    # ==================== 搜索 ====================

    @ViewBinder.binding(ViewBinder.BF_ToggleChanged, "#shift_switch_toggle")
    def onShiftToggle(self, args):
        self.shiftMode = bool(args.get("state"))

    @ViewBinder.binding(ViewBinder.BF_EditChanged | ViewBinder.BF_EditFinished,
                        "#Ae2TerminalUI.searchEditText")
    def onSearchChanged(self, args):
        self.searchText = args.get("Text") or ""
        self.applyFilter()
        self.UpdateScreen()

    # ==================== 物品锁 / 覆盖层 ====================

    def lockValue(self, item):
        if not item:
            return 0
        data = item.get("userData")
        if not isinstance(data, dict):
            return 0
        value = data.get("minecraft:item_lock")
        if isinstance(value, dict):
            value = value.get("__value__")
        try:
            return int(value or 0)
        except Exception:
            return 0

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, NETWORK_COLLECTION, "#item_lock")
    def networkItemLock(self, index):
        return self.lockValue(self.networkItem(index)) != 0

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, NETWORK_COLLECTION, "#item_lock_in_slot")
    def networkItemLockInSlot(self, index):
        return self.lockValue(self.networkItem(index)) == 1

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, NETWORK_COLLECTION, "#item_lock_in_inventory")
    def networkItemLockInInventory(self, index):
        return self.lockValue(self.networkItem(index)) == 2

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, NETWORK_COLLECTION, "#item_container_transfer_mode")
    def networkItemTransferMode(self, index):
        return False

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, INVENTORY_COLLECTION, "#item_lock")
    def inventoryItemLock(self, index):
        return self.lockValue(self.bagItem(index + 9)) != 0

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, INVENTORY_COLLECTION, "#item_lock_in_slot")
    def inventoryItemLockInSlot(self, index):
        return self.lockValue(self.bagItem(index + 9)) == 1

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, INVENTORY_COLLECTION, "#item_lock_in_inventory")
    def inventoryItemLockInInventory(self, index):
        return self.lockValue(self.bagItem(index + 9)) == 2

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, INVENTORY_COLLECTION, "#item_container_transfer_mode")
    def inventoryItemTransferMode(self, index):
        return False

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, HOTBAR_COLLECTION, "#item_lock")
    def hotbarItemLock(self, index):
        return self.lockValue(self.bagItem(index)) != 0

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, HOTBAR_COLLECTION, "#item_lock_in_slot")
    def hotbarItemLockInSlot(self, index):
        return self.lockValue(self.bagItem(index)) == 1

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, HOTBAR_COLLECTION, "#item_lock_in_inventory")
    def hotbarItemLockInInventory(self, index):
        return self.lockValue(self.bagItem(index)) == 2

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, HOTBAR_COLLECTION, "#item_container_transfer_mode")
    def hotbarItemTransferMode(self, index):
        return False

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#inventory_selected_item_lock_in_inventory")
    def selectedLockInInventory(self):
        return False

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#inventory_selected_item_lock_in_slot")
    def selectedLockInSlot(self):
        return False

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#pocket_stack_splitting_overlay_visible")
    def pocketStackSplittingOverlayVisible(self):
        return False

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#classic_stack_splitting_overlay_visible")
    def classicStackSplittingOverlayVisible(self):
        return False

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#progressive_select_down_visible")
    def progressiveSelectDownVisible(self):
        return False

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#progressive_select_up_visible")
    def progressiveSelectUpVisible(self):
        return False

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#progressive_select_left_side_visible")
    def progressiveSelectLeftVisible(self):
        return False

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#progressive_select_right_side_visible")
    def progressiveSelectRightVisible(self):
        return False

    # ==================== 小工具 ====================

    def networkItem(self, index):
        if index < 0 or index >= len(self.items):
            return None
        return self.items[index][0]

    def bagItem(self, slot):
        inv = self.clientSystem.inventory if self.clientSystem else []
        if slot < 0 or slot >= len(inv):
            return None
        return inv[slot]

    def itemIdAux(self, item):
        if not item:
            return 0
        try:
            info = self.itemComponent.GetItemBasicInfo(
                Ae2Util.nameOf(item), Ae2Util.auxOf(item), Ae2Util.isEnchanted(item))
            return info.get("id_aux") or 0
        except Exception:
            return 0

    def stackText(self, item):
        if not item:
            return ""
        count = Ae2Util.countOf(item)
        return str(count) if count > 1 else ""

    def hoverTextOf(self, item):
        if not item:
            return ""
        try:
            text = self.itemComponent.GetItemFormattedHoverText(
                Ae2Util.nameOf(item), Ae2Util.auxOf(item), True, item.get("userData"))
            return (text or "").replace(":hollow_star:", "").replace(":solid_star:", "")
        except Exception:
            return Ae2Util.nameOf(item)

    def durabilityVisible(self, item):
        if not item:
            return False
        try:
            dur = int(item.get("durability") or 0)
            if dur == 0:
                return False
            maxDur = int(self.itemComponent.GetItemBasicInfo(
                Ae2Util.nameOf(item), Ae2Util.auxOf(item)).get("maxDurability") or 0)
            return maxDur > 0 and dur < maxDur
        except Exception:
            return False

    def durabilityTotal(self, item):
        if not item:
            return 0
        try:
            return int(self.itemComponent.GetItemBasicInfo(
                Ae2Util.nameOf(item), Ae2Util.auxOf(item)).get("maxDurability") or 0)
        except Exception:
            return 0

    def durabilityCurrent(self, item):
        if not item:
            return 0
        try:
            return int(item.get("durability") or 0)
        except Exception:
            return 0
