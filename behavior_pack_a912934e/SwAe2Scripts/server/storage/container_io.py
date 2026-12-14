# -*- coding: utf-8 -*-
"""网络存储：把存储总线背后的原版容器聚合成一张物品表。

第一版只认原版容器；所有读写都做“回读校验”，防止快照过期导致刷物品。
"""
import json

try:
    text_type = unicode
except NameError:
    text_type = str

from SwAe2Scripts.common import config, item_util as ItemUtil, cell_util

DIRECTIONS = config.DIRECTIONS


class ContainerIO(object):

    blockComp = None
    itemComp = None
    blockEntityComp = None
    chestComp = None

    # ==================== 基础读写 ====================

    @staticmethod
    def containerSize(pos, dim):
        try:
            return int(ContainerIO.itemComp.GetContainerSize(tuple(pos), dim) or 0)
        except Exception:
            return 0

    @staticmethod
    def containerKey(pos, dim):
        """大箱子两个半块归一到坐标较小的那个，避免同一份 54 格读两遍。"""
        pos = tuple(pos)
        try:
            paired = ContainerIO.chestComp.GetChestPairedPosition(pos, dim)
            if paired is not None:
                paired = tuple(paired)
                if len(paired) == 3 and paired < pos:
                    return paired
        except Exception:
            pass
        return pos

    @staticmethod
    def isContainer(pos, dim):
        try:
            block = ContainerIO.blockComp.GetBlockNew(tuple(pos), dim)
        except Exception:
            return False
        if not block:
            return False
        name = block.get("name")
        if name in config.CONTAINER_BLOCKS:
            return True
        return ContainerIO.containerSize(pos, dim) > 0

    @staticmethod
    def adjacentContainers(pos, dim):
        """返回 [(containerPos, containerKey)]，同一容器只出现一次。"""
        result = []
        seen = set()
        for dx, dy, dz in DIRECTIONS:
            npos = (pos[0] + dx, pos[1] + dy, pos[2] + dz)
            if not ContainerIO.isContainer(npos, dim):
                continue
            key = ContainerIO.containerKey(npos, dim)
            if key in seen:
                continue
            seen.add(key)
            result.append((npos, key))
        return result

    @staticmethod
    def readSlot(pos, slot, dim):
        try:
            item = ContainerIO.itemComp.GetContainerItem(tuple(pos), slot, dim, True)
        except Exception:
            return None
        return ItemUtil.cleanItem(item)

    @staticmethod
    def writeSlot(pos, slot, dim, item):
        try:
            if item:
                ok = ContainerIO.itemComp.SpawnItemToContainer(
                    ItemUtil.cleanItem(item), slot, tuple(pos), dim)
            else:
                ok = ContainerIO.itemComp.SpawnItemToContainer({}, slot, tuple(pos), dim)
            return bool(ok)
        except Exception:
            return False

    @staticmethod
    def readAll(pos, dim):
        size = ContainerIO.containerSize(pos, dim)
        items = []
        for slot in range(size):
            items.append(ContainerIO.readSlot(pos, slot, dim))
        return items

    # ==================== 网络索引 ====================

    @staticmethod
    def networkContainers(net):
        """网络里所有存储总线背后的容器，去重。"""
        containers = []
        seen = set()
        for storagePos in net.get("storages", ()):
            for cpos, key in ContainerIO.adjacentContainers(storagePos, net["dim"]):
                if key in seen:
                    continue
                seen.add(key)
                containers.append(cpos)
        return containers

    @staticmethod
    def itemDisplayName(name, aux):
        try:
            info = ContainerIO.itemComp.GetItemBasicInfo(name, aux, False)
            return info.get("name") or info.get("itemName") or name
        except Exception:
            return name

    @staticmethod
    def networkDrives(net):
        return [tuple(p) for p in net.get("drives", ())]

    @staticmethod
    def readDriveCells(pos, dim):
        data = ContainerIO.blockEntityComp.GetBlockEntityData(dim, tuple(pos))
        if data is None:
            return []
        try:
            raw = data["cells"]
        except Exception:
            raw = None
        if not raw:
            return []
        if isinstance(raw, dict) and "__value__" in raw:
            raw = raw["__value__"]
        if isinstance(raw, text_type):
            raw = raw.encode("utf-8")
        if isinstance(raw, dict):
            cells = raw
        elif isinstance(raw, str):
            try:
                cells = json.loads(raw)
            except Exception:
                cells = []
        else:
            cells = []
        if not isinstance(cells, list):
            return []
        return [ItemUtil.cleanItem(c) for c in cells]

    @staticmethod
    def writeDriveCells(pos, dim, cells):
        data = ContainerIO.blockEntityComp.GetBlockEntityData(dim, tuple(pos))
        if data is None:
            return False
        text = json.dumps([ItemUtil.cleanItem(c) for c in cells], ensure_ascii=False)
        if isinstance(text, text_type):
            text = text.encode("utf-8")
        try:
            data["cells"] = text
            return True
        except Exception:
            return False

    @staticmethod
    def buildIndex(net):
        """key -> {item, count, sources:[(kind, ...)]}"""
        index = {}
        dim = net["dim"]
        for cpos in ContainerIO.networkContainers(net):
            size = ContainerIO.containerSize(cpos, dim)
            for slot in range(size):
                item = ContainerIO.readSlot(cpos, slot, dim)
                if not item:
                    continue
                key = ItemUtil.keyOf(item)
                row = index.get(key)
                if row is None:
                    exemplar = ItemUtil.cleanItem(item)
                    exemplar.pop("count", None)
                    row = {"item": exemplar, "count": 0, "sources": []}
                    index[key] = row
                row["count"] += ItemUtil.countOf(item)
                row["sources"].append(("container", tuple(cpos), slot))

        for drivePos in ContainerIO.networkDrives(net):
            cells = ContainerIO.readDriveCells(drivePos, dim)
            for cellIndex, cell in enumerate(cells):
                if not cell_util.isCell(cell):
                    continue
                data = cell_util.load(cell)
                for entry in data.get("items", []):
                    count = int(entry.get("count") or 0)
                    if count <= 0:
                        continue
                    key = ItemUtil.keyOf(entry)
                    row = index.get(key)
                    if row is None:
                        exemplar = ItemUtil.cleanItem(entry)
                        exemplar.pop("count", None)
                        row = {"item": exemplar, "count": 0, "sources": []}
                        index[key] = row
                    row["count"] += count
                    row["sources"].append(("cell", drivePos, cellIndex))
        return index

    @staticmethod
    def indexToList(index):
        rows = []
        for key, row in index.items():
            rows.append([row["item"], row["count"]])
        rows.sort(key=lambda x: (ItemUtil.nameOf(x[0]), ItemUtil.auxOf(x[0])))
        return rows

    # ==================== 取物 ====================

    @staticmethod
    def takeFromNetwork(net, itemKey, want, excludeKeys=None):
        """从网络源格实时扣除，返回 (itemDict, 实际取到数量)。"""
        index = ContainerIO.buildIndex(net)
        row = index.get(itemKey)
        if not row or want <= 0:
            return None, 0
        excludeKeys = excludeKeys or set()
        dim = net["dim"]
        item = ItemUtil.cleanItem(row["item"])
        item["count"] = 0
        taken = 0
        for source in row["sources"]:
            if taken >= want:
                break
            kind = source[0]
            if kind == "container":
                cpos, slot = source[1], source[2]
                key = ContainerIO.containerKey(cpos, dim)
                if key in excludeKeys:
                    continue
                live = ContainerIO.readSlot(cpos, slot, dim)
                if not live or ItemUtil.keyOf(live) != itemKey:
                    continue
                liveCount = ItemUtil.countOf(live)
                move = min(want - taken, liveCount)
                if move <= 0:
                    continue
                expect = liveCount - move
                writeItem = ItemUtil.cleanItem(live)
                writeItem["count"] = expect
                if not ContainerIO.writeSlot(cpos, slot, dim, writeItem if expect > 0 else None):
                    continue
                after = ContainerIO.readSlot(cpos, slot, dim)
                if ItemUtil.countOf(after) != expect:
                    continue
                taken += move
                item["count"] = taken
            elif kind == "cell":
                drivePos, cellIndex = source[1], source[2]
                cells = ContainerIO.readDriveCells(drivePos, dim)
                if cellIndex >= len(cells) or not cell_util.isCell(cells[cellIndex]):
                    continue
                data = cell_util.load(cells[cellIndex])
                out, move = cell_util.take(data, itemKey, want - taken)
                if move <= 0:
                    continue
                cells[cellIndex] = cell_util.save(cells[cellIndex], data, ContainerIO.itemDisplayName)
                if not ContainerIO.writeDriveCells(drivePos, dim, cells):
                    continue
                if ContainerIO.driveChanged:
                    ContainerIO.driveChanged(drivePos, dim)
                taken += move
                item["count"] = taken
        if taken <= 0:
            return None, 0
        return item, taken

    @staticmethod
    def takeByKey(net, itemKey, want, playerId):
        index = ContainerIO.buildIndex(net)
        row = index.get(itemKey)
        if not row:
            return 0
        maxStack = ItemUtil.maxStack(ContainerIO.itemComp, row["item"])
        want = min(want, maxStack)
        item, taken = ContainerIO.takeFromNetwork(net, itemKey, want)
        if taken <= 0:
            return 0
        giveItem = ItemUtil.cleanItem(item)
        giveItem["count"] = taken
        try:
            ok = ContainerIO.itemComp.SpawnItemToPlayerInv(giveItem, playerId)
        except Exception:
            ok = False
        if not ok:
            ContainerIO.dropItem(giveItem, net["dim"], playerId)
        return taken

    # ==================== 放物 ====================

    @staticmethod
    def putIntoNetwork(net, item, excludeKeys=None):
        """先塞驱动器里的元件，再塞存储总线背后的容器。"""
        if not item:
            return 0
        excludeKeys = excludeKeys or set()
        dim = net["dim"]
        remain = ItemUtil.countOf(item)
        if remain <= 0:
            return 0
        movedTotal = 0

        for drivePos in ContainerIO.networkDrives(net):
            if remain <= 0:
                break
            cells = ContainerIO.readDriveCells(drivePos, dim)
            changed = False
            for index, cell in enumerate(cells):
                if remain <= 0:
                    break
                if not cell_util.isCell(cell):
                    continue
                data = cell_util.load(cell)
                moved = cell_util.add(data, item, remain)
                if moved <= 0:
                    continue
                cells[index] = cell_util.save(cell, data, ContainerIO.itemDisplayName)
                changed = True
                remain -= moved
                movedTotal += moved
            if changed:
                ContainerIO.writeDriveCells(drivePos, dim, cells)
                if ContainerIO.driveChanged:
                    ContainerIO.driveChanged(drivePos, dim)

        for cpos in ContainerIO.networkContainers(net):
            if remain <= 0:
                break
            key = ContainerIO.containerKey(cpos, dim)
            if key in excludeKeys:
                continue
            moved = ContainerIO.insertIntoContainer(cpos, dim, item, remain)
            remain -= moved
            movedTotal += moved
        return movedTotal

    @staticmethod
    def insertIntoContainer(pos, dim, item, limit):
        """往单个容器里塞，返回塞进去的数量。"""
        if not item or limit <= 0:
            return 0
        size = ContainerIO.containerSize(pos, dim)
        if size <= 0:
            return 0
        source = ItemUtil.cleanItem(item)
        sourceKey = ItemUtil.keyOf(source)
        maxStack = ItemUtil.maxStack(ContainerIO.itemComp, source)
        remain = min(limit, ItemUtil.countOf(source))
        moved = 0

        # 先叠已有堆
        for slot in range(size):
            if remain <= 0:
                break
            live = ContainerIO.readSlot(pos, slot, dim)
            if not live or ItemUtil.keyOf(live) != sourceKey:
                continue
            liveCount = ItemUtil.countOf(live)
            room = maxStack - liveCount
            if room <= 0:
                continue
            move = min(room, remain)
            writeItem = ItemUtil.cleanItem(live)
            writeItem["count"] = liveCount + move
            if not ContainerIO.writeSlot(pos, slot, dim, writeItem):
                continue
            after = ContainerIO.readSlot(pos, slot, dim)
            if ItemUtil.countOf(after) != liveCount + move:
                continue
            remain -= move
            moved += move

        # 再占空槽
        for slot in range(size):
            if remain <= 0:
                break
            if ContainerIO.readSlot(pos, slot, dim):
                continue
            move = min(maxStack, remain)
            writeItem = ItemUtil.cleanItem(source)
            writeItem["count"] = move
            if not ContainerIO.writeSlot(pos, slot, dim, writeItem):
                continue
            after = ContainerIO.readSlot(pos, slot, dim)
            if ItemUtil.countOf(after) != move:
                continue
            remain -= move
            moved += move
        return moved

    # ==================== 掉落 ====================

    @staticmethod
    def dropItem(item, dim, playerId):
        try:
            comp = ContainerIO.blockComp
            if comp is None:
                return
            posComp = ContainerIO.itemComp
            # SpawnItemToLevel 用玩家当前位置；失败也不抛
            playerPos = (0, 0, 0)
            try:
                playerPos = ContainerIO.playerPos(playerId)
            except Exception:
                pass
            ContainerIO.itemComp.SpawnItemToLevel(item, dim, playerPos)
        except Exception:
            pass

    playerPosFunc = None
    driveChanged = None

    @staticmethod
    def playerPos(playerId):
        if ContainerIO.playerPosFunc is None:
            return (0, 0, 0)
        return ContainerIO.playerPosFunc(playerId)
