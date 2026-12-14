# -*- coding: utf-8 -*-
"""网络存储：把存储总线背后的原版容器聚合成一张物品表。

第一版只认原版容器；所有读写都做“回读校验”，防止快照过期导致刷物品。
"""
import json

try:
    text_type = unicode
except NameError:
    text_type = str

from SwAe2Scripts.common import config, item_util as Ae2Util, cell_util

DIRECTIONS = config.DIRECTIONS


class Ae2Container(object):

    blockComp = None
    itemComp = None
    blockEntityComp = None
    chestComp = None

    # ==================== 基础读写 ====================

    @staticmethod
    def containerSize(pos, dim):
        try:
            return int(Ae2Container.itemComp.GetContainerSize(tuple(pos), dim) or 0)
        except Exception:
            return 0

    @staticmethod
    def containerKey(pos, dim):
        """大箱子两个半块归一到坐标较小的那个，避免同一份 54 格读两遍。"""
        pos = tuple(pos)
        try:
            paired = Ae2Container.chestComp.GetChestPairedPosition(pos, dim)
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
            block = Ae2Container.blockComp.GetBlockNew(tuple(pos), dim)
        except Exception:
            return False
        if not block:
            return False
        name = block.get("name")
        if name in config.CONTAINER_BLOCKS:
            return True
        return Ae2Container.containerSize(pos, dim) > 0

    @staticmethod
    def adjacentContainers(pos, dim):
        """返回 [(containerPos, containerKey)]，同一容器只出现一次。"""
        result = []
        seen = set()
        for dx, dy, dz in DIRECTIONS:
            npos = (pos[0] + dx, pos[1] + dy, pos[2] + dz)
            if not Ae2Container.isContainer(npos, dim):
                continue
            key = Ae2Container.containerKey(npos, dim)
            if key in seen:
                continue
            seen.add(key)
            result.append((npos, key))
        return result

    @staticmethod
    def readSlot(pos, slot, dim):
        try:
            item = Ae2Container.itemComp.GetContainerItem(tuple(pos), slot, dim, True)
        except Exception:
            return None
        return Ae2Util.cleanItem(item)

    @staticmethod
    def writeSlot(pos, slot, dim, item):
        try:
            if item:
                ok = Ae2Container.itemComp.SpawnItemToContainer(
                    Ae2Util.cleanItem(item), slot, tuple(pos), dim)
            else:
                ok = Ae2Container.itemComp.SpawnItemToContainer({}, slot, tuple(pos), dim)
            return bool(ok)
        except Exception:
            return False

    @staticmethod
    def readAll(pos, dim):
        size = Ae2Container.containerSize(pos, dim)
        items = []
        for slot in range(size):
            items.append(Ae2Container.readSlot(pos, slot, dim))
        return items

    # ==================== 网络索引 ====================

    @staticmethod
    def networkContainers(net):
        """网络里所有存储总线背后的容器，去重。"""
        containers = []
        seen = set()
        for storagePos in net.get("storages", ()):
            for cpos, key in Ae2Container.adjacentContainers(storagePos, net["dim"]):
                if key in seen:
                    continue
                seen.add(key)
                containers.append(cpos)
        return containers

    @staticmethod
    def itemDisplayName(name, aux):
        try:
            info = Ae2Container.itemComp.GetItemBasicInfo(name, aux, False)
            return info.get("name") or info.get("itemName") or name
        except Exception:
            return name

    @staticmethod
    def networkDrives(net):
        return [tuple(p) for p in net.get("drives", ())]

    @staticmethod
    def readDriveCells(pos, dim):
        data = Ae2Container.blockEntityComp.GetBlockEntityData(dim, tuple(pos))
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
        return [Ae2Util.cleanItem(c) for c in cells]

    @staticmethod
    def writeDriveCells(pos, dim, cells):
        data = Ae2Container.blockEntityComp.GetBlockEntityData(dim, tuple(pos))
        if data is None:
            return False
        text = json.dumps([Ae2Util.cleanItem(c) for c in cells], ensure_ascii=False)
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
        for cpos in Ae2Container.networkContainers(net):
            size = Ae2Container.containerSize(cpos, dim)
            for slot in range(size):
                item = Ae2Container.readSlot(cpos, slot, dim)
                if not item:
                    continue
                key = Ae2Util.keyOf(item)
                row = index.get(key)
                if row is None:
                    exemplar = Ae2Util.cleanItem(item)
                    exemplar.pop("count", None)
                    row = {"item": exemplar, "count": 0, "sources": []}
                    index[key] = row
                row["count"] += Ae2Util.countOf(item)
                row["sources"].append(("container", tuple(cpos), slot))

        for drivePos in Ae2Container.networkDrives(net):
            cells = Ae2Container.readDriveCells(drivePos, dim)
            for cellIndex, cell in enumerate(cells):
                if not cell_util.isCell(cell):
                    continue
                data = cell_util.load(cell)
                for entry in data.get("items", []):
                    count = int(entry.get("count") or 0)
                    if count <= 0:
                        continue
                    key = Ae2Util.keyOf(entry)
                    row = index.get(key)
                    if row is None:
                        exemplar = Ae2Util.cleanItem(entry)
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
        rows.sort(key=lambda x: (Ae2Util.nameOf(x[0]), Ae2Util.auxOf(x[0])))
        return rows

    # ==================== 取物 ====================

    @staticmethod
    def takeFromNetwork(net, itemKey, want, excludeKeys=None):
        """从网络源格实时扣除，返回 (itemDict, 实际取到数量)。"""
        index = Ae2Container.buildIndex(net)
        row = index.get(itemKey)
        if not row or want <= 0:
            return None, 0
        excludeKeys = excludeKeys or set()
        dim = net["dim"]
        item = Ae2Util.cleanItem(row["item"])
        item["count"] = 0
        taken = 0
        for source in row["sources"]:
            if taken >= want:
                break
            kind = source[0]
            if kind == "container":
                cpos, slot = source[1], source[2]
                key = Ae2Container.containerKey(cpos, dim)
                if key in excludeKeys:
                    continue
                live = Ae2Container.readSlot(cpos, slot, dim)
                if not live or Ae2Util.keyOf(live) != itemKey:
                    continue
                liveCount = Ae2Util.countOf(live)
                move = min(want - taken, liveCount)
                if move <= 0:
                    continue
                expect = liveCount - move
                writeItem = Ae2Util.cleanItem(live)
                writeItem["count"] = expect
                if not Ae2Container.writeSlot(cpos, slot, dim, writeItem if expect > 0 else None):
                    continue
                after = Ae2Container.readSlot(cpos, slot, dim)
                if Ae2Util.countOf(after) != expect:
                    continue
                taken += move
                item["count"] = taken
            elif kind == "cell":
                drivePos, cellIndex = source[1], source[2]
                cells = Ae2Container.readDriveCells(drivePos, dim)
                if cellIndex >= len(cells) or not cell_util.isCell(cells[cellIndex]):
                    continue
                data = cell_util.load(cells[cellIndex])
                out, move = cell_util.take(data, itemKey, want - taken)
                if move <= 0:
                    continue
                cells[cellIndex] = cell_util.save(cells[cellIndex], data, Ae2Container.itemDisplayName)
                if not Ae2Container.writeDriveCells(drivePos, dim, cells):
                    continue
                if Ae2Container.driveChanged:
                    Ae2Container.driveChanged(drivePos, dim)
                taken += move
                item["count"] = taken
        if taken <= 0:
            return None, 0
        return item, taken

    @staticmethod
    def takeByKey(net, itemKey, want, playerId):
        index = Ae2Container.buildIndex(net)
        row = index.get(itemKey)
        if not row:
            return 0
        maxStack = Ae2Util.maxStack(Ae2Container.itemComp, row["item"])
        want = min(want, maxStack)
        item, taken = Ae2Container.takeFromNetwork(net, itemKey, want)
        if taken <= 0:
            return 0
        giveItem = Ae2Util.cleanItem(item)
        giveItem["count"] = taken
        try:
            ok = Ae2Container.itemComp.SpawnItemToPlayerInv(giveItem, playerId)
        except Exception:
            ok = False
        if not ok:
            Ae2Container.dropItem(giveItem, net["dim"], playerId)
        return taken

    # ==================== 放物 ====================

    @staticmethod
    def putIntoNetwork(net, item, excludeKeys=None):
        """先塞驱动器里的元件，再塞存储总线背后的容器。"""
        if not item:
            return 0
        excludeKeys = excludeKeys or set()
        dim = net["dim"]
        remain = Ae2Util.countOf(item)
        if remain <= 0:
            return 0
        movedTotal = 0

        for drivePos in Ae2Container.networkDrives(net):
            if remain <= 0:
                break
            cells = Ae2Container.readDriveCells(drivePos, dim)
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
                cells[index] = cell_util.save(cell, data, Ae2Container.itemDisplayName)
                changed = True
                remain -= moved
                movedTotal += moved
            if changed:
                Ae2Container.writeDriveCells(drivePos, dim, cells)
                if Ae2Container.driveChanged:
                    Ae2Container.driveChanged(drivePos, dim)

        for cpos in Ae2Container.networkContainers(net):
            if remain <= 0:
                break
            key = Ae2Container.containerKey(cpos, dim)
            if key in excludeKeys:
                continue
            moved = Ae2Container.insertIntoContainer(cpos, dim, item, remain)
            remain -= moved
            movedTotal += moved
        return movedTotal

    @staticmethod
    def insertIntoContainer(pos, dim, item, limit):
        """往单个容器里塞，返回塞进去的数量。"""
        if not item or limit <= 0:
            return 0
        size = Ae2Container.containerSize(pos, dim)
        if size <= 0:
            return 0
        source = Ae2Util.cleanItem(item)
        sourceKey = Ae2Util.keyOf(source)
        maxStack = Ae2Util.maxStack(Ae2Container.itemComp, source)
        remain = min(limit, Ae2Util.countOf(source))
        moved = 0

        # 先叠已有堆
        for slot in range(size):
            if remain <= 0:
                break
            live = Ae2Container.readSlot(pos, slot, dim)
            if not live or Ae2Util.keyOf(live) != sourceKey:
                continue
            liveCount = Ae2Util.countOf(live)
            room = maxStack - liveCount
            if room <= 0:
                continue
            move = min(room, remain)
            writeItem = Ae2Util.cleanItem(live)
            writeItem["count"] = liveCount + move
            if not Ae2Container.writeSlot(pos, slot, dim, writeItem):
                continue
            after = Ae2Container.readSlot(pos, slot, dim)
            if Ae2Util.countOf(after) != liveCount + move:
                continue
            remain -= move
            moved += move

        # 再占空槽
        for slot in range(size):
            if remain <= 0:
                break
            if Ae2Container.readSlot(pos, slot, dim):
                continue
            move = min(maxStack, remain)
            writeItem = Ae2Util.cleanItem(source)
            writeItem["count"] = move
            if not Ae2Container.writeSlot(pos, slot, dim, writeItem):
                continue
            after = Ae2Container.readSlot(pos, slot, dim)
            if Ae2Util.countOf(after) != move:
                continue
            remain -= move
            moved += move
        return moved

    # ==================== 掉落 ====================

    @staticmethod
    def dropItem(item, dim, playerId):
        try:
            comp = Ae2Container.blockComp
            if comp is None:
                return
            posComp = Ae2Container.itemComp
            # SpawnItemToLevel 用玩家当前位置；失败也不抛
            playerPos = (0, 0, 0)
            try:
                playerPos = Ae2Container.playerPos(playerId)
            except Exception:
                pass
            Ae2Container.itemComp.SpawnItemToLevel(item, dim, playerPos)
        except Exception:
            pass

    playerPosFunc = None
    driveChanged = None

    @staticmethod
    def playerPos(playerId):
        if Ae2Container.playerPosFunc is None:
            return (0, 0, 0)
        return Ae2Container.playerPosFunc(playerId)
