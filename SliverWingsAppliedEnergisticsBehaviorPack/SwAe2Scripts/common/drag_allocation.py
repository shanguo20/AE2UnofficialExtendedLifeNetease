# -*- coding: utf-8 -*-
"""拖拽均分的数学（纯计算：不碰引擎、不碰 UI、不碰方块实体）。

机制照抄胸腔模组 `ChestCavity.shape_drawing`：**每划过一个新格子就按当前格子数
重新算一遍总量**，而不是"逐格放一个"。本模块只负责算，落地由两端各自做：
  · 客户端算完立刻更新本地镜像（光标与格子即时变化，不用等服务端回包）
  · 服务端收到同一份数据后**用同一个函数再算一遍**（它才是权威）

为什么单独成模块：均分规则在两端都必须一样，"算得一样"是两端不打架的前提；
放一处就永远不会分叉。另外它是纯数学，可以零桩跑测试。

槽位标识统一编成短字符串，便于跨端传递（用前缀而不是裸数字，
服务端解码时就不必回头猜来源集合）：
  · 炉内槽  槽位序号 -> "f<序号>"    例如 "f3"
  · 背包格  原版索引 -> "i<索引>"    例如 "i12"
  · 快捷栏  原版索引 -> "h<索引>"    例如 "h0"
"""

from SwAe2Scripts.common.item_util import getCount, isSameItem

# 集合名 -> 炉内槽位组的起始序号。
# ⚠️ 这几个数字必须与 Const.SMELTER 的 materialSlots / fuelSlots / moldSlots 首项一致。
# 本模块是**跨端复用的纯数学**（不 import 引擎、也不 import 配置），所以这里保留字面量，
# 改槽位分组时两处一起改。
SLOT_GROUP_BASE = {"drive_cells": 0}

# 炉内三组集合名（只有这些集合的格子能当均分的目标格）
FURNACE_COLLECTIONS = ("drive_cells",)

# 均分的两种模式（源格与余数的去处不同，见 `allocate` 的文档）
MODE_MOUSE = "mouse"  # 键鼠：源格参与均分，余数留在**光标**（手持物品）
MODE_TOUCH = "touch"  # 触屏：源格**不参与**均分，余数**放回源格**（作者要求）


def slotKeyOf(collectionName, collectionIndex):
    """把（集合名，集合内序号）编成跨端统一的槽位标识；认不出的集合返回 None。

    集合名只有 5 个（见《熔炼炉交互设计.md》），这里按集合名分发，
    炉内三组网格的序号再加上组内偏移就是真正的槽位序号。
    """
    try:
        index = int(collectionIndex)
    except (TypeError, ValueError):
        return None
    if collectionName in SLOT_GROUP_BASE:
        return "d%s" % (SLOT_GROUP_BASE[collectionName] + index)
    if collectionName == "inventory_items":
        # 原版背包主体从 9 开始（0-8 是快捷栏）
        return "i%s" % (index + 9)
    if collectionName == "hotbar_items":
        return "h%s" % index
    return None


def parseSlotKey(slotKey):
    """槽位标识 -> ("furnace", 槽位序号) / ("bag", 背包索引)；无法解析返回 None。"""
    if not slotKey or len(slotKey) < 2:
        return None
    try:
        number = int(slotKey[1:])
    except (TypeError, ValueError):
        return None
    if slotKey[0] == "d":
        return ("drive", number)
    if slotKey[0] in ("i", "h"):
        return ("bag", number)
    return None


