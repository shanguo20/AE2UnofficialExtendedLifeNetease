# -*- coding: utf-8 -*-
"""通用容器交互：把物品在「方块格子」「玩家背包」「光标」「地面」之间搬。

只管**机制**，不知道任何方块的规则 —— 规则由 ContainerAdapter 提供。
以后新增一个自管槽位的方块（窑坑之类），只要写一个 Adapter 再 registerAdapter()
一行，本文件不用改。

现在搬进来的是 take / half / place（`_takeFromCell` / `_takeFromBag` / `place`）；
auto / drop / drop_held / take_mold / coalesce / select / drag_allocate 还在服务端
系统里，这里先直接转过去 —— 第二步再逐个搬（select 和 drag 牵扯触屏手势，风险高）。
"""
from SwAe2Scripts.common import config as Const
from SwAe2Scripts.common import item_util as ItemUtil
from SwAe2Scripts.server.container.slot_key import DragAllocation


class ContainerService(object):

    def __init__(self, serverSystem):
        self.server = serverSystem
        self.factories = {}  # blockName -> Adapter 类

    # ==================== 适配器注册 ====================

    def registerAdapter(self, blockName, factory):
        """登记 方块名 -> Adapter 类。新增一个容器方块只加这一行。"""
        self.factories[blockName] = factory

    def makeAdapter(self, blockName, playerId, blockPos, dimension):
        factory = self.factories.get(blockName)
        if factory is None:
            return None
        return factory(self.server, playerId, blockPos, dimension, blockName)

    # ==================== 事件入口 ====================

    def onSlotAction(self, args):
        """界面上的容器操作总入口。按 action 分派，槽位号由 Adapter 换算。"""
        action = args.get("action")
        collectionName = args.get("collectionName")
        collectionIndex = args.get("collectionIndex")
        playerId = args.get("playerId")
        blockPos = args.get("blockPos")
        dimension = args.get("dimension")
        blockName = args.get("blockName")
        if not playerId or blockPos is None or dimension is None or not blockName:
            return

        adapter = self.makeAdapter(blockName, playerId, blockPos, dimension)
        if adapter is None:
            return
        slot = adapter.getSlotByCollection(collectionName, collectionIndex)
        server = self.server

        # ---- 已搬进本服务 ----
        if action == "take":
            self.take(adapter, collectionName, collectionIndex, slot)
            return
        if action == "half":
            # 右键：光标空则拿一半，光标有则放 1 个
            if server.held.get(playerId):
                self.place(adapter, collectionName, collectionIndex, slot, oneOnly=True)
            else:
                self.take(adapter, collectionName, collectionIndex, slot, isHalf=True)
            return
        if action == "place":
            # oneOnly：拖拽均分逐格只放 1 个，其余留在光标上
            self.place(adapter, collectionName, collectionIndex, slot,
                       oneOnly=bool(args.get("oneOnly")))
            return
        if action == "auto":
            # shift+左键：背包格子 -> 搬进容器；容器格子 -> 搬回背包
            if collectionName in ("inventory_items", "hotbar_items"):
                self.quickMoveIn(adapter, collectionName, collectionIndex)
            elif slot is not None:
                self.quickMoveOut(adapter, slot)
            return
        if action == "drop":
            self.drop(adapter, collectionName, collectionIndex, slot, args.get("count"))
            return
        if action == "drop_held":
            # 点界面外空白区丢弃光标上的物品：用当前打开的方块定位
            opened = server.opened.get(playerId, {})
            self.dropHeld(playerId, args.get("count"),
                          opened.get("dimension", dimension))
            return
        if action == "coalesce":
            self.coalesce(adapter, collectionName, collectionIndex, slot)
            return

        # ---- 方块自己的特殊操作（如熔炼炉的"取出成品"） ----
        if adapter.onCustomAction(action, args, slot):
            return

        # ---- 还没搬（第二步的下一批）：拖拽均分与选中，牵扯触屏手势，风险最高 ----
        if action == "drag_allocate":
            server.smelterUi.handleDragAllocate(playerId, args, blockPos, dimension, blockName)
            return
        if action == "select":
            server.smelterUi.handleSelect(playerId, collectionName, collectionIndex, slot,
                                          blockPos, dimension, blockName, args)
            return

    # ==================== 取（进光标） ====================

    def take(self, adapter, collectionName, collectionIndex, slot, isHalf=False):
        """从某格取到"光标"。

        自己管容器必须由服务端执行实际移除，客户端只负责画光标 ——
        否则客户端以为拿起来了、服务端没动，就会出现"光标一个 + 背包一个"。
        """
        playerId = adapter.playerId
        if self.server.held.get(playerId):
            return
        if slot is not None:
            heldItem = self._takeFromCell(adapter, slot, isHalf)
        else:
            heldItem = self._takeFromBag(adapter, collectionName, collectionIndex, isHalf)
        if not heldItem:
            return

        # 记来源：客户端据此把来源格渲染清掉（否则看着像复制），
        # 剩余的也要优先合并回这一格，而不是盲目 Spawn 出第二堆。
        self.server.held[playerId] = {
            "item": heldItem,
            "from": (collectionName, collectionIndex),
            "source": {
                "slotKey": DragAllocation.slotKeyOf(collectionName, collectionIndex),
                "playerId": playerId,
                "blockPos": adapter.blockPos,
                "dimension": adapter.dimension,
                "blockName": adapter.blockName,
            },
        }
        # 只有触屏才把这一格设为选中：触屏没有光标，"被拿起来"只能靠选中框表示；
        # 键鼠有光标可见，再画一个选中框是多余的。
        if self.server.isTouchPlayer(playerId):
            self.server.selected[playerId] = (collectionName, collectionIndex)
            self.server.smelterUi.notifySelected(playerId)
        self.server.smelterUi.notifyHeldChanged(playerId)

    def _takeFromCell(self, adapter, slot, isHalf):
        """从容器格子取。半取时把余数写回该格。"""
        itemDict = adapter.readCell(slot)
        if not itemDict:
            return None
        itemDict = adapter.beforeTake(slot, itemDict)
        total = ItemUtil.getCount(itemDict)
        heldItem = dict(itemDict)
        if isHalf and total > 1:
            heldItem["count"] = (total + 1) // 2  # 奇数向上取整，与原版一致
            left = dict(itemDict)
            left["count"] = total - heldItem["count"]
            adapter.writeCell(slot, left)
        else:
            adapter.writeCell(slot, None)
        adapter.onChanged(slot)
        return heldItem

    def _takeFromBag(self, adapter, collectionName, collectionIndex, isHalf):
        """从玩家背包/快捷栏取。"""
        playerId = adapter.playerId
        index = self.bagIndex(collectionName, collectionIndex)
        if index is None:
            return None
        itemDict = self.bagItem(playerId, index)
        if not itemDict:
            return None
        total = ItemUtil.getCount(itemDict)
        heldItem = dict(itemDict)
        if isHalf and total > 1:
            heldItem["count"] = (total + 1) // 2
            self.bagSetCount(playerId, index, total - heldItem["count"])
        else:
            self.bagSetCount(playerId, index, 0)
        adapter.onBagChanged()
        return heldItem

    # ==================== 放（从光标出去） ====================

    def place(self, adapter, collectionName, collectionIndex, slot, oneOnly=False):
        """把光标的物品放到某格。

        **不信客户端说手上有什么**，一律以服务端记的 held 为准（防刷物品）。
        oneOnly=True 时只放 1 个（右键），其余留在光标上。
        """
        playerId = adapter.playerId
        held = self.server.held.get(playerId)
        if not held:
            return
        itemDict = held["item"]
        putCount = 1 if oneOnly else ItemUtil.getCount(itemDict)
        total = ItemUtil.getCount(itemDict)

        if slot is not None:
            if not adapter.canPut(slot, itemDict):
                return
            stored = adapter.readCell(slot)
            if stored and not ItemUtil.isSameItem(stored, itemDict):
                return
            storedCount = ItemUtil.getCount(stored) if stored else 0
            # 容量 = min(物品堆叠上限, 槽位容量)。模具槽容量 1，所以一次只进一个
            room = min(self.maxStackOf(playerId, itemDict),
                       adapter.getSlotCapacity(slot)) - storedCount
            putCount = min(putCount, room, total)
            if putCount <= 0:
                return
            newItem = dict(itemDict)
            newItem["count"] = storedCount + putCount
            adapter.writeCell(slot, newItem)
            adapter.onChanged(slot)
        else:
            index = self.bagIndex(collectionName, collectionIndex)
            if index is None:
                return
            target = self.bagItem(playerId, index)
            if target and not ItemUtil.isSameItem(target, itemDict):
                return
            targetCount = ItemUtil.getCount(target) if target else 0
            putCount = min(putCount, self.maxStackOf(playerId, itemDict) - targetCount, total)
            if putCount <= 0:
                return
            if targetCount > 0:
                # 这格已有同类堆叠：**必须只加数量**。
                # SpawnItemToPlayerInv 是**覆盖**语义（会把这一格写成传入的物品），
                # 直接调会把原有的 40 个变成手上的 5 个。
                # SetInvItemNum 只改数量，物品本体（含 extraId 里的铸模状态）原样保留。
                self.bagSetCount(playerId, index, targetCount + putCount)
            else:
                putItem = dict(itemDict)
                putItem["count"] = putCount
                if not self.server.getPlayerItemComp(playerId).SpawnItemToPlayerInv(
                        putItem, playerId, index):
                    return
            adapter.onBagChanged()

        # 手上剩余（右键只放 1 个时会剩下）
        left = total - putCount
        if left > 0:
            itemDict["count"] = left
        else:
            self.server.held.pop(playerId, None)
        self.server.smelterUi.notifyHeldChanged(playerId)

    # ==================== 丢弃 ====================

    def drop(self, adapter, collectionName, collectionIndex, slot, count):
        """丢弃：count 为 1 丢一个、None 丢整组（与原版一致）。

        容器格子和背包格子都能丢。背包满/位置不对时**不动原数据**。
        """
        playerId = adapter.playerId
        if slot is not None:
            itemDict = adapter.readCell(slot)
            if not itemDict:
                return
            total = ItemUtil.getCount(itemDict)
            dropCount = total if count is None else min(int(count), total)
            if dropCount <= 0:
                return
            self.spawnDropNearBlock(adapter, itemDict, dropCount)
            if dropCount >= total:
                adapter.writeCell(slot, None)
            else:
                # ⚠️ 这里必须写回：原实现只改了本地副本、没写方块实体，
                # 于是"丢一个"会凭空多出一整组（复制）。
                left = dict(itemDict)
                left["count"] = total - dropCount
                adapter.writeCell(slot, left)
            adapter.onChanged(slot)
            return

        index = self.bagIndex(collectionName, collectionIndex)
        if index is None:
            return
        itemDict = self.bagItem(playerId, index)
        if not itemDict:
            return
        total = ItemUtil.getCount(itemDict)
        dropCount = total if count is None else min(int(count), total)
        if dropCount <= 0:
            return
        self.spawnDropAtPlayer(playerId, itemDict, dropCount, adapter.dimension)
        self.bagSetCount(playerId, index, total - dropCount)
        adapter.onBagChanged()

    def dropHeld(self, playerId, count, dimension):
        """丢弃光标上拿着的物品（点击界面外空白区）。

        count 为 1 丢一个、None 丢全部（与原版 cursor_drop_one / cursor_drop_all 一致）。
        物品在服务端内存里，客户端只发请求。
        """
        held = self.server.held.get(playerId)
        if not held:
            return
        itemDict = held["item"]
        total = ItemUtil.getCount(itemDict)
        dropCount = total if count is None else min(int(count), total)
        if dropCount <= 0:
            return
        self.spawnDropAtPlayer(playerId, itemDict, dropCount, dimension)
        left = total - dropCount
        if left > 0:
            itemDict["count"] = left
        else:
            self.server.held.pop(playerId, None)
        self.server.smelterUi.notifyHeldChanged(playerId)

    def spawnDropAtPlayer(self, playerId, itemDict, count, dimension):
        """在玩家脚下生成掉落物。"""
        dropItem = dict(itemDict)
        dropItem["count"] = count
        pos = self.server.engineCompFactory.CreatePos(playerId).GetPos()
        entityId = self.server.CreateEngineItemEntity(dropItem, dimension, pos)
        self.server.throwDrop(entityId, playerId)

    def spawnDropNearBlock(self, adapter, itemDict, count):
        """在容器方块上方一格的中心生成掉落物。"""
        dropItem = dict(itemDict)
        dropItem["count"] = count
        pos = (adapter.blockPos[0] + 0.5, adapter.blockPos[1] + 1.0, adapter.blockPos[2] + 0.5)
        entityId = self.server.CreateEngineItemEntity(dropItem, adapter.dimension, pos)
        self.server.throwDrop(entityId, adapter.playerId)

    # ==================== 双击合堆 ====================

    def coalesce(self, adapter, collectionName, collectionIndex, slot):
        """双击合堆：把玩家背包里同种物品并进被双击的那一格。

        只处理"背包 -> 目标格"一个方向；目标格可以是容器槽，也可以是背包格。
        逐格塞到堆叠上限为止，背包里其他位置的同类相应扣减。
        """
        playerId = adapter.playerId
        index = None
        if slot is not None:
            target = adapter.readCell(slot)
        else:
            index = self.bagIndex(collectionName, collectionIndex)
            if index is None:
                return
            target = self.bagItem(playerId, index)
        if not target:
            return

        maxStack = self.maxStackOf(playerId, target)
        total = ItemUtil.getCount(target)
        room = maxStack - total
        if room <= 0:
            return

        comp = self.server.getPlayerItemComp(playerId)
        others = comp.GetPlayerAllItems(
            self.server.minecraftEnum.ItemPosType.INVENTORY, True)
        targetIndex = None if slot is not None else index
        # 倒序：优先从靠后的格子收集，减少目标格附近的抖动
        for bagIndex in range(len(others) - 1, -1, -1):
            if bagIndex == targetIndex:
                continue
            other = others[bagIndex]
            if not other or not ItemUtil.isSameItem(other, target):
                continue
            otherCount = ItemUtil.getCount(other)
            moveCount = min(otherCount, room)
            if moveCount <= 0:
                continue
            self.bagSetCount(playerId, bagIndex, otherCount - moveCount)
            total += moveCount
            room -= moveCount
            if room <= 0:
                break

        if total == ItemUtil.getCount(target):
            return  # 什么都没合到
        newItem = dict(target)
        newItem["count"] = total
        if slot is not None:
            adapter.writeCell(slot, newItem)
            adapter.onChanged(slot)
        else:
            self.bagSetCount(playerId, index, total)
        adapter.onBagChanged()

    def moveTouchTo(self, adapter, fromCollection, fromIndex, toCollection, toIndex):
        """触屏点选：把源格物品移动到目标格（不经过 held）。"""
        playerId = adapter.playerId
        fromSlot = adapter.getSlotByCollection(fromCollection, fromIndex)
        toSlot = adapter.getSlotByCollection(toCollection, toIndex)
        if fromSlot is not None:
            source = adapter.readCell(fromSlot)
        else:
            fromBag = self.bagIndex(fromCollection, fromIndex)
            source = self.bagItem(playerId, fromBag) if fromBag is not None else None
        if not source:
            return
        if toSlot is not None:
            if not adapter.canPut(toSlot, source):
                return
            target = adapter.readCell(toSlot)
            if target and not ItemUtil.isSameItem(target, source):
                return
            adapter.writeCell(toSlot, dict(source))
            adapter.onChanged(toSlot)
        else:
            toBag = self.bagIndex(toCollection, toIndex)
            if toBag is None:
                return
            target = self.bagItem(playerId, toBag)
            if target and not ItemUtil.isSameItem(target, source):
                return
            self.server.getPlayerItemComp(playerId).SpawnItemToPlayerInv(
                dict(source), playerId, toBag)
            adapter.onBagChanged()
        if fromSlot is not None:
            adapter.writeCell(fromSlot, None)
            adapter.onChanged(fromSlot)
        else:
            fromBag = self.bagIndex(fromCollection, fromIndex)
            if fromBag is not None:
                self.bagSetCount(playerId, fromBag, 0)
            adapter.onBagChanged()

    # ==================== 快速移动（shift+左键） ====================

    def quickMoveIn(self, adapter, collectionName, collectionIndex):
        """背包某格 -> 容器槽。往哪些槽试由 Adapter 决定。"""
        playerId = adapter.playerId
        index = self.bagIndex(collectionName, collectionIndex)
        if index is None:
            return
        itemDict = self.bagItem(playerId, index)
        if not itemDict:
            return
        slots = adapter.getTargetSlots(itemDict)
        if not slots:
            return

        maxStack = self.maxStackOf(playerId, itemDict)
        # 先找空槽；没有空槽就找同类可堆叠的槽
        emptySlot = None
        stackSlot = None
        for slot in slots:
            stored = adapter.readCell(slot)
            if not stored:
                if emptySlot is None:
                    emptySlot = slot
                continue
            if stackSlot is None and ItemUtil.isSameItem(stored, itemDict) \
                    and ItemUtil.getCount(stored) < maxStack:
                stackSlot = slot
        targetSlot = emptySlot if emptySlot is not None else stackSlot
        if targetSlot is None:
            return

        stored = adapter.readCell(targetSlot)
        moved = ItemUtil.getCount(itemDict)
        if stored:
            # ⚠️ 这里必须写回：原实现只改了本地副本、没写方块实体，
            # 于是"叠到已有堆叠"时背包被扣了、容器没加（丢物品）。
            moved = min(moved, maxStack - ItemUtil.getCount(stored))
            if moved <= 0:
                return
            stacked = dict(stored)
            stacked["count"] = ItemUtil.getCount(stored) + moved
            adapter.writeCell(targetSlot, stacked)
        else:
            newItem = dict(itemDict)
            newItem["count"] = moved
            adapter.writeCell(targetSlot, newItem)

        left = ItemUtil.getCount(itemDict) - moved
        self.bagSetCount(playerId, index, left if left > 0 else 0)
        adapter.onChanged(targetSlot)
        adapter.onBagChanged()

    def quickMoveOut(self, adapter, slot):
        """容器某槽整组 -> 玩家背包。背包满时**不动槽位**（不吞物品）。"""
        if slot is None:
            return
        playerId = adapter.playerId
        itemDict = adapter.readCell(slot)
        if not itemDict:
            return
        comp = self.server.getPlayerItemComp(playerId)
        if not comp.SpawnItemToPlayerInv(dict(itemDict), playerId):
            return
        adapter.writeCell(slot, None)
        adapter.onChanged(slot)
        adapter.onBagChanged()

    # ==================== 背包侧通用工具 ====================

    def bagIndex(self, collectionName, collectionIndex):
        """（集合名，集合内序号）-> 玩家背包索引；非背包集合返回 None。

        实现在服务端系统上（那边还有 11 个调用者），这里只是转发 ——
        保证全工程只有**一份**换算逻辑。以后可以整体搬过来。
        """
        return self.server.bagIndexFromCollection(collectionName, collectionIndex)

    def bagItem(self, playerId, index):
        """读背包某格。注意返回的是**副本**，改完必须显式写回。"""
        comp = self.server.getPlayerItemComp(playerId)
        return comp.GetPlayerItem(self.server.minecraftEnum.ItemPosType.INVENTORY,
                                  index, True)

    def bagSetCount(self, playerId, index, count):
        """只改数量，物品本体（含 extraId）保留。"""
        self.server.getPlayerItemComp(playerId).SetInvItemNum(index, count)

    def maxStackOf(self, playerId, itemDict):
        """物品的堆叠上限（引擎没给就按配置兜底）。"""
        comp = self.server.getPlayerItemComp(playerId)
        info = comp.GetItemBasicInfo(ItemUtil.getItemName(itemDict),
                                     ItemUtil.getAuxValue(itemDict))
        return info.get("maxStackSize", Const.MAX_STACK_SIZE) if info else Const.MAX_STACK_SIZE

    def spawnToBagOrDrop(self, playerId, itemDict):
        """放进背包；满了就丢在脚下 —— 总比凭空消失好。"""
        comp = self.server.getPlayerItemComp(playerId)
        if comp.SpawnItemToPlayerInv(dict(itemDict), playerId):
            return True
        pos = self.server.engineCompFactory.CreatePos(playerId).GetPos()
        dimension = self.server.engineCompFactory.CreateDimension(playerId).GetEntityDimensionId()
        entityId = self.server.CreateEngineItemEntity(dict(itemDict), dimension, pos)
        self.server.throwDrop(entityId, playerId)
        return False
