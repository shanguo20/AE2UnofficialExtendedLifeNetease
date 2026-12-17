# -*- coding: utf-8 -*-
"""存储元件的数据层。

元件内容放 item 的 extraId（JSON 字符串）。引擎会丢 userData 里的字符串，
所以不用 userData 存内容。
"""
import json

try:
    text_type = unicode
    string_types = (basestring,)
except NameError:
    text_type = str
    string_types = (str, bytes)

from SwAe2Scripts.Common import ItemUtil

CELL_1K = "sw_ae2:item_storage_cell_1k"
CELL_4K = "sw_ae2:item_storage_cell_4k"
CELL_16K = "sw_ae2:item_storage_cell_16k"
CELL_64K = "sw_ae2:item_storage_cell_64k"

CELL_INFO = {
    CELL_1K: (1024, 8, 63),
    CELL_4K: (4096, 32, 63),
    CELL_16K: (16384, 128, 63),
    CELL_64K: (65536, 512, 63),
}


def isCell(item):
    return bool(item) and ItemUtil.nameOf(item) in CELL_INFO


def infoOf(item):
    return CELL_INFO.get(ItemUtil.nameOf(item), (0, 0, 0))


def emptyData(item):
    bytesMax, bytesPerType, typesMax = infoOf(item)
    return {"bytesMax": bytesMax, "bytesPerType": bytesPerType,
            "typesMax": typesMax, "items": []}


def _decode(raw):
    if not raw:
        return None
    if isinstance(raw, dict) and "__type__" in raw and "__value__" in raw:
        raw = raw["__value__"]
    if isinstance(raw, dict):
        return raw
    if isinstance(raw, bytes) and not isinstance(raw, str):
        raw = raw.decode("utf-8")
    if not isinstance(raw, string_types):
        return None
    try:
        data = json.loads(raw)
    except Exception:
        return None
    return data if isinstance(data, dict) else None


def load(item):
    data = _decode(item.get("extraId") if item else None)
    if not data:
        return emptyData(item)
    bytesMax, bytesPerType, typesMax = infoOf(item)
    data["bytesMax"] = bytesMax
    data["bytesPerType"] = bytesPerType
    data["typesMax"] = typesMax
    if not isinstance(data.get("items"), list):
        data["items"] = []
    return data


def save(item, data, nameFunc=None):
    out = dict(item)
    text = json.dumps(data, ensure_ascii=False)
    if isinstance(text, text_type):
        text = text.encode("utf-8")
    out["extraId"] = text
    tips = buildTips(out, data, nameFunc)
    out["customTips"] = tips
    userData = out.get("userData")
    if not isinstance(userData, dict):
        userData = {}
        out["userData"] = userData
    userData["ItemCustomTips"] = {"__type__": 8, "__value__": tips}
    return out


def buildTips(item, data, nameFunc=None):
    used = usedBytes(data)
    total = int(data.get("bytesMax") or 0)
    types = typesOf(data)
    typeMax = int(data.get("typesMax") or 0)
    lines = [
        u"%name% %category% %enchanting% %attack_damage%",
        u"§6ME存储元件§r",
        u"§7已用 §e%d§7/§e%d§7 字节，§e%d§7/§e%d§7 类型" % (used, total, types, typeMax),
    ]
    entries = []
    for entry in data.get("items", []):
        count = int(entry.get("count") or 0)
        if count > 0:
            entries.append((entry, count))
    for entry, count in entries[:8]:
        name = entry.get("newItemName") or ""
        if nameFunc:
            try:
                name = nameFunc(name, entry.get("newAuxValue") or 0) or name
            except Exception:
                pass
        lines.append(u"§f%s§r §7x%d§r" % (name, count))
    if len(entries) > 8:
        lines.append(u"§7...还有 %d 种§r" % (len(entries) - 8))
    return u"\n".join(lines)


def refreshTips(item, nameFunc=None):
    if not item:
        return item
    data = load(item)
    return save(item, data, nameFunc)


def usedBytes(data):
    count = 0
    types = 0
    for entry in data.get("items", []):
        amount = int(entry.get("count") or 0)
        if amount <= 0:
            continue
        count += amount
        types += 1
    bytesPerType = int(data.get("bytesPerType") or 8)
    return types * bytesPerType + (count + 7) // 8


def countOf(data):
    total = 0
    for entry in data.get("items", []):
        total += int(entry.get("count") or 0)
    return total


def typesOf(data):
    return len([e for e in data.get("items", []) if int(e.get("count") or 0) > 0])


def findEntry(data, key):
    for entry in data.get("items", []):
        if ItemUtil.keyOf(entry) == key:
            return entry
    return None


def add(data, item, limit):
    """往元件里加，返回实际加进去的数量。"""
    if not item or limit <= 0:
        return 0
    key = ItemUtil.keyOf(item)
    entry = findEntry(data, key)
    bytesMax = int(data.get("bytesMax") or 0)
    if entry is not None:
        old = int(entry.get("count") or 0)
        extraBytes = (old + limit + 7) // 8 - (old + 7) // 8
        if usedBytes(data) + extraBytes > bytesMax:
            return 0
        entry["count"] = old + limit
        return limit

    if typesOf(data) >= int(data.get("typesMax") or 0):
        return 0
    bytesPerType = int(data.get("bytesPerType") or 8)
    if usedBytes(data) + bytesPerType + (limit + 7) // 8 > bytesMax:
        return 0
    newEntry = ItemUtil.cleanItem(item)
    newEntry["count"] = limit
    data.setdefault("items", []).append(newEntry)
    return limit


def take(data, key, want):
    """从元件里取，返回 (itemDict, 数量)。"""
    if want <= 0:
        return None, 0
    entry = findEntry(data, key)
    if entry is None:
        return None, 0
    have = int(entry.get("count") or 0)
    move = min(want, have)
    if move <= 0:
        return None, 0
    out = ItemUtil.cleanItem(entry)
    out["count"] = move
    left = have - move
    if left > 0:
        entry["count"] = left
    else:
        data["items"].remove(entry)
    return out, move


def listItems(data):
    result = []
    for entry in data.get("items", []):
        item = ItemUtil.cleanItem(entry)
        if item and ItemUtil.countOf(item) > 0:
            result.append(item)
    return result
