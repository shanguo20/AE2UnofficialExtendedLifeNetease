# -*- coding: utf-8 -*-
"""SwAe2 全局常量。

命名空间统一用 sw_ae2，避免和别的模组撞 id。
"""

mod_name = "SwAe2Mod"
mod_version = "0.1.0"

server_system_name = "Ae2ServerSystem"
server_class_path = "SwAe2Scripts.server.system.Ae2ServerSystem"

client_system_name = "Ae2ClientSystem"
client_class_path = "SwAe2Scripts.client.system.Ae2ClientSystem"

# ---------------- 方块 ----------------
BLOCK_CABLE = "sw_ae2:me_cable"
BLOCK_TERMINAL = "sw_ae2:item_terminal"
BLOCK_IMPORT = "sw_ae2:import_bus"
BLOCK_EXPORT = "sw_ae2:export_bus"
BLOCK_STORAGE = "sw_ae2:storage_bus"
BLOCK_CONTROLLER = "sw_ae2:controller"
BLOCK_DRIVE = "sw_ae2:drive"

ME_BLOCKS = (BLOCK_CABLE, BLOCK_CONTROLLER, BLOCK_DRIVE, BLOCK_TERMINAL, BLOCK_IMPORT, BLOCK_EXPORT, BLOCK_STORAGE)

TYPE_CABLE = "cable"
TYPE_TERMINAL = "terminal"
TYPE_IMPORT = "import"
TYPE_EXPORT = "export"
TYPE_STORAGE = "storage"
TYPE_CONTROLLER = "controller"
TYPE_DRIVE = "drive"

ME_TYPES = (TYPE_CABLE, TYPE_CONTROLLER, TYPE_DRIVE, TYPE_TERMINAL, TYPE_IMPORT, TYPE_EXPORT, TYPE_STORAGE)

BLOCK_TYPE = {
    BLOCK_CABLE: TYPE_CABLE,
    BLOCK_TERMINAL: TYPE_TERMINAL,
    BLOCK_IMPORT: TYPE_IMPORT,
    BLOCK_EXPORT: TYPE_EXPORT,
    BLOCK_STORAGE: TYPE_STORAGE,
    BLOCK_CONTROLLER: TYPE_CONTROLLER,
    BLOCK_DRIVE: TYPE_DRIVE,
}

# ---------------- UI ----------------
terminal_ui_name = "Ae2TerminalUI"
terminal_ui_path = "SwAe2Scripts.client.terminal.terminal_screen.Ae2TerminalUI"
terminal_ui_def = "sw_ae2_terminal.main"

drive_ui_name = "Ae2DriveUI"
drive_ui_path = "SwAe2Scripts.client.terminal.drive_screen.Ae2DriveUI"
drive_ui_def = "sw_ae2_drive.main"

# ---------------- 总线 ----------------
BUS_INTERVAL_TICKS = 20       # 1 秒一次
IMPORT_STACK_LIMIT = 64       # 一次最多搬一组
EXPORT_STACK_LIMIT = 64

# ---------------- 容器 ----------------
# 第一版只认原版容器；自定义容器以后再加。
CONTAINER_BLOCKS = (
    "minecraft:chest",
    "minecraft:trapped_chest",
    "minecraft:barrel",
    "minecraft:hopper",
    "minecraft:dispenser",
    "minecraft:dropper",
    "minecraft:undyed_shulker_box",
    "minecraft:shulker_box",
)

MAX_STACK_SIZE = 64

DIRECTIONS = ((0, 1, 0), (0, -1, 0), (1, 0, 0), (-1, 0, 0), (0, 0, 1), (0, 0, -1))