def allocate(cursorKey, candidates, snapshotItem, snapshotCount, maxStackSize, mode=MODE_MOUSE):
    """算一轮均分；返回 `{"changes": [...], "cursor": {...}, "placed": 整数}`。

    ## 参数
    cursorKey      起始格（光标物品的来源格）的槽位标识
    candidates     本轮划过的格子，每项 `{"slotKey":..., "item":...}`，顺序 = 划过顺序。
                   **必须包含起始格**——余数留在起始格所在的光标上，它是这条链的锚点。
                   `item` 是**这一格参与本轮分配前的数量**（见下面的关键约束）。
    snapshotItem   冻结快照：本次拖的是哪个物品（只比对物品本身，不看 count）
    snapshotCount  冻结快照：起始格在本次拖拽开始时的数量（全程不变）
    maxStackSize   该物品的堆叠上限
    mode           `MODE_MOUSE`（默认）或 `MODE_TOUCH`，见下面的"两种模式"

    ## 两种模式（作者要求，触屏与键鼠语义不同）
    | | 源格 | 余数去处 |
    |---|---|---|
    | `MODE_MOUSE` | **参与**均分（占一份份额） | **光标**（手持物品） |
    | `MODE_TOUCH` | **不参与**均分 | **放回源格** |

    触屏为什么不一样：触屏没有"手持光标"那个可视位置，
    余数留在光标上玩家看不见也拿不回去；源格是玩家刚拿起来的那一格，
    把余数放回去最符合直觉。

    ⚠️ 触屏下源格**只当余数容器**：它不占份额、也不被写份额。
    所以 64 个划过 3 个新格子时是 `3 格各 21 + 源格 1`（键鼠则是 `源格 21 + 2 格各 21 + 光标 1`）。

    ## 与参考实现的对应（`ChestCavity.py`）
    这套 mode 就是它的 `sharingType`：

    | | `sharingType = 0`（键鼠） | `sharingType = 1`（触屏） |
    |---|---|---|
    | 分母 | `itemCount / len(sharingSlots)` | `itemCount / (len(sharingSlots) - 1)` |
    | 遍历 | 全部 `sharingSlots` | `sharingSlots[1:]`（**跳过源格**） |
    | 余数 | 光标 `playerTakeItem`（第 744-745 行） | **源格**（第 929-935 行 `sharingCount: remainderCount`） |
    | 每格 | `itemDict["count"] + sharingCount`（原有 + 份额） | 同 |
    | 上限 | `canSharingCount = maxStackSize - itemDict["count"]`，溢出累加进余数 | 同 |

    ⚠️ 触屏还有一个**门槛**：`ChestCavity.py:884` 是
    `if len(sharingSlots) <= 2: return` —— 即"源格 + 1 个格子"**不分**
    （那时 `itemCount / 1` 会把整堆放回唯一那个格子，等于把拿起操作取消）。
    调用方（`_touchAccumulate`）要在进这个函数**之前**做同样的判断。

    ## 边界例子（都写在 _tools/_drag_alloc_test.py 里）
    · 10 个划过 1 格（只有起始格）-> 不动，光标 10（等于没分）
    · 10 个划过 2 格（都空）    -> 每格 5、光标 0
    · 10 个划过 3 格（都空）    -> 每格 3、光标 1
    · 60 个划过 4 格（都空）    -> 每格 15、光标 0
    · 目标格已有 30、份额 15    -> 该格 45（**原有保留**）
    · 目标格已有 60 / 上限 64、份额 15 -> 该格 64，退 11 给光标

    ## ⚠️ 最关键的约束：`candidates[i]["item"]` 必须是**冻结的起点数量**
    不能是"格子里现在有多少"。因为每一轮都会把结果写进格子，
    如果下一轮再读格子里的现值当基准，就会把上一轮的结果又叠一遍 ——
    实测（作者日志）：64 划 3 格本该 21/21/21，却算出 h2=53。
    调用方（`SmelterUIScreen._makeDragSlotData` / 服务端）必须保存
    "这一格**被划过时**的数量"，之后不再更新它。

    ## 规则（照 ChestCavity.py:712-742）
    1. 份额 `perSlot = snapshotCount // 拿份额的格数`（触屏不含源格、键鼠含源格）
    2. 每一格：`目标 = min(原有 + 份额, 堆叠上限)` —— **原有物品一定要保留**
       （空格子时"原有"= 0，就退化成"= 份额"，与作者确认的空格子行为一致）
    3. 装不下整份时（`原有 + 份额 > 上限`）顶到上限，**差额退回余数格**
    4. **锚点格的"原有"由调用方给**：它若已被拿空就传 None（原有=0），
       否则传该格真实内容 —— 一律当 0 会把该格原有物品覆盖销毁（台账 S19 的 D2）

    三条不变量（`_tools/_drag_alloc_test.py` 里 112 + 128 种组合扫描）：
    **守恒**（放进去的 + 余数 == 快照）、**不超上限**、**幂等**（反复重算不漂移）。
    """
    changes = []
    if not cursorKey or snapshotCount <= 0 or not candidates:
        return {"changes": changes, "cursor": None, "placed": 0}
    # 只划过起始格自己（还没拖出去）：整批不动，物品原样留在光标上。
    # 这里必须单独挡一下——否则"只有一格"时 `perSlot == snapshotCount`，
    # 会把整堆东西写回起始格、光标清空，等于把玩家的拿起操作取消了。
    if len(candidates) == 1 and candidates[0].get("slotKey") == cursorKey:
        return {"changes": changes,
                "cursor": _makeChange(cursorKey, snapshotItem, snapshotCount, keepItem=True),
                "placed": 0}

    # ── 两种模式：源格/余数的去处不同（作者要求）──
    #   MODE_MOUSE（键鼠，默认）：源格**参与**均分，余数留在**光标**（手持物品）
    #   MODE_TOUCH（触屏）：源格**不参与**均分，余数**放回源格**
    #
    # 为什么触屏不一样：触屏没有"手持光标"那个可视位置，
    # 余数留在光标上玩家看不见也拿不回来；而源格是玩家刚拿起来的那一格，
    # 把余数放回去最符合直觉（作者明确要求）。
    isTouch = (mode == MODE_TOUCH)
    remainderKey = cursorKey  # 余数落到哪一格
    work = []  # 真正参与"分份额"的格子
    for data in candidates:
        slotKey = data.get("slotKey")
        if not slotKey:
            continue
        if isTouch and slotKey == cursorKey:
            continue  # 触屏：源格不占份额、也不被写份额（只当余数容器）
        work.append(data)
    slotCount = 0
    for data in work:
        slotKey = data.get("slotKey")
        if not slotKey:
            continue
        stored = data.get("item")
        if stored is not None and not isSameItem(stored, snapshotItem):
            continue  # 异类目标格不参与（也就不该占分母）
        slotCount += 1
    if slotCount <= 0:
        # 没有可分的地方（全异类 / 触屏下只划过源格）：整批原样留下
        return {"changes": changes,
                "cursor": _makeChange(remainderKey, snapshotItem, snapshotCount, keepItem=True),
                "placed": 0}
    perSlot = snapshotCount // slotCount

    # ── 统一规则（照 ChestCavity.py:712-742；三条不变量：幂等 / 守恒 / 不超上限）──
    #   每一格（**含起始格**）最终 = min(原有 + 份额, 堆叠上限)
    #   光标                      = 快照 - 各格"实际从快照拿走的量"之和
    #
    # **原有物品必须保留**：直接写份额会把玩家自己放在那一格的同类物品抹掉
    # （实测：格子里原有 30 个，划过去只剩份额 15）。空格子时"原有"= 0，
    # 就退化成"= 份额"，与作者确认的空格子行为完全一致。
    #
    # **上限怎么处理**（作者专门追问过）：`原有 + 份额 > 上限` 时这一格顶到上限，
    # 装不下的那部分**退光标**（ChestCavity 的 `remainderCount += ...` 就是这个）。
    #
    # **叠加问题怎么避免**：不是靠"不读格子"，而是靠 `candidates[i]["item"]`
    # 必须是**冻结的起点数量**。若它读的是"格子里现在有多少"，
    # 每轮都会把上一轮结果再叠一遍（实测 64 划 3 格算出 h2=53）。
    totalPlaced = 0
    for data in work:
        slotKey = data.get("slotKey")
        if not slotKey:
            continue
        stored = data.get("item")
        # 目标格里有别的物品：整格跳过，不参与均分（原版遇到不同类型也是直接放弃）
        if stored is not None and not isSameItem(stored, snapshotItem):
            continue
        storedCount = getCount(stored)
        # 这一格的"原有数量"**就是调用方传进来的冻结值**，不做任何特判。
        #
        # ⚠️ 这里曾经写成 `base = 0 if slotKey == cursorKey else storedCount`，
        # 理由是"起始格那堆已经被拿到光标上了、它是空的"。但那只在
        # **按下格就是物品来源格**时成立；下面两种情况它会**销毁玩家原有物品**：
        #   · 手里已拿着同类物品，又按住一个**已有同类物品**的格子再拖；
        #   · 右键取一半后按住**原格**再拖（源格还留着一半）。
        # 实测（台账 S19 的 D2）：格子里原有 30，被写成份额 5 —— 30 个物品消失。
        # 正确做法是由调用方（客户端 `_armDrag`）判断"按下格是否已被拿空"：
        # 是则传 None（原有=0），否则传该格的真实内容。
        base = storedCount

        want = perSlot  # 这一格打算从快照里拿多少
        room = maxStackSize - base  # 这一格还能再装多少
        if want > room:
            want = room  # 装不下整份：差额退光标
        if want < 0:
            want = 0
        if want > snapshotCount - totalPlaced:
            want = snapshotCount - totalPlaced  # 快照里就剩这么多了

        # **"最终数量"与"从快照拿走的量"必须分开记**：
        #   target 写进 changes（客户端/服务端都按绝对值写格子）；
        #   want   只用于算光标余量。目标格原有的物品不在快照里，不能算进去。
        target = base + want
        totalPlaced += want
        # **每一格都写进 changes，哪怕它和原来一样**：
        # 客户端镜像与服务端落库都按这份结果走，少一格两边就会出现差异。
        if target > 0 or storedCount > 0:
            changes.append(_makeChange(slotKey, snapshotItem, target, baseCount=base))

    # 余数 = 快照 - 各格相对起点实际增加的量（= 均分余数 + 各格装不下退回的）
    remainderCount = snapshotCount - totalPlaced
    if remainderCount < 0:
        remainderCount = 0
    # ⚠️ **源格（余数格）必须显式写进 changes**，不能指望上面那个循环：
    # 触屏下源格被 `work` 过滤掉了，永远不会被循环处理；
    # 若这里不写，余数（例如快照 65 划 2 格时的 1 个）会**凭空消失**。
    # 键鼠下源格本来就在循环里（它占份额），这里重复写一次也无害（同一个值）。
    #
    # `baseCount` 用 `remainderCount` 而不是 0：这一格写的**就是余数本身**，
    # 相对本次操作的增量是 0。服务端按 `count - baseCount` 累加"搬走多少"，
    # 若这里写 0 会算出"搬走了整个余数"，余数就被算两次（凭空消失）。
    if isTouch and not any(c["slotKey"] == remainderKey for c in changes):
        changes.append(_makeChange(remainderKey, snapshotItem, remainderCount,
                                   keepItem=False, baseCount=remainderCount))

    # keepItem=True：**数量为 0 也要保留物品本体**，不能变成 None。
    #   键鼠：光标是"手上拿着什么"，0 也还拿着；返回 None 光标会整个消失、
    #         后续划过格子就不再分配（作者实测的现象之一）。
    #   触屏：余数格是**源格**，0 表示源格该空着；格子的渲染器会把 {"count": 0}
    #         画成"标着 0 的物品"，所以数量为 0 时这里只用于"余数记账"，
    #         真正的落格由上面那条 changes 负责（item=None）。
    keep = not (isTouch and remainderCount <= 0)
    return {"changes": changes,
            "cursor": _makeChange(remainderKey, snapshotItem, remainderCount, keepItem=keep),
            "placed": totalPlaced,
            "remainderKey": remainderKey}


