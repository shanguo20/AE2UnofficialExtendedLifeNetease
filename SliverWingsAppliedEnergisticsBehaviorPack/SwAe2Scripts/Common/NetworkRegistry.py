# -*- coding: utf-8 -*-
"""网络方块连接规则。

不再依赖 netease:connection 的写死方块列表：
  · 本模组方块：方块实体 type 在 ME_TYPES 里
  · 附属包方块：方块实体写同样的 type，或以后加方块标签
  · 按面：方块实体可选 network_faces（6 位掩码），缺省六面都连
"""
from SwAe2Scripts.Common import Config

FACE_DOWN = 0
FACE_UP = 1
FACE_NORTH = 2
FACE_SOUTH = 3
FACE_WEST = 4
FACE_EAST = 5

# 方向 -> (dx, dy, dz, 对面 face)
FACE_DIR = {
    FACE_DOWN: (0, -1, 0, FACE_UP),
    FACE_UP: (0, 1, 0, FACE_DOWN),
    FACE_NORTH: (0, 0, -1, FACE_SOUTH),
    FACE_SOUTH: (0, 0, 1, FACE_NORTH),
    FACE_WEST: (-1, 0, 0, FACE_EAST),
    FACE_EAST: (1, 0, 0, FACE_WEST),
}


class NetworkRegistry(object):

    blockComp = None
    blockEntityComp = None
    blockStateComp = None
    CARDINAL_FACE = {
        "north": FACE_NORTH,
        "south": FACE_SOUTH,
        "west": FACE_WEST,
        "east": FACE_EAST,
    }

    @staticmethod
    def faceOfOffset(dx, dy, dz):
        if dy == 1:
            return FACE_UP
        if dy == -1:
            return FACE_DOWN
        if dz == -1:
            return FACE_NORTH
        if dz == 1:
            return FACE_SOUTH
        if dx == -1:
            return FACE_WEST
        if dx == 1:
            return FACE_EAST
        return None

    @staticmethod
    def dataOf(dim, pos):
        if NetworkRegistry.blockEntityComp is None:
            return None
        try:
            return NetworkRegistry.blockEntityComp.GetBlockEntityData(dim, tuple(pos))
        except Exception:
            return None

    @staticmethod
    def isNetworkBlock(dim, pos):
        data = NetworkRegistry.dataOf(dim, pos)
        if data is not None:
            try:
                if data["type"] in Config.ME_TYPES:
                    return True
            except Exception:
                pass
        if NetworkRegistry.blockComp is None:
            return False
        try:
            block = NetworkRegistry.blockComp.GetBlockNew(tuple(pos), dim)
        except Exception:
            return False
        if not block:
            return False
        return block.get("name") in Config.ME_BLOCKS

    @staticmethod
    def terminalBackFace(dim, pos):
        if NetworkRegistry.blockStateComp is None:
            return None
        try:
            states = NetworkRegistry.blockStateComp.GetBlockStates(tuple(pos), dim) or {}
        except Exception:
            return None
        front = states.get("minecraft:cardinal_direction") or states.get("cardinal_direction")
        face = NetworkRegistry.CARDINAL_FACE.get(front)
        if face is None:
            return None
        # 终端模型的实际正面是 state 的反方向，state 指向背面。
        return face

    @staticmethod
    def faceMask(dim, pos):
        data = NetworkRegistry.dataOf(dim, pos)
        if data is None:
            return 0x3F
        try:
            mask = data["network_faces"]
        except Exception:
            mask = None
        try:
            blockType = data["type"]
        except Exception:
            blockType = None
        if blockType in (Config.TYPE_TERMINAL, Config.TYPE_IMPORT,
                         Config.TYPE_EXPORT, Config.TYPE_STORAGE):
            backFace = NetworkRegistry.terminalBackFace(dim, pos)
            if backFace is not None:
                return 1 << backFace
        if mask is None:
            return 0x3F
        try:
            return int(mask) & 0x3F
        except Exception:
            return 0x3F

    @staticmethod
    def canConnect(dim, pos, face):
        if face is None:
            return False
        if not NetworkRegistry.isNetworkBlock(dim, pos):
            return False
        return bool(NetworkRegistry.faceMask(dim, pos) & (1 << face))


NetworkRegistry.FACE_DIR = FACE_DIR
