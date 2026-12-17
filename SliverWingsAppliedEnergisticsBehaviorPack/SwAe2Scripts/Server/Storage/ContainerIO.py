# -*- coding: utf-8 -*-
"""网络存储：把存储总线背后的原版容器聚合成一张物品表。

第一版只认原版容器；所有读写都做“回读校验”，防止快照过期导致刷物品。
"""
import json

try:
    text_type = unicode
except NameError:
    text_type = str

from SwAe2Scripts.Common import Config, ItemUtil, CellUtil

DIRECTIONS = Config.DIRECTIONS


class ContainerIO(object):

    blockComponent = None
    itemComponent = None
    blockEntityComponent = None
    chestComponent = None

    # ==================== 基础读写 ====================

    @staticmethod
    def containerSize(position, dimension):
        try:
            return int(ContainerIO.itemComponent.GetContainerSize(tuple(position), dimension) or 0)
        except Exception:
            return 0

    @staticmethod
    def containerKey(position, dimension):
        """大箱子两个半块归一到坐标较小的那个，避免同一份 54 格读两遍。"""
        position = tuple(position)
        try:
            paired = ContainerIO.chestComponent.GetChestPairedPosition(position, dimension)
            if paired is not None:
                paired = tuple(paired)
                if len(paired) == 3 and paired < position:
                    return paired
        except Exception:
            pass
        return position

    @staticmethod
    def isContainer(position, dimension):
        try:
            block = ContainerIO.blockComponent.GetBlockNew(tuple(position), dimension)
        except Exception:
            return False
        if not block:
            return False
        name = block.get("name")
        if name in Config.CONTAINER_BLOCKS:
            return True
        return ContainerIO.containerSize(position, dimension) > 0

    @staticmethod
    def adjacentContainers(position, dimension):
        """返回 [(containerPos, containerKey)]，同一容器只出现一次。"""
        result = []
        seen = set()
        for offsetX, offsetY, offsetZ in DIRECTIONS:
            neighborPosition = (position[0] + offsetX, position[1] + offsetY, position[2] + offsetZ)
            if not ContainerIO.isContainer(neighborPosition, dimension):
                continue
            key = ContainerIO.containerKey(neighborPosition, dimension)
            if key in seen:
                continue
            seen.add(key)
            result.append((neighborPosition, key))
        return result

    @staticmethod
    def readSlot(position, slot, dimension):
        try:
            item = ContainerIO.itemComponent.GetContainerItem(tuple(position), slot, dimension, True)
        except Exception:
            return None
        return ItemUtil.cleanItem(item)

    @staticmethod
    def writeSlot(position, slot, dimension, item):
        try:
            if item:
                ok = ContainerIO.itemComponent.SpawnItemToContainer(
                    ItemUtil.cleanItem(item), slot, tuple(position), dimension)
            else:
                ok = ContainerIO.itemComponent.SpawnItemToContainer({}, slot, tuple(position), dimension)
            return bool(ok)
        except Exception:
            return False

    @staticmethod
    def readAll(position, dimension):
        size = ContainerIO.containerSize(position, dimension)
        items = []
        for slot in range(size):
            items.append(ContainerIO.readSlot(position, slot, dimension))
        return items

    # ==================== 网络索引 ====================

    @staticmethod
    def networkContainers(network):
        """网络里所有存储总线背后的容器，去重。"""
        containers = []
        seen = set()
        enabled = network.get("channelEnabled")
        for storagePos in network.get("storages", ()):
            if enabled is not None and tuple(storagePos) not in enabled:
                continue
            for containerPosition, key in ContainerIO.adjacentContainers(storagePos, network["dim"]):
                if key in seen:
                    continue
                seen.add(key)
                containers.append(containerPosition)
        return containers

    @staticmethod
    def itemDisplayName(name, aux):
        try:
            info = ContainerIO.itemComponent.GetItemBasicInfo(name, aux, False)
            return info.get("name") or info.get("itemName") or name
        except Exception:
            return name

    @staticmethod
    def networkDrives(network):
        dimension = network["dim"]
        enabled = network.get("channelEnabled")
        positions = [tuple(p) for p in network.get("drives", ())]
        if enabled is not None:
            positions = [p for p in positions if p in enabled]
        positions.sort(key=lambda p: (-ContainerIO.drivePriority(p, dimension), p))
        return positions

    @staticmethod
    def drivePriority(position, dimension):
        data = ContainerIO.blockEntityComponent.GetBlockEntityData(dimension, tuple(position))
        if data is None:
            return 0
        try:
            return int(data["priority"] or 0)
        except Exception:
            return 0

    @staticmethod
    def readDriveCells(position, dimension):
        data = ContainerIO.blockEntityComponent.GetBlockEntityData(dimension, tuple(position))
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
    def writeDriveCells(position, dimension, cells):
        data = ContainerIO.blockEntityComponent.GetBlockEntityData(dimension, tuple(position))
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
    def buildIndex(network):
        """key -> {item, count, sources:[(kind, ...)]}"""
        index = {}
        dimension = network["dim"]
        for containerPosition in ContainerIO.networkContainers(network):
            size = ContainerIO.containerSize(containerPosition, dimension)
            for slot in range(size):
                item = ContainerIO.readSlot(containerPosition, slot, dimension)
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
                row["sources"].append(("container", tuple(containerPosition), slot))

        for drivePos in ContainerIO.networkDrives(network):
            cells = ContainerIO.readDriveCells(drivePos, dimension)
            for cellIndex, cell in enumerate(cells):
                if not CellUtil.isCell(cell):
                    continue
                data = CellUtil.load(cell)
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
    def takeFromNetwork(network, itemKey, want, excludeKeys=None):
        """从网络源格实时扣除，返回 (itemDict, 实际取到数量)。"""
        index = ContainerIO.buildIndex(network)
        row = index.get(itemKey)
        if not row or want <= 0:
            return None, 0
        excludeKeys = excludeKeys or set()
        dimension = network["dim"]
        item = ItemUtil.cleanItem(row["item"])
        item["count"] = 0
        taken = 0
        for source in row["sources"]:
            if taken >= want:
                break
            kind = source[0]
            if kind == "container":
                containerPosition, slot = source[1], source[2]
                key = ContainerIO.containerKey(containerPosition, dimension)
                if key in excludeKeys:
                    continue
                live = ContainerIO.readSlot(containerPosition, slot, dimension)
                if not live or ItemUtil.keyOf(live) != itemKey:
                    continue
                liveCount = ItemUtil.countOf(live)
                move = min(want - taken, liveCount)
                if move <= 0:
                    continue
                expect = liveCount - move
                writeItem = ItemUtil.cleanItem(live)
                writeItem["count"] = expect
                if not ContainerIO.writeSlot(containerPosition, slot, dimension, writeItem if expect > 0 else None):
                    continue
                after = ContainerIO.readSlot(containerPosition, slot, dimension)
                if ItemUtil.countOf(after) != expect:
                    continue
                taken += move
                item["count"] = taken
            elif kind == "cell":
                drivePos, cellIndex = source[1], source[2]
                cells = ContainerIO.readDriveCells(drivePos, dimension)
                if cellIndex >= len(cells) or not CellUtil.isCell(cells[cellIndex]):
                    continue
                data = CellUtil.load(cells[cellIndex])
                out, move = CellUtil.take(data, itemKey, want - taken)
                if move <= 0:
                    continue
                cells[cellIndex] = CellUtil.save(cells[cellIndex], data, ContainerIO.itemDisplayName)
                if not ContainerIO.writeDriveCells(drivePos, dimension, cells):
                    continue
                if ContainerIO.driveChanged:
                    ContainerIO.driveChanged(drivePos, dimension)
                taken += move
                item["count"] = taken
        if taken <= 0:
            return None, 0
        return item, taken

    @staticmethod
    def takeByKey(network, itemKey, want, playerId):
        index = ContainerIO.buildIndex(network)
        row = index.get(itemKey)
        if not row:
            return 0
        maxStack = ItemUtil.maxStack(ContainerIO.itemComponent, row["item"])
        want = min(want, maxStack)
        item, taken = ContainerIO.takeFromNetwork(network, itemKey, want)
        if taken <= 0:
            return 0
        giveItem = ItemUtil.cleanItem(item)
        giveItem["count"] = taken
        try:
            ok = ContainerIO.itemComponent.SpawnItemToPlayerInv(giveItem, playerId)
        except Exception:
            ok = False
        if not ok:
            ContainerIO.dropItem(giveItem, network["dim"], playerId)
        return taken

    # ==================== 放物 ====================

    @staticmethod
    def putIntoNetwork(network, item, excludeKeys=None):
        """先塞驱动器里的元件，再塞存储总线背后的容器。"""
        if not item:
            return 0
        excludeKeys = excludeKeys or set()
        dimension = network["dim"]
        remain = ItemUtil.countOf(item)
        if remain <= 0:
            return 0
        movedTotal = 0

        for drivePos in ContainerIO.networkDrives(network):
            if remain <= 0:
                break
            cells = ContainerIO.readDriveCells(drivePos, dimension)
            changed = False
            for index, cell in enumerate(cells):
                if remain <= 0:
                    break
                if not CellUtil.isCell(cell):
                    continue
                data = CellUtil.load(cell)
                moved = CellUtil.add(data, item, remain)
                if moved <= 0:
                    continue
                cells[index] = CellUtil.save(cell, data, ContainerIO.itemDisplayName)
                changed = True
                remain -= moved
                movedTotal += moved
            if changed:
                ContainerIO.writeDriveCells(drivePos, dimension, cells)
                if ContainerIO.driveChanged:
                    ContainerIO.driveChanged(drivePos, dimension)

        for containerPosition in ContainerIO.networkContainers(network):
            if remain <= 0:
                break
            key = ContainerIO.containerKey(containerPosition, dimension)
            if key in excludeKeys:
                continue
            moved = ContainerIO.insertIntoContainer(containerPosition, dimension, item, remain)
            remain -= moved
            movedTotal += moved
        return movedTotal

    @staticmethod
    def insertIntoContainer(position, dimension, item, limit):
        """往单个容器里塞，返回塞进去的数量。"""
        if not item or limit <= 0:
            return 0
        size = ContainerIO.containerSize(position, dimension)
        if size <= 0:
            return 0
        source = ItemUtil.cleanItem(item)
        sourceKey = ItemUtil.keyOf(source)
        maxStack = ItemUtil.maxStack(ContainerIO.itemComponent, source)
        remain = min(limit, ItemUtil.countOf(source))
        moved = 0

        # 先叠已有堆
        for slot in range(size):
            if remain <= 0:
                break
            live = ContainerIO.readSlot(position, slot, dimension)
            if not live or ItemUtil.keyOf(live) != sourceKey:
                continue
            liveCount = ItemUtil.countOf(live)
            room = maxStack - liveCount
            if room <= 0:
                continue
            move = min(room, remain)
            writeItem = ItemUtil.cleanItem(live)
            writeItem["count"] = liveCount + move
            if not ContainerIO.writeSlot(position, slot, dimension, writeItem):
                continue
            after = ContainerIO.readSlot(position, slot, dimension)
            if ItemUtil.countOf(after) != liveCount + move:
                continue
            remain -= move
            moved += move

        # 再占空槽
        for slot in range(size):
            if remain <= 0:
                break
            if ContainerIO.readSlot(position, slot, dimension):
                continue
            move = min(maxStack, remain)
            writeItem = ItemUtil.cleanItem(source)
            writeItem["count"] = move
            if not ContainerIO.writeSlot(position, slot, dimension, writeItem):
                continue
            after = ContainerIO.readSlot(position, slot, dimension)
            if ItemUtil.countOf(after) != move:
                continue
            remain -= move
            moved += move
        return moved

    # ==================== 掉落 ====================

    @staticmethod
    def dropItem(item, dimension, playerId):
        try:
            comp = ContainerIO.blockComponent
            if comp is None:
                return
            posComp = ContainerIO.itemComponent
            # SpawnItemToLevel 用玩家当前位置；失败也不抛
            playerPos = (0, 0, 0)
            try:
                playerPos = ContainerIO.playerPos(playerId)
            except Exception:
                pass
            ContainerIO.itemComponent.SpawnItemToLevel(item, dimension, playerPos)
        except Exception:
            pass

    playerPosFunc = None
    driveChanged = None

    @staticmethod
    def playerPos(playerId):
        if ContainerIO.playerPosFunc is None:
            return (0, 0, 0)
        return ContainerIO.playerPosFunc(playerId)
