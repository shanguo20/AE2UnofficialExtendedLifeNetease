# -*- coding: utf-8 -*-
"""ME驱动器界面：10 个元件槽 + 玩家背包。"""
import time

import mod.client.extraClientApi as clientApi

from SwAe2Scripts.Common import ItemUtil
from SwAe2Scripts.Common import DragAllocation
from SwAe2Scripts.Common import CellUtil

ViewBinder = clientApi.GetViewBinderCls()
ScreenNode = clientApi.GetScreenNodeCls()

DRIVE_COLLECTION = "drive_cells"
INVENTORY_COLLECTION = "inventory_items"
HOTBAR_COLLECTION = "hotbar_items"
SLOT_COUNT = 10


class DriveUI(ScreenNode):

    def __init__(self, namespace, name, param):
        ScreenNode.__init__(self, namespace, name, param)
        param = param or {}
        self.clientSystem = param.get("clientSystem")
        self.pos = tuple(param.get("pos") or (0, 0, 0))
        self.dim = param.get("dim")
        self.itemComp = clientApi.GetEngineCompFactory().CreateItem(clientApi.GetLevelId())
        self.cells = [None] * SLOT_COUNT
        self.priority = 0
        self.capacityText = ""
        self.frameCount = 0
        self.playerTakeItem = None
        self.selectedSlot = None
        self.buttonDown = False
        self.dragSource = None
        self.dragSlots = []
        self.dragSnapshot = None
        self.dragArmed = False
        self.dragPendingPlace = None
        self.dragStamp = 0.0
        self.rightButtonDown = False
        self.rightDragSlots = set()
        self.touchLastCell = None
        self.touchLastTime = 0.0
        self.touchPending = None
        self.gestureDownCell = None
        self.touchCaptured = None
        self.touchSelectedOnce = False

    def Create(self):
        self.requestData()

    def Update(self):
        self.frameCount += 1
        if self.clientSystem and self.clientSystem.inventoryDirty and self.frameCount % 10 == 0:
            self.clientSystem.inventoryDirty = False
            self.UpdateScreen()

    def Destroy(self):
        self.clientSystem.NotifyToServer("Ae2Close", {"pos": self.pos, "dim": self.dim})

    @ViewBinder.binding(ViewBinder.BF_ButtonClickUp, "button.close")
    def onCloseButton(self, args):
        clientApi.PopScreen()

    def requestData(self):
        self.clientSystem.NotifyToServer("Ae2DriveRequest", {"pos": self.pos, "dim": self.dim})

    def setCells(self, cells):
        self.cells = list(cells[:SLOT_COUNT])
        while len(self.cells) < SLOT_COUNT:
            self.cells.append(None)
        self.UpdateScreen()

    def SetDriveInfo(self, priority, capacityText):
        self.priority = int(priority or 0)
        self.capacityText = capacityText
        self.UpdateScreen()

    @ViewBinder.binding(ViewBinder.BF_BindString, "#drive_info_text")
    def OnDriveInfoText(self):
        return u"容量 %s    优先级 %d" % (self.capacityText, self.priority)

    @ViewBinder.binding(ViewBinder.BF_ButtonClickUp, "button.priority_down")
    def onPriorityDown(self, args):
        self.clientSystem.NotifyToServer("Ae2DrivePriority", {
            "pos": self.pos, "dim": self.dim, "priority": self.priority - 1})

    @ViewBinder.binding(ViewBinder.BF_ButtonClickUp, "button.priority_up")
    def onPriorityUp(self, args):
        self.clientSystem.NotifyToServer("Ae2DrivePriority", {
            "pos": self.pos, "dim": self.dim, "priority": self.priority + 1})

    def SetHeldItem(self, item, source=None):
        self.playerTakeItem = item
        self.UpdateScreen()

    def SetSelectedSlot(self, selected):
        self.selectedSlot = selected
        self.UpdateScreen()

    # ==================== 光标物品绑定 ====================

    def _cursorItem(self):
        return self.playerTakeItem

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

    def _cursorUserData(self, key):
        item = self._cursorItem()
        userData = item.get("userData") if item else None
        return userData.get(key) if isinstance(userData, dict) else None

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#inventory_selected_top_layer_1_visible")
    def OnCursorTopLayer1Visible(self):
        return bool(self._cursorUserData("top_layer_1"))

    @ViewBinder.binding(ViewBinder.BF_BindString, "#inventory_selected_top_layer_1_texture")
    def OnCursorTopLayer1Texture(self):
        return self._cursorUserData("top_layer_1") or ""

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#inventory_selected_top_layer_2_visible")
    def OnCursorTopLayer2Visible(self):
        return bool(self._cursorUserData("top_layer_2"))

    @ViewBinder.binding(ViewBinder.BF_BindString, "#inventory_selected_top_layer_2_texture")
    def OnCursorTopLayer2Texture(self):
        return self._cursorUserData("top_layer_2") or ""

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#inventory_selected_top_layer_3_visible")
    def OnCursorTopLayer3Visible(self):
        return bool(self._cursorUserData("top_layer_3"))

    @ViewBinder.binding(ViewBinder.BF_BindString, "#inventory_selected_top_layer_3_texture")
    def OnCursorTopLayer3Texture(self):
        return self._cursorUserData("top_layer_3") or ""

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#inventory_selected_bottom_layer_1_visible")
    def OnCursorBottomLayer1Visible(self):
        return bool(self._cursorUserData("bottom_layer_1"))

    @ViewBinder.binding(ViewBinder.BF_BindString, "#inventory_selected_bottom_layer_1_texture")
    def OnCursorBottomLayer1Texture(self):
        return self._cursorUserData("bottom_layer_1") or ""

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#inventory_selected_bottom_layer_2_visible")
    def OnCursorBottomLayer2Visible(self):
        return bool(self._cursorUserData("bottom_layer_2"))

    @ViewBinder.binding(ViewBinder.BF_BindString, "#inventory_selected_bottom_layer_2_texture")
    def OnCursorBottomLayer2Texture(self):
        return self._cursorUserData("bottom_layer_2") or ""

    # ==================== 点击 ====================

    @ViewBinder.binding(ViewBinder.BF_ButtonClickDown, "button.container_take_all_place_all")
    def onSlotTakeAll(self, args):
        if self._isTouchMode():
            self.touchPending = (args.get("#collection_name"), args.get("#collection_index"))
            self.gestureDownCell = self.touchPending
            return
        if self._dragActive():
            return
        self._resetDrag()
        self.buttonDown = True
        collection = args.get("#collection_name")
        index = args.get("#collection_index")
        self.dragSource = (collection, index)
        if self.playerTakeItem is not None:
            self.dragPendingPlace = (collection, index)
        else:
            self.sendAction("take", args)

    @ViewBinder.binding(ViewBinder.BF_ButtonClickUp, "button.container_take_all_place_all")
    def onSlotTakeAllUp(self, args):
        if self._isTouchMode():
            upCell = (args.get("#collection_name"), args.get("#collection_index"))
            moved = self.gestureDownCell is not None and self.gestureDownCell != upCell
            dragged = self.dragArmed or len(self.dragSlots) > 1
            pending = self.touchPending
            self.touchPending = None
            self.gestureDownCell = None
            if dragged:
                if self.selectedSlot:
                    self.sendSelect(self.selectedSlot[0], self.selectedSlot[1])
                    self.selectedSlot = None
                self._resetDrag()
            elif pending and not moved and not self.touchSelectedOnce:
                self.sendSelect(pending[0], pending[1])
            self.touchSelectedOnce = False
            self.touchCaptured = None
            return
        self._finishDrag()

    @ViewBinder.binding(ViewBinder.BF_ButtonClickDown, "button.container_take_half_place_one")
    def onSlotTakeOne(self, args):
        if self._isTouchMode():
            self.touchPending = (args.get("#collection_name"), args.get("#collection_index"))
            return
        self.rightButtonDown = True
        self.rightDragSlots = set()
        collection = args.get("#collection_name")
        index = args.get("#collection_index")
        self.rightDragSlots.add((collection, index))
        self.handleSlot(args, half=True)

    @ViewBinder.binding(ViewBinder.BF_ButtonClickUp, "button.container_take_half_place_one")
    def onSlotTakeOneUp(self, args):
        self.rightButtonDown = False
        self.rightDragSlots = set()
        self.touchLastCell = None
        self.touchLastTime = 0.0
        self.touchPending = None
        self.gestureDownCell = None
        self.touchCaptured = None
        self.touchSelectedOnce = False

    @ViewBinder.binding(ViewBinder.BF_ButtonClickDown, "button.container_auto_place")
    def onAutoPlace(self, args):
        self.sendAction("auto", args)

    @ViewBinder.binding(ViewBinder.BF_ButtonClickDown, "button.coalesce_stack")
    def onCoalesce(self, args):
        self.sendAction("coalesce", args)

    @ViewBinder.binding(ViewBinder.BF_ButtonClickDown, "button.drop_one")
    def onDropOne(self, args):
        self.sendAction("drop", args, 1)

    @ViewBinder.binding(ViewBinder.BF_ButtonClickDown, "button.drop_all")
    def onDropAll(self, args):
        self.sendAction("drop", args, None)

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

    @ViewBinder.binding(ViewBinder.BF_ButtonClick, "button.shape_drawing")
    def onShapeDrawing(self, args):
        if self._isTouchMode():
            self._onTouchShapeDrawing(args.get("#collection_name"), args.get("#collection_index"))
            return
        if self.rightButtonDown:
            if not self.playerTakeItem:
                return
            collection = args.get("#collection_name")
            index = args.get("#collection_index")
            if (collection, index) in self.rightDragSlots:
                return
            self.rightDragSlots.add((collection, index))
            self.sendAction("place", args, extra={"oneOnly": True})
            return
        if not self.buttonDown or not self.playerTakeItem:
            return
        collection = args.get("#collection_name")
        index = args.get("#collection_index")
        if not self.dragArmed:
            self._armDrag()
        if not self.dragArmed:
            return
        for data in self.dragSlots:
            if data["collectionName"] == collection and data["collectionIndex"] == index:
                return
        if collection == DRIVE_COLLECTION and not CellUtil.isCell(self.dragSnapshot["item"]):
            return
        item = self._itemAt(collection, index)
        if item is not None and not ItemUtil.sameItem(item, self.dragSnapshot["item"]):
            return
        self.dragSlots.append({
            "slotKey": DragAllocation.slotKeyOf(collection, index),
            "collectionName": collection,
            "collectionIndex": index,
            "item": item,
            "baseCount": ItemUtil.countOf(item) if item else 0,
        })
        self._applyDrag()

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#classic_stack_splitting_overlay_visible")
    def OnClassicStackSplittingOverlayVisible(self):
        return False

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#pocket_stack_splitting_overlay_visible")
    def OnPocketStackSplittingOverlayVisible(self):
        return False

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#progressive_select_down_visible")
    def OnProgressiveSelectDownVisible(self):
        return False

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#progressive_select_up_visible")
    def OnProgressiveSelectUpVisible(self):
        return False

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#progressive_select_left_side_visible")
    def OnProgressiveSelectLeftSideVisible(self):
        return False

    @ViewBinder.binding(ViewBinder.BF_BindBool, "#progressive_select_right_side_visible")
    def OnProgressiveSelectRightSideVisible(self):
        return False

    def _resetDrag(self):
        self.dragSource = None
        self.dragSlots = []
        self.dragSnapshot = None
        self.dragArmed = False
        self.dragPendingPlace = None

    def _dragActive(self):
        return self.dragArmed and (time.time() - self.dragStamp) < 0.8

    def _itemAt(self, collection, index):
        if collection == DRIVE_COLLECTION:
            return self.cellAt(index)
        inv = self.clientSystem.inventory if self.clientSystem else []
        slot = index + 9 if collection == INVENTORY_COLLECTION else index
        return inv[slot] if 0 <= slot < len(inv) else None

    def _armDrag(self):
        if not self.dragSource or not self.playerTakeItem:
            return
        collection, index = self.dragSource
        sourceKey = DragAllocation.slotKeyOf(collection, index)
        if not sourceKey:
            return
        self.dragArmed = True
        self.dragPendingPlace = None
        self.dragSnapshot = {
            "slotKey": sourceKey,
            "item": dict(self.playerTakeItem),
            "count": ItemUtil.countOf(self.playerTakeItem),
        }
        self.dragSlots = [{
            "slotKey": sourceKey,
            "collectionName": collection,
            "collectionIndex": index,
            "item": None,
            "baseCount": 0,
        }]

    def _applyDrag(self, touch=False):
        if not self.dragSnapshot or len(self.dragSlots) < 2:
            return
        self.dragStamp = time.time()
        mode = DragAllocation.MODE_TOUCH if touch else DragAllocation.MODE_MOUSE
        candidates = [{
            "slotKey": data["slotKey"],
            "item": data["item"],
            "baseCount": data["baseCount"],
        } for data in self.dragSlots]
        result = DragAllocation.allocate(
            self.dragSnapshot["slotKey"], candidates, self.dragSnapshot["item"],
            self.dragSnapshot["count"], 64, mode)
        for change in result.get("changes") or []:
            parsed = DragAllocation.parseSlotKey(change["slotKey"])
            if parsed and parsed[0] == "drive":
                slot = parsed[1]
                if 0 <= slot < len(self.cells):
                    self.cells[slot] = change["item"]
        if not touch:
            cursor = result.get("cursor")
            self.playerTakeItem = (cursor or {}).get("item")
        self.UpdateScreen()
        self.sendAction("drag_allocate", {"#collection_name": None, "#collection_index": None}, extra={
            "frozen": {
                "cursorKey": result.get("remainderKey") or self.dragSnapshot["slotKey"],
                "count": self.dragSnapshot["count"],
                "item": dict(self.dragSnapshot["item"]),
                "mode": mode,
            },
            "candidates": candidates,
        })

    def _onTouchShapeDrawing(self, collection, index):
        if self.gestureDownCell == (collection, index):
            return
        slot = index if collection == DRIVE_COLLECTION else None
        item = self._itemAt(collection, index)
        sourceKey = None
        if self.selectedSlot:
            sourceKey = DragAllocation.slotKeyOf(self.selectedSlot[0], self.selectedSlot[1])
        if not sourceKey:
            if item is None:
                return
            if self.touchCaptured == (collection, index):
                return
            self.touchCaptured = (collection, index)
            self.touchSelectedOnce = True
            self.sendSelect(collection, index)
            return
        slotKey = DragAllocation.slotKeyOf(collection, index)
        if not slotKey or slotKey == sourceKey:
            return
        for data in self.dragSlots:
            if data["slotKey"] == slotKey:
                return
        if not self.dragArmed:
            sourceCollection, sourceIndex = self.selectedSlot
            sourceItem = self._itemAt(sourceCollection, sourceIndex)
            if sourceItem is None:
                return
            self.dragArmed = True
            self.dragSnapshot = {
                "slotKey": sourceKey,
                "item": dict(sourceItem),
                "count": ItemUtil.countOf(sourceItem),
            }
            self.dragSlots = [{
                "slotKey": sourceKey,
                "collectionName": sourceCollection,
                "collectionIndex": sourceIndex,
                "item": sourceItem,
                "baseCount": ItemUtil.countOf(sourceItem),
            }]
        if collection == DRIVE_COLLECTION and not CellUtil.isCell(self.dragSnapshot["item"]):
            return
        if item is not None and not ItemUtil.sameItem(item, self.dragSnapshot["item"]):
            return
        self.dragSlots.append({
            "slotKey": slotKey,
            "collectionName": collection,
            "collectionIndex": index,
            "item": item,
            "baseCount": ItemUtil.countOf(item) if item else 0,
        })
        self.touchSelectedOnce = True
        self._applyDrag(touch=True)

    def _finishDrag(self):
        pending = self.dragPendingPlace
        chainLength = len(self.dragSlots)
        armed = self.dragArmed
        self.buttonDown = False
        self._resetDrag()
        if pending and not armed and chainLength <= 1 and self.playerTakeItem is not None:
            self.sendAction("place", {
                "#collection_name": pending[0], "#collection_index": pending[1]})

    def sendSelect(self, collection, index):
        self.clientSystem.NotifyToServer("Ae2SlotAction", {
            "action": "select",
            "collectionName": collection,
            "collectionIndex": index,
            "playerId": clientApi.GetLocalPlayerId(),
            "blockPos": self.pos,
            "dimension": self.dim,
            "blockName": "sw_ae2:drive",
        })

    def sendAction(self, action, args, count=None, extra=None):
        payload = {
            "action": action,
            "collectionName": args.get("#collection_name"),
            "collectionIndex": args.get("#collection_index"),
            "playerId": clientApi.GetLocalPlayerId(),
            "blockPos": self.pos,
            "dimension": self.dim,
            "blockName": "sw_ae2:drive",
        }
        if count is not None:
            payload["count"] = count
        if extra:
            payload.update(extra)
        self.clientSystem.NotifyToServer("Ae2SlotAction", payload)

    def _isTouchMode(self):
        try:
            viewComp = clientApi.GetEngineCompFactory().CreatePlayerView(
                clientApi.GetLocalPlayerId())
            return viewComp.GetToggleOption("INPUT_MODE") == 1
        except Exception:
            return False

    def handleSlot(self, args, half=False):
        collection = args.get("#collection_name")
        index = args.get("#collection_index")
        if collection is None or index is None:
            return
        if self._isTouchMode():
            key = (collection, index)
            now = time.time()
            if self.touchLastCell == key and now - self.touchLastTime < 0.3:
                return
            self.touchLastCell = key
            self.touchLastTime = now
            action = "select"
        elif half:
            action = "half"
        elif self.playerTakeItem is not None:
            action = "place"
        else:
            action = "take"
        self.clientSystem.NotifyToServer("Ae2SlotAction", {
            "action": action,
            "collectionName": collection,
            "collectionIndex": index,
            "playerId": clientApi.GetLocalPlayerId(),
            "blockPos": self.pos,
            "dimension": self.dim,
            "blockName": "sw_ae2:drive",
        })

    # ==================== 驱动器元件 ====================

    @ViewBinder.binding(ViewBinder.BF_BindInt, "#drive_cell_count")
    def driveCellCount(self):
        return SLOT_COUNT

    @ViewBinder.binding_collection(ViewBinder.BF_BindInt, DRIVE_COLLECTION, "#item_id_aux")
    def driveItemIdAux(self, index):
        return self.itemIdAux(self.cellAt(index))

    @ViewBinder.binding_collection(ViewBinder.BF_BindString, DRIVE_COLLECTION, "#inventory_stack_count")
    def driveItemCount(self, index):
        return self.stackText(self.cellAt(index))

    @ViewBinder.binding_collection(ViewBinder.BF_BindString, DRIVE_COLLECTION, "#hover_text")
    def driveHoverText(self, index):
        item = self.cellAt(index)
        return self.hoverTextOf(item) if item else None

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, DRIVE_COLLECTION, "#is_selected_slot")
    def driveSelected(self, index):
        return self.selectedSlot == (DRIVE_COLLECTION, index)

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, DRIVE_COLLECTION, "#item_lock")
    def driveLock(self, index):
        return self.lockValue(self.cellAt(index)) != 0

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, DRIVE_COLLECTION, "#item_lock_in_slot")
    def driveLockInSlot(self, index):
        return self.lockValue(self.cellAt(index)) == 1

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, DRIVE_COLLECTION, "#item_lock_in_inventory")
    def driveLockInInventory(self, index):
        return self.lockValue(self.cellAt(index)) == 2

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, DRIVE_COLLECTION, "#item_container_transfer_mode")
    def driveTransferMode(self, index):
        return False

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, DRIVE_COLLECTION, "#empty_cell_image_visible")
    def driveEmptyOverlay(self, index):
        return self.cellAt(index) is None

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, DRIVE_COLLECTION, "#item_durability_visible")
    def driveDurabilityVisible(self, index):
        return self.durabilityVisible(self.cellAt(index))

    @ViewBinder.binding_collection(ViewBinder.BF_BindInt, DRIVE_COLLECTION, "#item_durability_total_amount")
    def driveDurabilityTotal(self, index):
        return self.durabilityTotal(self.cellAt(index))

    @ViewBinder.binding_collection(ViewBinder.BF_BindInt, DRIVE_COLLECTION, "#item_durability_current_amount")
    def driveDurabilityCurrent(self, index):
        return self.durabilityCurrent(self.cellAt(index))

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, DRIVE_COLLECTION, "#bundle_selected_item_visible")
    def driveBundleVisible(self, index):
        return False

    # ==================== 背包 ====================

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

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, INVENTORY_COLLECTION, "#item_lock")
    def inventoryLock(self, index):
        return self.lockValue(self.bagItem(index + 9)) != 0

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, INVENTORY_COLLECTION, "#item_lock_in_slot")
    def inventoryLockInSlot(self, index):
        return self.lockValue(self.bagItem(index + 9)) == 1

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, INVENTORY_COLLECTION, "#item_lock_in_inventory")
    def inventoryLockInInventory(self, index):
        return self.lockValue(self.bagItem(index + 9)) == 2

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, INVENTORY_COLLECTION, "#item_container_transfer_mode")
    def inventoryTransferMode(self, index):
        return False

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

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, HOTBAR_COLLECTION, "#item_lock")
    def hotbarLock(self, index):
        return self.lockValue(self.bagItem(index)) != 0

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, HOTBAR_COLLECTION, "#item_lock_in_slot")
    def hotbarLockInSlot(self, index):
        return self.lockValue(self.bagItem(index)) == 1

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, HOTBAR_COLLECTION, "#item_lock_in_inventory")
    def hotbarLockInInventory(self, index):
        return self.lockValue(self.bagItem(index)) == 2

    @ViewBinder.binding_collection(ViewBinder.BF_BindBool, HOTBAR_COLLECTION, "#item_container_transfer_mode")
    def hotbarTransferMode(self, index):
        return False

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

    # ==================== 工具 ====================

    def cellAt(self, index):
        if index < 0 or index >= len(self.cells):
            return None
        return self.cells[index]

    def bagItem(self, slot):
        inv = self.clientSystem.inventory if self.clientSystem else []
        if slot < 0 or slot >= len(inv):
            return None
        return inv[slot]

    def itemIdAux(self, item):
        if not item:
            return 0
        try:
            info = self.itemComp.GetItemBasicInfo(
                ItemUtil.nameOf(item), ItemUtil.auxOf(item), ItemUtil.isEnchanted(item))
            return info.get("id_aux") or 0
        except Exception:
            return 0

    def stackText(self, item):
        if not item:
            return ""
        count = ItemUtil.countOf(item)
        return str(count) if count > 1 else ""

    def hoverTextOf(self, item):
        if not item:
            return ""
        try:
            text = self.itemComp.GetItemFormattedHoverText(
                ItemUtil.nameOf(item), ItemUtil.auxOf(item), True, item.get("userData"))
            return (text or "").replace(":hollow_star:", "").replace(":solid_star:", "")
        except Exception:
            return ItemUtil.nameOf(item)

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

    def durabilityVisible(self, item):
        if not item:
            return False
        try:
            dur = int(item.get("durability") or 0)
            if dur == 0:
                return False
            maxDur = int(self.itemComp.GetItemBasicInfo(
                ItemUtil.nameOf(item), ItemUtil.auxOf(item)).get("maxDurability") or 0)
            return maxDur > 0 and dur < maxDur
        except Exception:
            return False

    def durabilityTotal(self, item):
        if not item:
            return 0
        try:
            return int(self.itemComp.GetItemBasicInfo(
                ItemUtil.nameOf(item), ItemUtil.auxOf(item)).get("maxDurability") or 0)
        except Exception:
            return 0

    def durabilityCurrent(self, item):
        if not item:
            return 0
        try:
            return int(item.get("durability") or 0)
        except Exception:
            return 0
