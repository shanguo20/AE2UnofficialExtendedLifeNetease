# -*- coding: utf-8 -*-
"""槽位标识：跨端传 (集合名, 序号) 时用的短字符串。"""


def slotKeyOf(collectionName, collectionIndex):
    try:
        index = int(collectionIndex)
    except (TypeError, ValueError):
        return None
    if collectionName == "drive_cells":
        return "d%s" % index
    if collectionName == "inventory_items":
        return "i%s" % (index + 9)
    if collectionName == "hotbar_items":
        return "h%s" % index
    return None


def parseSlotKey(slotKey):
    if not slotKey or len(slotKey) < 2:
        return None
    try:
        number = int(slotKey[1:])
    except ValueError:
        return None
    if slotKey[0] == "d":
        return ("drive", number)
    if slotKey[0] == "i":
        return ("bag", number)
    if slotKey[0] == "h":
        return ("bag", number)
    return None


class DragAllocation(object):
    slotKeyOf = staticmethod(slotKeyOf)
    parseSlotKey = staticmethod(parseSlotKey)
