"""
Default presets, real Elegoo PLA swatches, tabletop palettes, rim/inner-ring styles,
size presets, and chip-set definitions for Chip Studio.
Compliance note: uses tabletop/board-game/commemorative language ("分值", "桌游计分", "纪念币").
"""
from __future__ import annotations
from typing import Dict, Any, List


# Real-world Elegoo PLA / common tabletop filament swatches (name + practical sRGB hex)
ELEGOO_PLA_SWATCHES: List[Dict[str, str]] = [
    {"id": "ivory_white", "name": "象牙白", "hex": "#F4F2EC", "finish": "matte"},
    {"id": "obsidian_black", "name": "曜石黑", "hex": "#1F2227", "finish": "matte"},
    {"id": "brass_gold", "name": "黄铜金", "hex": "#C99B3B", "finish": "silk"},
    {"id": "china_red", "name": "中国红", "hex": "#B83333", "finish": "matte"},
    {"id": "felt_green", "name": "复古绿", "hex": "#1A5A49", "finish": "matte"},
    {"id": "royal_blue", "name": "藏蓝", "hex": "#224B8A", "finish": "matte"},
    {"id": "maker_orange", "name": "活力橙", "hex": "#E06A26", "finish": "matte"},
    {"id": "violet", "name": "星云紫", "hex": "#6F58B8", "finish": "matte"},
    {"id": "sky_cyan", "name": "湖水青", "hex": "#2D8FA0", "finish": "matte"},
    {"id": "lemon_yellow", "name": "明黄", "hex": "#E5BE3A", "finish": "matte"},
    {"id": "sakura_pink", "name": "樱花粉", "hex": "#DE859C", "finish": "matte"},
    {"id": "silk_silver", "name": "丝绸银", "hex": "#AEB4BC", "finish": "silk"},
    {"id": "warm_brown", "name": "复古棕", "hex": "#7A5238", "finish": "matte"},
    {"id": "stone_gray", "name": "浅岩灰", "hex": "#6D737C", "finish": "matte"},
]

DEFAULT_PALETTE: List[str] = ["#1F2227", "#C99B3B"]

CLASSIC_PALETTES: List[Dict[str, Any]] = [
    {
        "id": "obsidian_gold",
        "name": "黑金纪念",
        "desc": "2 色 · 高对比",
        "colors": ["#1F2227", "#C99B3B"],
        "slots": {"base": 0, "core": 0, "rim_a": 0, "rim_b": 1, "inner_ring": 1},
    },
    {
        "id": "felt_gold",
        "name": "墨绿黄铜",
        "desc": "2 色 · 牌桌经典",
        "colors": ["#1A5A49", "#E2C174"],
        "slots": {"base": 0, "core": 0, "rim_a": 0, "rim_b": 1, "inner_ring": 1},
    },
    {
        "id": "royal_white",
        "name": "藏蓝象牙",
        "desc": "2 色 · 扫码超稳",
        "colors": ["#224B8A", "#F4F2EC"],
        "slots": {"base": 0, "core": 0, "rim_a": 0, "rim_b": 1, "inner_ring": 1},
    },
    {
        "id": "tabletop_red",
        "name": "红白黑",
        "desc": "3 色 · 桌游经典",
        "colors": ["#F4F2EC", "#B83333", "#1F2227"],
        "slots": {"base": 0, "core": 0, "rim_a": 1, "rim_b": 2, "inner_ring": 0},
    },
    {
        "id": "jupiter_white_purple",
        "name": "白蓝紫",
        "desc": "4 色 · 撞色钥匙扣",
        "colors": ["#F4F2EC", "#1F2227", "#6F58B8", "#224B8A"],
        "slots": {"base": 0, "core": 0, "rim_a": 1, "rim_b": 2, "inner_ring": 0},
    },
    {
        "id": "maker_orange",
        "name": "黑橙创客",
        "desc": "3 色 · 展会周边",
        "colors": ["#1F2227", "#E06A26", "#F4F2EC"],
        "slots": {"base": 0, "core": 0, "rim_a": 0, "rim_b": 1, "inner_ring": 2},
    },
    {
        "id": "spring_fest",
        "name": "新春红金",
        "desc": "2 色 · 节日纪念",
        "colors": ["#B83333", "#E2C174"],
        "slots": {"base": 0, "core": 0, "rim_a": 0, "rim_b": 1, "inner_ring": 1},
    },
    {
        "id": "silver_slate",
        "name": "银灰极简",
        "desc": "2 色 · 商务名片",
        "colors": ["#1F2227", "#AEB4BC"],
        "slots": {"base": 0, "core": 0, "rim_a": 0, "rim_b": 1, "inner_ring": 1},
    },
    {
        "id": "mint_cream",
        "name": "湖青奶油",
        "desc": "3 色 · 清新马卡龙",
        "colors": ["#F4F2EC", "#2D8FA0", "#1F2227"],
        "slots": {"base": 0, "core": 0, "rim_a": 1, "rim_b": 2, "inner_ring": 0},
    },
    {
        "id": "vintage_brown",
        "name": "复古咖啡",
        "desc": "3 色 · 咖啡馆风",
        "colors": ["#F4F2EC", "#7A5238", "#C99B3B"],
        "slots": {"base": 0, "core": 0, "rim_a": 1, "rim_b": 2, "inner_ring": 0},
    },
    {
        "id": "sakura_club",
        "name": "樱粉曜石",
        "desc": "3 色 · 萌系周边",
        "colors": ["#F4F2EC", "#DE859C", "#1F2227"],
        "slots": {"base": 0, "core": 0, "rim_a": 1, "rim_b": 2, "inner_ring": 0},
    },
    {
        "id": "montecarlo_blue",
        "name": "蒙特蓝金",
        "desc": "3 色 · 经典计分",
        "colors": ["#F4F2EC", "#224B8A", "#C99B3B"],
        "slots": {"base": 0, "core": 0, "rim_a": 1, "rim_b": 2, "inner_ring": 0},
    },
]