def _makeChange(slotKey, snapshotItem, count, keepItem=False, baseCount=0):
    """拼一条落地数据。

    `keepItem` 区分两种"数量为 0"，**这两种语义完全不同、不能共用一个 None**：

      · `keepItem=False`（**格子**）：0 表示"这一格该空着"，`item` 必须是 **None**。
        格子的渲染器读物品字典，给它 `{"count": 0}` 会渲染成一个数量为 0 的格子，
        而不是空格子——那会让玩家看到一排"标着 0 的物品"。
      · `keepItem=True`（**光标**）：0 要保留物品本体（`{"count": 0}`）。
        光标是"手上拿着什么"，数量为 0 仍然拿在手上；
        若这里返回 None，光标会整个消失、后续划过格子就不再分配（作者实测的现象之一）。

    `baseCount` 是这一格**被划过那一刻**的数量（冻结基准），必须一起下发：
    服务端要靠它算"这一格实际从快照里拿走了多少"来回收光标余量。
    服务端**不能**改成自己去读格子实时值——每轮结果都已写进格子，
    读实时值会把差额算错，表现为**手持数量越拖越多**（作者实测）。
    """
    item = None
    if count > 0 or keepItem:
        item = dict(snapshotItem)
        item["count"] = count
    return {"slotKey": slotKey, "item": item, "count": count, "baseCount": baseCount}
