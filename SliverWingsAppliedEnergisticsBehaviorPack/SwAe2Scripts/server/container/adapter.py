# -*- coding: utf-8 -*-
"""自管槽位方块的适配器基类。

「自管槽位」= 用 `netease:block_entity` + 自己往方块实体里存槽位的方块
（熔炼炉就是；陶罐/缝纫台那种 `netease:block_container` 走引擎原生容器，不用这里）。

分工：
    ContainerService  管**机制** —— 读哪格、搬几个、写回背包、光标、丢弃、合堆
    ContainerAdapter  管**策略** —— 什么能放进哪格、容量多少、改完怎么刷 UI

每次事件新建一个实例，**不持有跨事件状态**（状态在方块实体和物品 extraId 里），
所以不用担心生命周期。
"""


class ContainerAdapter(object):

    def __init__(self, serverSystem, playerId, blockPos, dimension, blockName):
        self.server = serverSystem
        self.playerId = playerId
        self.blockPos = blockPos
        self.dimension = dimension
        self.blockName = blockName

    # ---------- 6 个必须实现 ----------

    def getSlotByCollection(self, collectionName, collectionIndex):
        """集合坐标（如 fuel_items / 1）-> 槽位号；不是本容器的格子返回 None。"""
        raise NotImplementedError

    def readCell(self, slot):
        """读某槽的物品；空槽返回 None。"""
        raise NotImplementedError

    def writeCell(self, slot, item):
        """写某槽；item 为 None 表示清空。"""
        raise NotImplementedError

    def canPut(self, slot, item):
        """这个物品能不能放进这格（种类限制、是否已占用等）。只管能不能，不管数量。"""
        raise NotImplementedError

    def getSlotCapacity(self, slot):
        """这格最多放几个（还要再和物品的 maxStackSize 取小）。"""
        raise NotImplementedError

    def onChanged(self, slot):
        """某槽改完之后：刷缓存 + 推客户端。"""
        raise NotImplementedError

    # ---------- 2 个可选钩子（默认什么都不做） ----------

    def beforeTake(self, slot, item):
        """取走前的最后一次加工，返回处理后的物品字典。

        熔炼炉用它刷铸模 tips（方块里的和背包里的要同一种格式）。
        """
        return item

    def onBagChanged(self):
        """背包侧改动后刷新背包格子的显示。"""
        pass

    def getTargetSlots(self, item):
        """快速移动（shift+左键）时，这个物品该往哪些槽试。返回槽位列表或 None。

        基类返回 None = "本方块不支持快速移入"。
        """
        return None

    def onCustomAction(self, action, args, slot):
        """方块自己的特殊操作（比如熔炼炉的"取出成品"）。返回 True 表示已处理。

        通用分派表认不出的 action 会走到这里，这样通用层不用认识任何方块的名字。
        """
        return False