# International standard tabletop scoring chip set
CHIP_SET_PRESETS: List[Dict[str, Any]] = [
    {"value": "1", "name": "1 分白", "colors": ["#F4F2EC", "#224B8A", "#1F2227"], "slots": {"base": 0, "core": 0, "rim_a": 1, "rim_b": 2, "inner_ring": 0}},
    {"value": "5", "name": "5 分红", "colors": ["#F4F2EC", "#B83333", "#1F2227"], "slots": {"base": 0, "core": 0, "rim_a": 1, "rim_b": 2, "inner_ring": 0}},
    {"value": "25", "name": "25 分绿", "colors": ["#F4F2EC", "#1A5A49", "#1F2227"], "slots": {"base": 0, "core": 0, "rim_a": 1, "rim_b": 2, "inner_ring": 0}},
    {"value": "100", "name": "100 分黑", "colors": ["#F4F2EC", "#1F2227", "#C99B3B"], "slots": {"base": 0, "core": 0, "rim_a": 1, "rim_b": 2, "inner_ring": 0}},
    {"value": "500", "name": "500 分紫", "colors": ["#F4F2EC", "#6F58B8", "#1F2227"], "slots": {"base": 0, "core": 0, "rim_a": 1, "rim_b": 2, "inner_ring": 0}},
    {"value": "1000", "name": "1000 分黄", "colors": ["#1F2227", "#E5BE3A", "#B83333"], "slots": {"base": 0, "core": 0, "rim_a": 1, "rim_b": 2, "inner_ring": 0}},
]

SIZE_PRESETS: List[Dict[str, Any]] = [
    {"id": "std_39", "name": "标准 39mm", "desc": "39 × 3.3 mm", "diameter_mm": 39.0, "thickness_mm": 3.4},
    {"id": "common_40", "name": "常用 40mm", "desc": "40 × 3.0 mm", "diameter_mm": 40.0, "thickness_mm": 3.0},
    {"id": "large_50", "name": "大号 50mm", "desc": "50 × 3.6 mm", "diameter_mm": 50.0, "thickness_mm": 3.6},
]

