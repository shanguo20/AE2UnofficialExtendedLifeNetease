# -*- coding: utf-8 -*-
"""物品字典工具：清洗、比较、序列化。

方块实体数据不支持嵌套 dict，物品字典要 json.dumps 成字符串再存；
Py2 下 json.dumps 可能返回 unicode，引擎要 str，所以统一 encode。
"""
import json
from copy import deepcopy

try:
    text_type = unicode
except NameError:
    text_type = str

# 写回容器时只保留这些键，避免把 GetContainerItem 带出来的内部字段塞回去。
KEEP_KEYS = (
    "newItemName",
    "newAuxValue",
    "count",
    "userData",
    "extraId",
    "durability",
    "enchantData",
    "modEnchantData",
    "customTips",
)

DROP_KEYS = (
    "itemId",
    "modId",
    "modItemId",
    "isDiggerItem",
    "itemName",
    "auxValue",
    "showInHand",
)


def countOf(item):
    if not item:
        return 0
    return int(item.get("count") or 0)


def nameOf(item):
    if not item:
        return ""
    return item.get("newItemName") or item.get("itemName") or ""


def auxOf(item):
    if not item:
        return 0
    value = item.get("newAuxValue")
    if value is None:
        value = item.get("auxValue")
    return int(value or 0)


def cleanItem(item):
    """只留可写回容器的字段，去掉引擎内部字段。"""
    if not item:
        return None
    out = {}
    for key in KEEP_KEYS:
        if key in item:
            out[key] = deepcopy(item[key])
    if not out.get("newItemName"):
        out["newItemName"] = item.get("itemName") or ""
    if "newAuxValue" not in out:
        out["newAuxValue"] = auxOf(item)
    if not out.get("newItemName") or out["newItemName"] == "minecraft:air":
        return None
    if "count" in out and countOf(out) <= 0:
        return None
    return out


def keyOf(item):
    """物品身份：名字 + 附加值 + 有意义的 NBT。

    不能直接 json.dumps(cleanItem)：容器读出来的物品常带 extraId=""、
    enchantData=[]、durability=0，而手里的物品可能根本没有这些键。
    空值要统一删掉，否则同一个物品会算出两个 key。
    """
    if not item:
        return ""
    data = cleanItem(item) or {}
    out = {
        "newItemName": data.get("newItemName") or nameOf(item),
        "newAuxValue": auxOf(data),
    }
    userData = data.get("userData")
    if userData:
        out["userData"] = userData
    for key in ("extraId", "enchantData", "modEnchantData"):
        value = data.get(key)
        if value:
            out[key] = value
    try:
        durability = int(data.get("durability") or 0)
    except Exception:
        durability = 0
    if durability:
        out["durability"] = durability
    try:
        return json.dumps(out, sort_keys=True, ensure_ascii=False)
    except Exception:
        return "%s|%s" % (nameOf(item), auxOf(item))


def sameItem(a, b):
    return bool(a) and bool(b) and keyOf(a) == keyOf(b)


def dumpSlot(item):
    """物品字典 -> 可写进方块实体的 str。空物品返回 None。"""
    if not item:
        return None
    text = json.dumps(item, ensure_ascii=False)
    if isinstance(text, text_type):
        text = text.encode("utf-8")
    return text


def loadSlot(raw):
    """方块实体里的槽位 -> 物品字典，兼容 JSON 字符串和类型包装。"""
    if not raw:
        return None
    guard = 0
    while isinstance(raw, dict) and "__type__" in raw and "__value__" in raw and guard < 3:
        raw = raw["__value__"]
        guard += 1
    if isinstance(raw, text_type):
        raw = raw.encode("utf-8")
    if isinstance(raw, dict):
        return cleanItem(raw)
    if not isinstance(raw, str):
        return None
    try:
        item = json.loads(raw)
    except Exception:
        return None
    if not isinstance(item, dict):
        return None
    return cleanItem(item)


def maxStack(itemComp, item):
    try:
        info = itemComp.GetItemBasicInfo(nameOf(item), auxOf(item))
        return int(info.get("maxStackSize") or 64)
    except Exception:
        return 64


def isEnchanted(item):
    if not item:
        return False
    return bool(item.get("enchantData") or item.get("modEnchantData"))


# 兼容永恒凛冬 ContainerService 的命名
getCount = countOf
getItemName = nameOf
getAuxValue = auxOf
isSameItem = sameItem