RIM_STYLES: List[Dict[str, str]] = [
    {"id": "segments", "name": "经典 6 段", "desc": "交替边块"},
    {"id": "five_band", "name": "5 段宽块", "desc": "10 等分宽边"},
    {"id": "semicircle", "name": "波点", "desc": "圆润半圆"},
    {"id": "gear", "name": "细齿", "desc": "齿轮锯齿"},
    {"id": "double_ring", "name": "双条", "desc": "经典双杠"},
    {"id": "sunburst", "name": "放射", "desc": "旋转动感"},
    {"id": "card_pips", "name": "圆点", "desc": "大小节奏"},
    {"id": "diamonds", "name": "菱格", "desc": "连续菱形"},
    {"id": "capsules", "name": "圆角窗", "desc": "圆角长条"},
    {"id": "chevrons", "name": "箭羽", "desc": "环绕箭头"},
    {"id": "checker", "name": "棋盘格", "desc": "双排交错"},
    {"id": "smooth", "name": "简约", "desc": "纯色外环"},
]

INNER_RING_STYLES: List[Dict[str, str]] = [
    {"id": "dashes", "name": "短刻线", "desc": "经典短条"},
    {"id": "accent_bars", "name": "块中短条", "desc": "嵌在边块中央"},
    {"id": "dots", "name": "圆点环", "desc": "均分小点"},
    {"id": "dashed", "name": "虚线环", "desc": "均匀虚线"},
    {"id": "solid", "name": "细实线", "desc": "利落单圈"},
    {"id": "none", "name": "无", "desc": "留白最大"},
]

HOLE_STYLES: List[Dict[str, str]] = [
    {"id": "none", "name": "无孔", "desc": "标准圆筹码"},
    {"id": "inner_hole", "name": "内孔", "desc": "孔周加固"},
    {"id": "outer_lug", "name": "挂耳", "desc": "挂钥匙更牢"},
]

CRAFT_MODES: List[Dict[str, str]] = [
    {"id": "flush", "name": "平嵌", "desc": "齐平可叠放"},
    {"id": "emboss", "name": "微凸", "desc": "浮雕手感"},
    {"id": "deboss", "name": "凹刻", "desc": "下凹刻槽"},
]

PRINTER_PROFILES: List[Dict[str, Any]] = [
    {"id": "elegoo_cc", "name": "Elegoo CC2", "bed_mm": 256, "desc": "256×256mm"},
]


def default_chip_spec() -> Dict[str, Any]:
    return {
        "schema_version": "2.0",
        "accessory_family": "chip",
        "diameter_mm": 40.0,
        "thickness_mm": 3.0,
        "inlay_depth_mm": 0.8,
        "rim_width_mm": 4.2,
        "rim_style": "segments",
        "rim_mode": "eco",  # "eco" (整圈实心芯 Ø40mm 防碎不断裂，默认) | "full" (燕尾贯穿芯，侧面双色贯穿+梯形燕尾锁死)
        "rim_count": 6,
        "inner_ring_style": "dashes",
        "inner_ring_width_mm": 1.35,
        "hole_style": "none",
        "hole_diameter_mm": 3.6,
        "craft_mode": "flush",
        "relief_height_mm": 0.2,
        "cavity_mode": "none",  # "none" | "nfc" | "magnet" | "coin" | "washer" | "custom"
        "nfc_slot": False,
        "nfc_diameter_mm": 25.4,
        "nfc_height_mm": 0.8,
        "magnet_diameter_mm": 10.3,
        "magnet_height_mm": 1.2,
        "coin_diameter_mm": 25.4,
        "coin_height_mm": 1.9,
        "washer_diameter_mm": 24.4,
        "washer_height_mm": 2.0,
        "custom_diameter_mm": 22.0,
        "custom_height_mm": 2.0,
        "chamfer_mm": 0.4,
        "edge_profile": "chamfer",  # "chamfer" (平倒角) | "round" (R0.6 真圆角边)
        "inner_groove_mm": 0.0,     # 0.0 (无槽) | 0.50 (正反面 45° 自支撑 V 型内环凹槽)
        "back_plate_type": "textured_pei",  # "textured_pei" | "smooth_plate"
        "finish_style": "matte",  # "matte" | "silk"
        "nozzle_mm": 0.4,
        "layer_height_mm": 0.2,
        "printer_profile": "elegoo_cc",
        "plate_count": 1,
        "palette": list(CLASSIC_PALETTES[0]["colors"]),
        "slot_map": {
            "base": 0,
            "core": 0,
            "rim_a": 0,
            "rim_b": 1,
            "inner_ring": 1,
        },
        "accessory_meta": {
            "fit_clearance_mm": 0.35,
            "outer_lug_extra_y_mm": 6.7,
        },
        "front_layers": [],
        "back_layers": [],
    }
