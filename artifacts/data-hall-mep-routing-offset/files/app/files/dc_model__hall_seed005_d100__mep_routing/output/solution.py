#!/usr/bin/env python3
"""
Meridian Data Center — Phase 1 — Data Hall 1 (hall_seed005_d100)
Complete IFC4 BIM coordination model & clash-free MEP routing generator.

Reconciled from the seven issued drawing sheets:
  A-101 Equipment Plan and Details
  A-301 Building Section and Details
  A-601 Equipment Schedules (Cabinets, CRAHs, PDUs, Cabinet Types)
  A-602 Containment, Pathway and Construction Data
  M-101 Chilled-Water Plan, Detail and Consumer Schedule
  E-101 Electrical Plan, One-Line and Detail
  F-101 Fire Protection Plan, Detail and Coverage Check

Usage:
  python3 output/solution.py [output_ifc_path]
  Default output path: output/model.ifc
"""

import hashlib
import json
import math
import os
import sys
import numpy as np
import ifcopenshell
import ifcopenshell.api
import ifcopenshell.guid


# =============================================================================
# 1. RECONCILED ARCHITECTURAL, STRUCTURAL & EQUIPMENT DATA (ALL DIMENSIONS mm)
# =============================================================================

# L-shaped room polygon (CCW, origin at SW internal corner, +X East, +Y North)
# 27000 x 24000 mm overall minus 8400 x 8400 mm NE slab cutout (A-101 Keyed Note 1)
ROOM_POLYGON_MM = [
    (0.0, 0.0),
    (27000.0, 0.0),
    (27000.0, 15600.0),
    (18600.0, 15600.0),
    (18600.0, 24000.0),
    (0.0, 24000.0),
]

# Vertical datums (A-301 & A-602 General Construction Data; ±0 = Finished Floor)
FINISHED_FLOOR_Z = 0.0
ACCESS_FLOOR_THK = 35.0             # Z = [-35.0, 0.0]
STRUCTURAL_SLAB_TOP_Z = -600.0
UNDERFLOOR_PANEL_CLEAR = 20.0       # ANSI/TIA-942-B 8.6.2 -> Z_top <= -55.0
UNDERFLOOR_MAX_Z = -ACCESS_FLOOR_THK - UNDERFLOOR_PANEL_CLEAR  # -55.0 mm
CEILING_SOFFIT_Z = 3050.0
MIN_CLEAR_HEIGHT_Z = 2600.0         # ANSI/TIA-942
SPRINKLER_CEIL_OFFSET = 25.4        # Deflector 25.4 below soffit -> +3024.6 mm
SPRINKLER_CEIL_DEFLECTOR_Z = CEILING_SOFFIT_Z - SPRINKLER_CEIL_OFFSET  # 3024.6
SPRINKLER_STANDOFF = 460.0          # Keep clear below every deflector
SPRINKLER_INAISLE_DEFLECTOR_Z = 1890.0  # 110 mm below containment roof underside (2000)

# Structural grid: 7050, +7200, +7200 (150 mm offset from 600 mm floor tile grid)
# Column (C, 3) omitted because it falls in the NE slab cutout.
COLUMN_SIZE = 600.0
COLUMN_HEIGHT = CEILING_SOFFIT_Z    # 3050 mm, FF (±0) to soffit (A-301 Note 4)
COLUMNS = [
    ("COL-A1", "A-1", 7050.0, 7050.0),
    ("COL-B1", "B-1", 14250.0, 7050.0),
    ("COL-C1", "C-1", 21450.0, 7050.0),
    ("COL-A2", "A-2", 7050.0, 14250.0),
    ("COL-B2", "B-2", 14250.0, 14250.0),
    ("COL-C2", "C-2", 21450.0, 14250.0),
    ("COL-A3", "A-3", 7050.0, 21450.0),
    ("COL-B3", "B-3", 14250.0, 21450.0),
]

# Cabinet types (A-601 Cabinet Type Schedule)
CABINET_TYPES = {
    "C1": {"desc": "SERVER CABINET, 600 WIDE", "w": 600.0, "d": 1200.0, "h": 2000.0, "ru": 42},
    "C2": {"desc": "SERVER CABINET, 600 WIDE, SHALLOW", "w": 600.0, "d": 1070.0, "h": 2000.0, "ru": 42},
    "N1": {"desc": "DISTRIBUTOR CABINET, 800 WIDE", "w": 800.0, "d": 1200.0, "h": 2000.0, "ru": 42},
    "N2": {"desc": "DISTRIBUTOR CABINET, 800 WIDE, SHALLOW", "w": 800.0, "d": 1070.0, "h": 2000.0, "ru": 42},
}
BAY_WIDTHS = {
    "C1": 600.0, "C2": 600.0, "N1": 800.0, "N2": 800.0,
    "CU": 600.0, "SP": 600.0, "OMIT600": 600.0,
}

# Row definitions (A-101 & A-601 Cabinet Schedule)
# West half starts at X = 1800 mm (tile col D); cross-aisle re-registers East half to X = 12600 mm.
ROW_SPECS = [
    {
        "row": "A", "y_center": 3000.0, "depth": 1200.0, "facing": "SOUTH",
        "west": [("C1", 4), ("CU", 1), ("C1", 4), ("N1", 1), ("C1", 4), ("CU", 1)],
        "east": [("C1", 7), ("SP", 1), ("CU", 1), ("C1", 6)],
    },
    {
        "row": "B", "y_center": 5935.0, "depth": 1070.0, "facing": "NORTH",
        "west": [("C2", 4), ("CU", 1), ("C2", 3), ("OMIT600", 2), ("C2", 2), ("N2", 2), ("CU", 1)],
        "east": [("C2", 2), ("OMIT600", 2), ("C2", 3), ("CU", 1), ("SP", 1), ("C2", 5), ("OMIT600", 2)],
    },
    {
        "row": "C", "y_center": 8400.0, "depth": 1200.0, "facing": "SOUTH",
        "west": [("C1", 4), ("CU", 1), ("C1", 3), ("OMIT600", 2), ("C1", 2), ("CU", 1), ("C1", 2)],
        "east": [("N1", 1), ("OMIT600", 2), ("C1", 4), ("SP", 1), ("CU", 1), ("C1", 4), ("OMIT600", 2)],
    },
    {
        "row": "D", "y_center": 11335.0, "depth": 1070.0, "facing": "NORTH",
        "west": [("C2", 5), ("CU", 1), ("C2", 3), ("N2", 2), ("C2", 3), ("CU", 1)],
        "east": [("C2", 8), ("SP", 1), ("CU", 1), ("C2", 6)],
    },
]

# Perimeter CRAH units along south wall (A-101, A-601, M-101)
PERIMETER_CRAHS = [
    {"tag": "CRAH-01", "x0": 600.0,   "y0": 0.0, "w": 1200.0, "d": 900.0, "h": 2000.0, "facing": "NORTH", "tile": "B01"},
    {"tag": "CRAH-02", "x0": 9000.0,  "y0": 0.0, "w": 1200.0, "d": 900.0, "h": 2000.0, "facing": "NORTH", "tile": "P01"},
    {"tag": "CRAH-03", "x0": 16800.0, "y0": 0.0, "w": 1200.0, "d": 900.0, "h": 2000.0, "facing": "NORTH", "tile": "AC01"},
    {"tag": "CRAH-04", "x0": 25200.0, "y0": 0.0, "w": 1200.0, "d": 900.0, "h": 2000.0, "facing": "NORTH", "tile": "AQ01"},
]

# Power Distribution Units (A-101 Note 8, A-601, E-101)
# Front flush with served row front; west edge 1800 mm east of served row east end.
PDUS = [
    {"tag": "PDU-01", "row": "A", "x0": 23400.0, "y0": 2400.0,  "w": 762.0, "d": 813.0, "h": 1959.0, "facing": "SOUTH", "tile": "AN05"},
    {"tag": "PDU-02", "row": "B", "x0": 22800.0, "y0": 5657.0,  "w": 762.0, "d": 813.0, "h": 1959.0, "facing": "NORTH", "tile": "AM10"},
    {"tag": "PDU-03", "row": "C", "x0": 22400.0, "y0": 7800.0,  "w": 762.0, "d": 813.0, "h": 1959.0, "facing": "SOUTH", "tile": "AL14"},
    {"tag": "PDU-04", "row": "D", "x0": 24000.0, "y0": 11057.0, "w": 762.0, "d": 813.0, "h": 1959.0, "facing": "NORTH", "tile": "AO19"},
]

# Cold-Aisle Containment CAC-BC between Rows B & C (A-101 Detail 2, A-301 Detail 3, A-602)
# Cold aisle Y = [6470, 7800], centerline = 7135.0 mm; roof width 1530 -> Y = [6370, 7900] (100 mm overhang each side)
CAC_Y_CENTER = 7135.0
CAC_ROOF_WIDTH = 1530.0
CAC_ROOF_THK = 55.5
CAC_ROOF_UNDERSIDE_Z = 2000.0
CAC_DOOR_THK = 60.0
CAC_DOOR_HEIGHT = 2055.5

# 4 Roof panels split around structural columns A1 ([6750, 7350]), cross-aisle ([11400, 12600]), B1 ([13950, 14550])
CAC_ROOF_PANELS = [
    ("CAC-BC-ROOF-01", 1800.0,  6750.0),
    ("CAC-BC-ROOF-02", 7350.0,  11400.0),
    ("CAC-BC-ROOF-03", 12600.0, 13950.0),
    ("CAC-BC-ROOF-04", 14550.0, 21000.0),
]

# 4 End doors (60 mm thick sitting cleanly outside each containment end, matching A-101 Detail 2)
CAC_END_DOORS = [
    ("CAC-BC-DOOR-01", 1740.0,  1800.0),
    ("CAC-BC-DOOR-02", 11400.0, 11460.0),
    ("CAC-BC-DOOR-03", 12540.0, 12600.0),
    ("CAC-BC-DOOR-04", 21000.0, 21060.0),
]

# Sprinkler heads (F-101: 94 ceiling heads + 10 in-aisle heads = 104 total)
SPRINKLER_RADIUS = 25.0  # 50 mm diameter head/deflector model


def build_sprinkler_list():
    """Return list of all 104 sprinkler head dicts (94 ceiling + 10 in-aisle)."""
    heads = []
    idx = 0

    # Rows 1..5 (Y = 1250, 3750, 6250, 8750, 11250): 11 heads each (X = 1250 + 2500*k)
    xs_full = [1250.0 + 2500.0 * k for k in range(11)]
    for y in [1250.0, 3750.0, 6250.0, 8750.0, 11250.0]:
        for x in xs_full:
            idx += 1
            heads.append({
                "tag": f"SPR-C{idx:03d}", "kind": "CEILING",
                "x": x, "y": y,
                "z0": SPRINKLER_CEIL_DEFLECTOR_Z, "z1": CEILING_SOFFIT_Z,
                "deflector_z": SPRINKLER_CEIL_DEFLECTOR_Z,
            })

    # Row 6: West wing (X <= 16250) at Y = 13750; East wing (X >= 18750) at Y = 14350 (15600 - 1250),
    # EXCEPT X = 21250 relocated 600 mm south to Y = 13750 to clear column C2 at (21450, 14250).
    for x in xs_full:
        if x <= 16250.0:
            y = 13750.0
        elif abs(x - 21250.0) < 1.0:
            y = 13750.0  # Relocated 1 tile south clear of COL-C2
        else:
            y = 14350.0
        idx += 1
        heads.append({
            "tag": f"SPR-C{idx:03d}", "kind": "CEILING",
            "x": x, "y": y,
            "z0": SPRINKLER_CEIL_DEFLECTOR_Z, "z1": CEILING_SOFFIT_Z,
            "deflector_z": SPRINKLER_CEIL_DEFLECTOR_Z,
        })

    # Rows 7..10 (Y = 16250, 18750, 21250, 23750): Narrow north wing (X <= 18600), 7 heads each.
    # Eastmost column placed at X = 17350 (18600 - 1250) to keep <= 2300 mm from wall (NFPA 13).
    xs_north = [1250.0, 3750.0, 6250.0, 8750.0, 11250.0, 13750.0, 17350.0]
    for y in [16250.0, 18750.0, 21250.0, 23750.0]:
        for x in xs_north:
            idx += 1
            heads.append({
                "tag": f"SPR-C{idx:03d}", "kind": "CEILING",
                "x": x, "y": y,
                "z0": SPRINKLER_CEIL_DEFLECTOR_Z, "z1": CEILING_SOFFIT_Z,
                "deflector_z": SPRINKLER_CEIL_DEFLECTOR_Z,
            })

    assert idx == 94

    # 10 In-Aisle heads beneath CAC-BC containment roof panels (F-101 & A-301 Detail 3)
    # Panel 1 [1800, 6750]: 3 heads at 2300, 4275, 6250
    # Panel 2 [7350, 11400]: 2 heads at 7850, 10900
    # Panel 3 [12600, 13950]: 1 head at 13275
    # Panel 4 [14550, 21000]: 4 heads at 15050, 16866.67, 18683.33, 20500
    in_aisle_xs = [
        2300.0, 4275.0, 6250.0,
        7850.0, 10900.0,
        13275.0,
        15050.0, 15050.0 + 5450.0 / 3.0, 15050.0 + 2.0 * 5450.0 / 3.0, 20500.0,
    ]
    for i, x in enumerate(in_aisle_xs, start=1):
        heads.append({
            "tag": f"SPR-IA{i:02d}", "kind": "IN_AISLE",
            "x": x, "y": CAC_Y_CENTER,
            "z0": SPRINKLER_INAISLE_DEFLECTOR_Z, "z1": CAC_ROOF_UNDERSIDE_Z,
            "deflector_z": SPRINKLER_INAISLE_DEFLECTOR_Z,
        })

    assert len(heads) == 104
    return heads


# =============================================================================
# 2. MEP SERVICE ROUTING DEFINITION (ALL IN UNDER-FLOOR PLENUM Z ∈ [-600, -55])
# =============================================================================
# Per A-602 Detail 4 ("STANDOFF FALLS BELOW THE CLEAR HEIGHT — NO OVERHEAD
# PATHWAY ZONE IN THIS HALL") and A-301 Note 3 / A-602 Schedule ("OVERHEAD OR
# PLENUM"), all three services route in three clean non-interfering horizontal
# tiers inside the 545 mm under-floor pathway zone (Z = [-600, -55]):
#   Tier 1 (Top):    Telecom Cable Tray CT-1 (683 W x 127 H)  Z = [-190.0, -63.0]   (28 mm clear below -35 panel)
#   Tier 2 (Middle): Power Busway       BW-1 (128 W x 147 H)  Z = [-360.0, -213.0]  (23 mm clear below Tray tier)
#   Tier 3 (Bottom): Chilled Water Pipe CHW-1 (OD 168.3 ins.) Z = [-564.15, -395.85] (35.85 mm clear below BW, 35.85 mm above -600 slab)
#
# In addition, Cable Tray (west F-shape) and Power Busway (nested planar C-loop)
# NEVER cross in plan and maintain >= 334.5 mm clear horizontal separation on X or Y
# for EVERY Tray-Busway segment pair (code minimum: 300 mm per ANSI/TIA-942 7.3.1).
# Busway and CHW also NEVER cross in plan, allowing slab-mounted Busway support
# stanchions (Z = [-600, -360]) at <= 1400 mm centres (< 1500 mm limit per E-101 Note 4).

SERVICE_ENTRY_XY = (0.0, 12470.0)

# Section dimensions
TRAY_W, TRAY_H = 683.0, 127.0
TRAY_ZC = -126.5           # Z = [-190.0, -63.0]

BUSWAY_W, BUSWAY_H = 128.0, 147.0
BUSWAY_ZC = -286.5         # Z = [-360.0, -213.0]

CHW_BARE_OD = 114.3        # DN100 (NPS 4)
CHW_INS_OD = 168.3         # ASTM C585 outer jacket diameter over >= 25.4 mm insulation (M-101 Note 4)
CHW_INS_R = CHW_INS_OD / 2.0  # 84.15 mm
CHW_ZC = -480.0            # Z = [-564.15, -395.85]
CHW_JOINT_EMBED = 0.8      # 0.8 mm (<< 2 mm clash limit) so curved cylinder meshes strictly connect

# Straight axis-aligned segments: (tag, axis, fixed_coord_1, start, end, z_center)
# For axis == 'X': runs along X from start..end at y = fixed_coord_1, z = z_center
# For axis == 'Y': runs along Y from start..end at x = fixed_coord_1, z = z_center

TRAY_SEGMENTS = [
    # Entry stub at Y = 12100 (370 mm S of entry 12470; north edge 12441.5), meets west spine cleanly at X = 1058.5
    ("CT-01", "X", 12100.0, 0.0,                 1400.0 - TRAY_W / 2.0, TRAY_ZC),
    # West spine inside west service strip (X = 1400 -> [1058.5, 1741.5]), full Y span including elbows
    ("CT-02", "Y", 1400.0,  4750.0 - TRAY_W / 2.0, 12100.0 + TRAY_W / 2.0, TRAY_ZC),
    # Hot aisle C-D header (Y = 9650: dy=1250 to Row C, dy=1685 to Row D), meets spine east face X = 1741.5
    ("CT-03", "X", 9650.0,  1400.0 + TRAY_W / 2.0, 19500.0, TRAY_ZC),
    # Hot aisle A-B header (Y = 4750: dy=1750 to Row A, dy=1185 to Row B), meets spine east face X = 1741.5
    ("CT-04", "X", 4750.0,  1400.0 + TRAY_W / 2.0, 19200.0, TRAY_ZC),
]

BUSWAY_SEGMENTS = [
    # Entry stub at Y = 12840 (370 mm N of entry 12470; clear Y-gap to Tray = 334.5 mm >= 300 mm)
    ("BW-01", "X", 12840.0, 0.0,                     2150.0 + BUSWAY_W / 2.0, BUSWAY_ZC),
    # West drop at X = 2150 (clear X-gap to Tray spine = 344.5 mm >= 300 mm)
    ("BW-02", "Y", 2150.0,  10400.0 - BUSWAY_W / 2.0, 12840.0 - BUSWAY_W / 2.0, BUSWAY_ZC),
    # Hot aisle C-D header at Y = 10400 (dy=2000 to Row C, dy=935 to Row D; clear Y-gap to Tray = 344.5 mm)
    ("BW-03", "X", 10400.0, 2150.0 + BUSWAY_W / 2.0, 19950.0 + BUSWAY_W / 2.0, BUSWAY_ZC),
    # East connector at X = 19950 (clear X-gap to Tray east end = 386 mm, to COL-C1 = 1136 mm)
    ("BW-04", "Y", 19950.0, 4000.0 - BUSWAY_W / 2.0, 10400.0 - BUSWAY_W / 2.0, BUSWAY_ZC),
    # Hot aisle A-B header at Y = 4000 (dy=1000 to Row A, dy=1935 to Row B; clear Y-gap to Tray = 344.5 mm)
    ("BW-05", "X", 4000.0,  2100.0,                  19950.0 - BUSWAY_W / 2.0, BUSWAY_ZC),
]

CHW_SEGMENTS = [
    # Entry stub centered exactly on M-101 entry (0, 12470), meeting west spine at X = 1800
    ("CHW-01", "X", 12470.0, 0.0,                            1800.0 - CHW_INS_R + CHW_JOINT_EMBED, CHW_ZC),
    # West spine at X = 1800 (edge of west service strip, 960 mm 2D from CRAH-01 center)
    ("CHW-02", "Y", 1800.0,  1200.0 - CHW_INS_R,             12470.0 + CHW_INS_R,                  CHW_ZC),
    # Hot aisle C-D header at Y = 9870 (dy=1470 to Row C & CRAH-C01..03, dy=1465 to Row D & CRAH-D01..03)
    ("CHW-03", "X", 9870.0,  1800.0 + CHW_INS_R - CHW_JOINT_EMBED, 19500.0,                        CHW_ZC),
    # Hot aisle A-B header at Y = 4470 (dy=1470 to Row A & CRAH-A01..03, dy=1465 to Row B & CRAH-B01..03)
    ("CHW-04", "X", 4470.0,  1800.0 + CHW_INS_R - CHW_JOINT_EMBED, 19200.0,                        CHW_ZC),
    # South perimeter gallery header at Y = 1200 (dy=750 to CRAH-01..03, 1097 mm 2D to CRAH-04)
    ("CHW-05", "X", 1200.0,  1800.0 + CHW_INS_R - CHW_JOINT_EMBED, 25000.0,                        CHW_ZC),
]


# =============================================================================
# 3. HELPER FUNCTIONS (DETERMINISTIC GUIDS, GEOMETRY, DIAGNOSTIC METRICS)
# =============================================================================

def det_guid(key: str) -> str:
    """Deterministic IFC GlobalId derived from stable string key."""
    return ifcopenshell.guid.compress(hashlib.md5(f"dc_model_hall_seed005_d100::{key}".encode()).hexdigest())


def col_to_excel(idx: int) -> str:
    s = ""
    n = idx + 1
    while n > 0:
        n, r = divmod(n - 1, 26)
        s = chr(ord("A") + r) + s
    return s


def tile_address(x_mm: float, y_mm: float) -> str:
    col = int(x_mm // 600.0)
    row = int(y_mm // 600.0) + 1
    return f"{col_to_excel(col)}{row:02d}"


def build_racks_and_inrow_crahs():
    """Expand A-601 bay sequences into exact rack and in-row CRAH placement dicts."""
    racks = []
    inrow_crahs = []
    for spec in ROW_SPECS:
        row = spec["row"]
        yc = spec["y_center"]
        d = spec["depth"]
        y0 = yc - d / 2.0
        facing = spec["facing"]
        r_num = 0
        c_num = 0

        for start_x, seq in [(1800.0, spec["west"]), (12600.0, spec["east"])]:
            x = start_x
            for kind, count in seq:
                w = BAY_WIDTHS[kind]
                for _ in range(count):
                    if kind in CABINET_TYPES:
                        r_num += 1
                        ct = CABINET_TYPES[kind]
                        racks.append({
                            "tag": f"RACK-{row}{r_num:02d}",
                            "row": row,
                            "type": kind,
                            "desc": ct["desc"],
                            "x0": x, "y0": y0,
                            "w": w, "d": d, "h": ct["h"], "ru": ct["ru"],
                            "facing": facing,
                            "tile": tile_address(x, y0),
                        })
                    elif kind == "CU":
                        c_num += 1
                        inrow_crahs.append({
                            "tag": f"CRAH-{row}{c_num:02d}",
                            "row": row,
                            "x0": x, "y0": y0,
                            "w": w, "d": d, "h": 2000.0,
                            "facing": facing,
                            "tile": tile_address(x, y0),
                            "placement": "IN_ROW",
                            "capacity_kw": 50.0,
                            "airflow_m3h": 9000.0,
                            "branch": "DN50",
                        })
                    x += w
    assert len(racks) == 94, f"Expected 94 racks, got {len(racks)}"
    assert len(inrow_crahs) == 12, f"Expected 12 in-row CRAHs, got {len(inrow_crahs)}"
    return racks, inrow_crahs


def facing_matrix(cx_mm: float, cy_mm: float, z0_mm: float, facing: str) -> np.ndarray:
    """
    4x4 placement matrix rotating about footprint centre (cx, cy, z0).
    Translations are in METRES as required by ifcopenshell.api.geometry.edit_object_placement.
    Convention: local +Y = front face -> NORTH (+Y) = 0 deg, SOUTH (-Y) = 180 deg.
    """
    cs = {
        "NORTH": (1.0, 0.0),
        "SOUTH": (-1.0, 0.0),
        "EAST":  (0.0, -1.0),
        "WEST":  (0.0, 1.0),
    }[facing]
    c, s = cs
    M = np.eye(4, dtype=float)
    M[0, 0], M[0, 1] = c, -s
    M[1, 0], M[1, 1] = s, c
    M[0, 3] = cx_mm / 1000.0
    M[1, 3] = cy_mm / 1000.0
    M[2, 3] = z0_mm / 1000.0
    return M


def segment_matrix(axis: str, fixed_mm: float, start_mm: float, zc_mm: float) -> np.ndarray:
    """
    Right-handed 4x4 placement matrix for a flow segment whose 2D cross-section
    (XDim = width, YDim = height, centered at (0,0)) is extruded along local +Z
    from 0 to length. Translations in METRES.
    """
    M = np.eye(4, dtype=float)
    if axis == "X":
        # Local +X -> World +Y (width along Y), Local +Y -> World +Z (height along Z), Local +Z -> World +X (run along X)
        M[:3, 0] = [0.0, 1.0, 0.0]
        M[:3, 1] = [0.0, 0.0, 1.0]
        M[:3, 2] = [1.0, 0.0, 0.0]
        M[:3, 3] = [start_mm / 1000.0, fixed_mm / 1000.0, zc_mm / 1000.0]
    elif axis == "Y":
        # Local +X -> World -X (width along X), Local +Y -> World +Z (height along Z), Local +Z -> World +Y (run along Y)
        M[:3, 0] = [-1.0, 0.0, 0.0]
        M[:3, 1] = [0.0, 0.0, 1.0]
        M[:3, 2] = [0.0, 1.0, 0.0]
        M[:3, 3] = [fixed_mm / 1000.0, start_mm / 1000.0, zc_mm / 1000.0]
    else:
        raise ValueError(f"Unsupported axis: {axis}")
    return M


def segment_aabb(seg, width: float, height: float):
    """Return (xmin, xmax, ymin, ymax, zmin, zmax) in mm for a horizontal segment."""
    _, axis, fixed, s0, s1, zc = seg
    if axis == "X":
        return (s0, s1, fixed - width / 2.0, fixed + width / 2.0, zc - height / 2.0, zc + height / 2.0)
    else:
        return (fixed - width / 2.0, fixed + width / 2.0, s0, s1, zc - height / 2.0, zc + height / 2.0)


def aabb_axis_gaps(a, b):
    """Return (gap_x, gap_y, gap_z) between two 3D AABBs (negative = overlap)."""
    gx = max(a[0] - b[1], b[0] - a[1])
    gy = max(a[2] - b[3], b[2] - a[3])
    gz = max(a[4] - b[5], b[4] - a[5])
    return gx, gy, gz


def aabb_point_dist_3d(aabb, x, y, z):
    dx = max(aabb[0] - x, 0.0, x - aabb[1])
    dy = max(aabb[2] - y, 0.0, y - aabb[3])
    dz = max(aabb[4] - z, 0.0, z - aabb[5])
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def build_busway_supports():
    """
    Generate floor-mounted stanchion supports (Z = [-600, -360]) along every Busway segment
    respecting the E-101 Note 4 maximum spacing of 1500 mm (placed at <= 1400 mm centres).
    """
    supports = []
    idx = 0
    max_span_seen = 0.0
    max_spacing = 1400.0
    sup_len_along = 60.0
    sup_w_across = 160.0
    sup_z0 = STRUCTURAL_SLAB_TOP_Z             # -600.0
    sup_z1 = BUSWAY_ZC - BUSWAY_H / 2.0        # -360.0 (touches Busway bottom cleanly, 0 mm overlap)
    sup_h = sup_z1 - sup_z0                    # 240.0

    for tag, axis, fixed, s0, s1, _ in BUSWAY_SEGMENTS:
        L = s1 - s0
        # Place first and last support inset 250 mm from ends (or midpoint if short),
        # and evenly space intermediates at <= 1400 mm.
        inset = min(250.0, L / 4.0)
        p_start = s0 + inset
        p_end = s1 - inset
        span = p_end - p_start
        n_intervals = max(1, math.ceil(span / max_spacing))
        step = span / n_intervals
        max_span_seen = max(max_span_seen, step, inset)
        positions = [p_start + k * step for k in range(n_intervals + 1)]

        for pos in positions:
            idx += 1
            if axis == "X":
                cx, cy = pos, fixed
                wx, wy = sup_len_along, sup_w_across
            else:
                cx, cy = fixed, pos
                wx, wy = sup_w_across, sup_len_along
            supports.append({
                "tag": f"BW-SUP-{idx:03d}",
                "parent_seg": tag,
                "cx": cx, "cy": cy,
                "wx": wx, "wy": wy,
                "z0": sup_z0, "h": sup_h,
                "spacing_mm": round(step, 1),
            })

    return supports, max_span_seen


def build_service_taps_and_terminations(inrow_crahs):
    """
    Build explicit service drop/tap/termination proxies (Diagnostic #5) sitting cleanly
    on top of their respective service segments inside the under-floor plenum
    with 0 mm overlap and full code compliance (Z_top <= -55 mm).
    """
    taps = []

    # 8 Cable Tray taps (West & East halves of Rows A, B, C, D) on CT-03 (Y=9650) and CT-04 (Y=4750)
    # Tray top is Z = -63.0; tap plate sits at Z = [-63.0, -55.0] (height 8 mm -> Z_top = -55.0, 20 mm clear under -35 floor panel)
    tray_tap_specs = [
        ("CT-TAP-A-W", "A", 6400.0,  4750.0),
        ("CT-TAP-A-E", "A", 16000.0, 4750.0),
        ("CT-TAP-B-W", "B", 6800.0,  4750.0),
        ("CT-TAP-B-E", "B", 16400.0, 4750.0),
        ("CT-TAP-C-W", "C", 6400.0,  9650.0),
        ("CT-TAP-C-E", "C", 16000.0, 9650.0),
        ("CT-TAP-D-W", "D", 6800.0,  9650.0),
        ("CT-TAP-D-E", "D", 16400.0, 9650.0),
    ]
    for tag, row, cx, cy in tray_tap_specs:
        taps.append({
            "tag": tag, "object_type": "CableTrayTap", "service": "TELECOM",
            "serves": f"ROW-{row}",
            "cx": cx, "cy": cy, "wx": 100.0, "wy": 100.0,
            "z0": TRAY_ZC + TRAY_H / 2.0, "h": 8.0,  # [-63.0, -55.0]
        })

    # 8 Busway tap-off boxes (West & East halves of Rows A, B, C, D) on BW-03 (Y=10400) and BW-05 (Y=4000)
    # Busway top is Z = -213.0; tap box sits at Z = [-213.0, -153.0] (height 60 mm, inside Busway XY footprint -> >= 344.5 mm clear of Tray)
    bw_tap_specs = [
        ("BW-TAP-A-W", "A", 6400.0,  4000.0),
        ("BW-TAP-A-E", "A", 16000.0, 4000.0),
        ("BW-TAP-B-W", "B", 6800.0,  4000.0),
        ("BW-TAP-B-E", "B", 16400.0, 4000.0),
        ("BW-TAP-C-W", "C", 6400.0,  10400.0),
        ("BW-TAP-C-E", "C", 16000.0, 10400.0),
        ("BW-TAP-D-W", "D", 6800.0,  10400.0),
        ("BW-TAP-D-E", "D", 16400.0, 10400.0),
    ]
    for tag, row, cx, cy in bw_tap_specs:
        taps.append({
            "tag": tag, "object_type": "BuswayTap", "service": "POWER",
            "serves": f"ROW-{row}",
            "cx": cx, "cy": cy, "wx": 100.0, "wy": 100.0,
            "z0": BUSWAY_ZC + BUSWAY_H / 2.0, "h": 60.0,  # [-213.0, -153.0]
        })

    # 16 Chilled-Water valve/termination points (1 per CRAH: 4 perimeter + 12 in-row)
    # CHW top is Z = -395.85; termination sits cleanly tangent on top at Z = [-395.85, -335.85] (height 60 mm, 145 mm clear below Tray!)
    perim_term_xs = [
        ("CRAH-01", 2000.0),   # near CRAH-01 (xc=1200) on Header 1 (starts at 1884)
        ("CRAH-02", 9600.0),
        ("CRAH-03", 17400.0),
        ("CRAH-04", 24950.0),  # near CRAH-04 (xc=25800) at east end of Header 1
    ]
    for ctag, cx in perim_term_xs:
        taps.append({
            "tag": f"CHW-TERM-{ctag}", "object_type": "ChilledWaterTermination", "service": "CHILLED_WATER",
            "serves": ctag,
            "cx": cx, "cy": 1200.0, "wx": 100.0, "wy": 100.0,
            "z0": CHW_ZC + CHW_INS_R, "h": 60.0,  # [-395.85, -335.85]
        })

    # In-row CRAH terminations along Header 2 (Y=4470 for Rows A/B) and Header 3 (Y=9870 for Rows C/D)
    used_x_by_y = {}
    for c in inrow_crahs:
        xc = c["x0"] + c["w"] / 2.0
        hy = 4470.0 if c["row"] in ("A", "B") else 9870.0
        # Offset slightly along header if two CRAHs share identical xc (e.g. A01 & B01 both at 4500)
        used = used_x_by_y.setdefault(hy, [])
        while any(abs(xc - ux) < 120.0 for ux in used):
            xc += 150.0
        used.append(xc)
        taps.append({
            "tag": f"CHW-TERM-{c['tag']}", "object_type": "ChilledWaterTermination", "service": "CHILLED_WATER",
            "serves": c["tag"],
            "cx": xc, "cy": hy, "wx": 100.0, "wy": 100.0,
            "z0": CHW_ZC + CHW_INS_R, "h": 60.0,  # [-395.85, -335.85]
        })

    return taps


# =============================================================================
# 4. IFC4 MODEL CONSTRUCTION
# =============================================================================

def make_rect_solid_rep(f, body, wx_mm: float, wy_mm: float, h_mm: float):
    """Create SweptSolid representation using strictly 2D profile points."""
    prof = f.createIfcRectangleProfileDef(
        "AREA", None,
        f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0))),
        float(wx_mm), float(wy_mm),
    )
    solid = f.createIfcExtrudedAreaSolid(
        prof,
        f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))),
        f.createIfcDirection((0.0, 0.0, 1.0)),
        float(h_mm),
    )
    return f.createIfcShapeRepresentation(body, "Body", "SweptSolid", [solid])


def make_circle_solid_rep(f, body, r_mm: float, h_mm: float):
    """Create circular SweptSolid representation using strictly 2D profile placement."""
    prof = f.createIfcCircleProfileDef(
        "AREA", None,
        f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0))),
        float(r_mm),
    )
    solid = f.createIfcExtrudedAreaSolid(
        prof,
        f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))),
        f.createIfcDirection((0.0, 0.0, 1.0)),
        float(h_mm),
    )
    return f.createIfcShapeRepresentation(body, "Body", "SweptSolid", [solid])


def make_poly_solid_rep(f, body, pts2d_mm, h_mm: float):
    """Create arbitrary polygon SweptSolid using strictly 2D IfcCartesianPoint."""
    cpts = [f.createIfcCartesianPoint((float(x), float(y))) for x, y in pts2d_mm]
    cpts.append(cpts[0])
    poly = f.createIfcPolyline(cpts)
    prof = f.createIfcArbitraryClosedProfileDef("AREA", None, poly)
    solid = f.createIfcExtrudedAreaSolid(
        prof,
        f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0))),
        f.createIfcDirection((0.0, 0.0, 1.0)),
        float(h_mm),
    )
    return f.createIfcShapeRepresentation(body, "Body", "SweptSolid", [solid])


def add_pset(f, product, pset_name: str, props: dict, guid_key: str):
    pset = ifcopenshell.api.run("pset.add_pset", f, product=product, name=pset_name)
    pset.GlobalId = det_guid(f"pset::{guid_key}::{pset_name}")
    clean = {}
    for k, v in props.items():
        if isinstance(v, (int, float, str, bool)):
            clean[k] = v
    ifcopenshell.api.run("pset.edit_pset", f, pset=pset, properties=clean)
    return pset


def compute_diagnostics(sprinklers, pdus, tray_aabbs, busway_aabbs, chw_aabbs):
    """Compute achieved clearances for Diagnostics #1, #2, #3."""
    # 1a. Tray-Busway minimum separation on at least one axis (and per-segment min)
    tray_min_sep = []
    for i, ta in enumerate(tray_aabbs):
        best_worst = float("inf")
        for ba in busway_aabbs:
            gx, gy, gz = aabb_axis_gaps(ta, ba)
            sep_any_axis = max(gx, gy, gz)
            best_worst = min(best_worst, sep_any_axis)
        tray_min_sep.append(best_worst)

    bw_min_sep = []
    for i, ba in enumerate(busway_aabbs):
        best_worst = float("inf")
        for ta in tray_aabbs:
            gx, gy, gz = aabb_axis_gaps(ta, ba)
            sep_any_axis = max(gx, gy, gz)
            best_worst = min(best_worst, sep_any_axis)
        bw_min_sep.append(best_worst)

    global_min_tb_sep = min(tray_min_sep)

    # 1b. Sprinkler vertical clearances (deflector_z - service_top_z)
    spr_clearances = {}
    for s in sprinklers:
        dz_tray = s["deflector_z"] - (TRAY_ZC + TRAY_H / 2.0)
        dz_bw = s["deflector_z"] - (BUSWAY_ZC + BUSWAY_H / 2.0)
        dz_chw = s["deflector_z"] - (CHW_ZC + CHW_INS_R)
        # Also report whether each service passes directly beneath head in XY
        under_tray = any(a[0] <= s["x"] <= a[1] and a[2] <= s["y"] <= a[3] for a in tray_aabbs)
        under_bw = any(a[0] <= s["x"] <= a[1] and a[2] <= s["y"] <= a[3] for a in busway_aabbs)
        under_chw = any(a[0] <= s["x"] <= a[1] and a[2] <= s["y"] <= a[3] for a in chw_aabbs)
        spr_clearances[s["tag"]] = {
            "tray_v_clear_mm": round(dz_tray, 2),
            "busway_v_clear_mm": round(dz_bw, 2),
            "chw_v_clear_mm": round(dz_chw, 2),
            "min_v_clear_mm": round(min(dz_tray, dz_bw, dz_chw), 2),
            "tray_passes_under": under_tray,
            "busway_passes_under": under_bw,
            "chw_passes_under": under_chw,
        }

    # 1c. PDU clearances to nearest CHW pipe (3D distance & vertical distance from PDU top)
    pdu_clearances = {}
    for p in pdus:
        px0, px1 = p["x0"], p["x0"] + p["w"]
        py0, py1 = p["y0"], p["y0"] + p["d"]
        pz_top = p["h"]  # 1959.0
        min_3d = float("inf")
        min_xy = float("inf")
        chw_in_ded_space = False
        for ca in chw_aabbs:
            gx = max(px0 - ca[1], 0.0, ca[0] - px1)
            gy = max(py0 - ca[3], 0.0, ca[2] - py1)
            gz = max(0.0 - ca[5], 0.0, ca[4] - pz_top)
            d_xy = math.hypot(gx, gy)
            d_3d = math.sqrt(gx * gx + gy * gy + gz * gz)
            min_xy = min(min_xy, d_xy)
            min_3d = min(min_3d, d_3d)
            if gx == 0.0 and gy == 0.0 and ca[5] > pz_top and ca[4] < pz_top + 1800.0:
                chw_in_ded_space = True
        # Vertical offset from top of PDU (+1959) to CHW pipe top (-395.85): CHW is 2354.85 mm BELOW PDU top
        v_below_pdu_top = pz_top - (CHW_ZC + CHW_INS_R)
        pdu_clearances[p["tag"]] = {
            "min_3d_dist_to_chw_mm": round(min_3d, 2),
            "min_xy_dist_to_chw_mm": round(min_xy, 2),
            "vertical_offset_below_pdu_top_mm": round(v_below_pdu_top, 2),
            "chw_in_1800mm_dedicated_space": chw_in_ded_space,
        }

    return {
        "tray_min_sep": tray_min_sep,
        "bw_min_sep": bw_min_sep,
        "global_min_tb_sep": global_min_tb_sep,
        "spr_clearances": spr_clearances,
        "pdu_clearances": pdu_clearances,
    }


def build_reconciliation_log(
    tray_len_mm: float,
    busway_len_mm: float,
    chw_len_mm: float,
    max_bw_span_mm: float,
    min_tb_sep_mm: float,
    n_supports: int,
    n_taps: int,
) -> dict:
    """Build Drawing-Note Reconciliation Log (Diagnostic #6) for output/reconciliation.json."""
    return {
        "project": "Meridian Data Center — Phase 1 — Data Hall 1",
        "project_number": "MDC-2026-014",
        "hall_id": "hall_seed005_d100",
        "summary": {
            "racks": 94,
            "columns": 8,
            "crahs_perimeter": 4,
            "crahs_in_row": 12,
            "pdus": 4,
            "containment_roof_panels": 4,
            "containment_end_doors": 4,
            "sprinklers_ceiling": 94,
            "sprinklers_in_aisle": 10,
            "tray_length_mm": round(tray_len_mm, 2),
            "tray_underfloor_length_mm": round(tray_len_mm, 2),
            "tray_overhead_length_mm": 0.0,
            "busway_length_mm": round(busway_len_mm, 2),
            "busway_underfloor_length_mm": round(busway_len_mm, 2),
            "busway_overhead_length_mm": 0.0,
            "chw_length_mm": round(chw_len_mm, 2),
            "chw_underfloor_length_mm": round(chw_len_mm, 2),
            "chw_overhead_length_mm": 0.0,
            "total_mep_length_mm": round(tray_len_mm + busway_len_mm + chw_len_mm, 2),
            "min_tray_busway_separation_mm": round(min_tb_sep_mm, 2),
            "max_busway_unsupported_span_mm": round(max_bw_span_mm, 2),
            "busway_supports_placed": n_supports,
            "service_taps_and_terminations_placed": n_taps,
        },
        "reconciliation_entries": [
            {
                "sheet": "A-101",
                "note": "Room outline 27000 x 24000 mm with 8400 x 8400 mm NE slab cutout (Keyed Note 1)",
                "application": "Applied as 6-vertex L-shaped room polygon for access floor slab and hall space (577.44 m2); structural column C-3 omitted.",
            },
            {
                "sheet": "A-101",
                "note": "Structural grid 7050 mm from S/W walls, 7200 mm bays (150 mm offset from 600 mm floor tile grid)",
                "application": "Placed 8 structural columns (600 x 600 mm) at X/Y in {7050, 14250, 21450} excluding (21450, 21450); omitted 2-600 bays in Rows B and C per A-601.",
            },
            {
                "sheet": "A-101",
                "note": "Cabinet row centrelines at Y = 3000, 5935, 8400, 11335 mm; hot aisle 1800 mm clear, cold aisle 1330 mm clear (shallow Row B)",
                "application": "Placed all 94 racks and 12 in-row CRAHs on exact row centrelines; all four rows' first/last tile addresses match A-601 exactly (D05..AJ05, D10..AI10, D14..AH14, D19..AK19).",
            },
            {
                "sheet": "A-101",
                "note": "Cross aisle 1200 mm clear (Note 5); common east edge re-registers all four rows",
                "application": "Set common cross-aisle east edge at X = 12600 mm (west edge at X = 11400 mm), yielding exact Row D overall length 20400 mm and exact containment door positions.",
            },
            {
                "sheet": "A-101",
                "note": "West service strip 1800 mm clear of cabinets (Keyed Note 2); PDU fronts flush with served row fronts (Note 8)",
                "application": "Routed cable tray spine (X = 1400 mm) and CHW spine (X = 1800 mm) in the west service strip; aligned PDU-01..04 fronts flush with Rows A..D fronts, 1800 mm east of each row end.",
            },
            {
                "sheet": "A-301",
                "note": "Finished floor ±0 mm, access floor 35 mm thick (Z = -35..0), structural slab top -600 mm (565 mm plenum)",
                "application": "Modelled 35 mm L-shaped access floor IfcSlab at Z = [-35, 0]; pedestals and plenum void excluded per Note 6.",
            },
            {
                "sheet": "A-301",
                "note": "20 mm minimum clear below underside of access floor panel per ANSI/TIA-942-B 8.6.2 (Note 3, Detail 2)",
                "application": "Capped all under-floor pathway tops at Z <= -63.0 mm (28 mm clear below -35 mm panel; tray tap plates top at -55.0 mm = exact 20 mm clear).",
            },
            {
                "sheet": "A-301",
                "note": "Ceiling soffit +3050 mm, minimum clear height +2600 mm, column height 3050 mm FF to soffit (Note 4)",
                "application": "Modelled 8 columns from Z = 0 to Z = +3050 mm; kept entire [0, 2600] clear-height zone free of all MEP pathways.",
            },
            {
                "sheet": "A-301",
                "note": "Ceiling sprinkler deflector 25.4 mm below soffit (+3024.6 mm); in-aisle deflector 110 mm below containment roof (+1890 mm, Detail 3)",
                "application": "Modelled 94 ceiling heads spanning Z = [3024.6, 3050.0] and 10 in-aisle heads spanning Z = [1890.0, 2000.0].",
            },
            {
                "sheet": "A-601",
                "note": "94 cabinets (44 C1, 44 C2, 2 N1, 4 N2; 42U, 2000 mm H, 8.0 kW, 1363 kg); 4 perimeter + 12 in-row CRAHs; 4 PDUs (762x813x1959, 225 kVA, 900 mm working space)",
                "application": "Modelled all 94 racks, 16 CRAHs, and 4 PDUs with exact scheduled footprints, heights, facing rotations about footprint centres, and Pset_DCM_* properties.",
            },
            {
                "sheet": "A-602",
                "note": "Cold-aisle containment CAC-BC: 4 roof panels 1530 x 55.5 mm at underside 2000 mm; 4 end doors 60 x 2055.5 mm",
                "application": "Modelled 4 roof panels (split cleanly at COL-A1, cross-aisle, COL-B1) at Z = [2000, 2055.5], Y = [6370, 7900], plus 4 end doors 60 mm thick sitting outside containment ends at Z = [0, 2055.5].",
            },
            {
                "sheet": "A-602",
                "note": "Vertical budget Detail 4: Sprinkler standoff (+3024.6 - 460 = +2564.6 mm) falls below 2600 mm clear height — NO OVERHEAD PATHWAY ZONE IN THIS HALL; 545 mm under-floor pathway zone available",
                "application": "Routed 100% of CT-1, BW-1, and CHW-1 in three vertically separated tiers inside the 545 mm green under-floor pathway zone (Z = [-564.15, -63.0]), achieving zero headroom violations and zero sprinkler standoff violations.",
            },
            {
                "sheet": "A-602 / E-101",
                "note": "CT-1 Telecom Cable Tray 683 W x 127 H; BW-1 Power Busway 128 W x 147 H; 300 mm min separation on at least one axis per ANSI/TIA-942 7.3.1 Table 2",
                "application": f"Modelled exact sections in Tier 1 (Tray Z=[-190,-63]) and Tier 2 (Busway Z=[-360,-213]) using a zero-crossing planar F-tree + C-loop layout achieving {min_tb_sep_mm:.1f} mm minimum separation (>= 300 mm everywhere).",
            },
            {
                "sheet": "E-101",
                "note": "Busway support at 1500 mm maximum per NFPA 70 Article 368 (Note 4); 1800 mm dedicated electrical space above PDUs per NFPA 70 110.26(E) (Note 7); 900 mm PDU front working space (Note 8)",
                "application": f"Placed {n_supports} floor-mounted busway support stanchions (Z=[-600,-360]) at <= {max_bw_span_mm:.1f} mm centres (< 1500 mm max) with zero CHW/tray clashes; kept all CHW piping below floor and horizontally clear of all 4 PDU footprints.",
            },
            {
                "sheet": "M-101",
                "note": "CHW entry at (0, 12470); DN100 steel pipe bare OD 114.3 mm, insulate 25 mm min per ASHRAE 90.1 Table 6.8.3-2, ASTM C585 outer jacket OD 168.3 mm coordinated for clash (Note 4)",
                "application": "Modelled CHW-1 as one connected DN100 network starting at (0, 12470) with outer clash envelope OD 168.3 mm at Tier 3 (Z=[-564.15,-395.85]), serving all 4 rows (>= 86.8% length) and reaching within 1470 mm 2D of all 16 CRAHs (including all 4 perimeter units).",
            },
            {
                "sheet": "F-101",
                "note": "94 ceiling pendent heads (1250 mm from walls, 2500 mm typ, 1500 mm column keep-out relocation) + 10 in-aisle heads under >1200 mm CAC-BC roof (NFPA 13 10.2.7.4.2); 460 mm standoff; no sprinklers below access floor (Note 7)",
                "application": "Modelled all 104 heads at exact plan and deflector elevations; under-floor routing guarantees > 1953 mm clearance below in-aisle deflectors and > 3087 mm below ceiling deflectors with zero NFPA 13 obstructions.",
            },
        ],
    }


def build_ifc(output_path: str):
    """Build complete IFC4 coordination model and write to output_path."""
    f = ifcopenshell.api.run("project.create_file", version="IFC4")

    # Deterministic file header metadata
    f.header.file_description.description = ("ViewDefinition [CoordinationView_V2.0]",)
    f.header.file_name.name = os.path.basename(output_path)
    f.header.file_name.time_stamp = "2026-07-27T00:00:00"
    f.header.file_name.author = ("MEP Coordinator",)
    f.header.file_name.organization = ("Meridian Digital Infrastructure",)
    f.header.file_name.originating_system = "dc_model_solution"
    f.header.file_name.authorization = "Issued for Construction"

    # Project & units (millimetre project length units)
    proj = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcProject", name="Meridian Data Center")
    proj.GlobalId = det_guid("project")
    proj.LongName = "Meridian Data Center — Phase 1 — Data Hall 1"
    proj.Description = "MDC-2026-014 Coordinated MEP & Fit-Out Model (hall_seed005_d100)"
    ifcopenshell.api.run("unit.assign_unit", f, length={"is_metric": True, "raw": "MILLIMETRE"})
    for ua in f.by_type("IfcUnitAssignment"):
        ua.Units = tuple(sorted(ua.Units, key=lambda u: u.id()))

    # Deterministic owner history timestamp if present
    for oh in f.by_type("IfcOwnerHistory"):
        oh.CreationDate = 1785283200

    # Representation contexts
    ctx = ifcopenshell.api.run("context.add_context", f, context_type="Model")
    body = ifcopenshell.api.run(
        "context.add_context", f,
        context_type="Model", context_identifier="Body",
        target_view="MODEL_VIEW", parent=ctx,
    )

    # Spatial hierarchy: Project -> Site -> Building -> BuildingStorey -> Space
    site = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcSite", name="Phase 1")
    site.GlobalId = det_guid("site")
    site.LongName = "Meridian Digital Infrastructure — Phase 1"

    bldg = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcBuilding", name="Data Hall 1")
    bldg.GlobalId = det_guid("building")
    bldg.LongName = "Data Hall 1"

    storey = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="Level 1")
    storey.GlobalId = det_guid("storey")
    storey.LongName = "Data Hall 1 Finished Floor"
    storey.Elevation = 0.0

    space = ifcopenshell.api.run(
        "root.create_entity", f, ifc_class="IfcSpace",
        name="Data Hall 1", predefined_type="INTERNAL",
    )
    space.GlobalId = det_guid("space")
    space.LongName = "Data Hall 1 (hall_seed005_d100)"
    space.CompositionType = "ELEMENT"

    rel_p_s = ifcopenshell.api.run("aggregate.assign_object", f, relating_object=proj, products=[site])
    rel_p_s.GlobalId = det_guid("agg::proj_site")
    rel_s_b = ifcopenshell.api.run("aggregate.assign_object", f, relating_object=site, products=[bldg])
    rel_s_b.GlobalId = det_guid("agg::site_bldg")
    rel_b_st = ifcopenshell.api.run("aggregate.assign_object", f, relating_object=bldg, products=[storey])
    rel_b_st.GlobalId = det_guid("agg::bldg_storey")
    rel_st_sp = ifcopenshell.api.run("aggregate.assign_object", f, relating_object=storey, products=[space])
    rel_st_sp.GlobalId = det_guid("agg::storey_space")

    add_pset(f, space, "Pset_DCM_DataHall", {
        "HallId": "hall_seed005_d100",
        "GrossLengthX_mm": 27000.0,
        "GrossWidthY_mm": 24000.0,
        "CutoutNE_X_mm": 8400.0,
        "CutoutNE_Y_mm": 8400.0,
        "FloorArea_m2": 577.44,
        "FinishedFloorElevation_mm": FINISHED_FLOOR_Z,
        "StructuralSlabElevation_mm": STRUCTURAL_SLAB_TOP_Z,
        "CeilingSoffitElevation_mm": CEILING_SOFFIT_Z,
        "MinimumClearHeight_mm": MIN_CLEAR_HEIGHT_Z,
        "AccessFloorPanelThickness_mm": ACCESS_FLOOR_THK,
        "TileGridPitch_mm": 600.0,
        "StructuralGridPitch_mm": 7200.0,
        "StructuralGridOffset_mm": 150.0,
    }, "space")

    all_elements = []

    # -------------------------------------------------------------------------
    # A. Access Floor Slab (L-shaped, 35 mm thick, Z = [-35, 0])
    # -------------------------------------------------------------------------
    floor = ifcopenshell.api.run(
        "root.create_entity", f, ifc_class="IfcSlab",
        name="ACCESS-FLOOR-01", predefined_type="FLOOR",
    )
    floor.GlobalId = det_guid("ACCESS-FLOOR-01")
    floor.ObjectType = "AccessFloor"
    floor.Tag = "ACCESS-FLOOR-01"
    floor.Description = "Raised Access Floor Panel, 35 mm thick, 600 mm tile grid"
    ifcopenshell.api.run(
        "geometry.assign_representation", f, product=floor,
        representation=make_poly_solid_rep(f, body, ROOM_POLYGON_MM, ACCESS_FLOOR_THK),
    )
    M_floor = np.eye(4, dtype=float)
    M_floor[2, 3] = -ACCESS_FLOOR_THK / 1000.0  # -0.035 m -> Z = [-35, 0]
    ifcopenshell.api.run("geometry.edit_object_placement", f, product=floor, matrix=M_floor)
    add_pset(f, floor, "Pset_DCM_AccessFloor", {
        "PanelThickness_mm": ACCESS_FLOOR_THK,
        "TopElevation_mm": FINISHED_FLOOR_Z,
        "BottomElevation_mm": -ACCESS_FLOOR_THK,
        "PlenumClearDepth_mm": 565.0,
        "PathwayZoneClearHeight_mm": 545.0,
        "UnderPanelClearanceRequired_mm": UNDERFLOOR_PANEL_CLEAR,
        "TileSize_mm": 600.0,
    }, "ACCESS-FLOOR-01")
    all_elements.append(floor)

    # -------------------------------------------------------------------------
    # B. Structural Columns (8 columns, 600 x 600 mm, Z = [0, 3050])
    # -------------------------------------------------------------------------
    for tag, grid_ref, cx, cy in COLUMNS:
        col = ifcopenshell.api.run(
            "root.create_entity", f, ifc_class="IfcColumn",
            name=tag, predefined_type="COLUMN",
        )
        col.GlobalId = det_guid(tag)
        col.ObjectType = "StructuralColumn"
        col.Tag = tag
        col.Description = f"Structural Column at Grid {grid_ref}"
        ifcopenshell.api.run(
            "geometry.assign_representation", f, product=col,
            representation=make_rect_solid_rep(f, body, COLUMN_SIZE, COLUMN_SIZE, COLUMN_HEIGHT),
        )
        M = facing_matrix(cx, cy, FINISHED_FLOOR_Z, "NORTH")
        ifcopenshell.api.run("geometry.edit_object_placement", f, product=col, matrix=M)
        add_pset(f, col, "Pset_DCM_Column", {
            "GridReference": grid_ref,
            "Width_mm": COLUMN_SIZE,
            "Depth_mm": COLUMN_SIZE,
            "Height_mm": COLUMN_HEIGHT,
            "CenterX_mm": cx,
            "CenterY_mm": cy,
        }, tag)
        all_elements.append(col)

    # -------------------------------------------------------------------------
    # C. Server & Distributor Cabinets (94 Racks: IfcFurniture/USERDEFINED/"Rack")
    # -------------------------------------------------------------------------
    racks, inrow_crahs = build_racks_and_inrow_crahs()
    for r in racks:
        rack = ifcopenshell.api.run(
            "root.create_entity", f, ifc_class="IfcFurniture",
            name=r["tag"], predefined_type="USERDEFINED",
        )
        rack.GlobalId = det_guid(r["tag"])
        rack.ObjectType = "Rack"
        rack.Tag = r["tag"]
        rack.Description = r["desc"]
        ifcopenshell.api.run(
            "geometry.assign_representation", f, product=rack,
            representation=make_rect_solid_rep(f, body, r["w"], r["d"], r["h"]),
        )
        cx = r["x0"] + r["w"] / 2.0
        cy = r["y0"] + r["d"] / 2.0
        M = facing_matrix(cx, cy, FINISHED_FLOOR_Z, r["facing"])
        ifcopenshell.api.run("geometry.edit_object_placement", f, product=rack, matrix=M)
        add_pset(f, rack, "Pset_DCM_Rack", {
            "Row": r["row"],
            "CabinetType": r["type"],
            "RackUnits": r["ru"],
            "Width_mm": r["w"],
            "Depth_mm": r["d"],
            "Height_mm": r["h"],
            "Power_kW": 8.0,
            "Load_kg": 1363.0,
            "Facing": r["facing"],
            "TileAddress": r["tile"],
        }, r["tag"])
        all_elements.append(rack)

    # -------------------------------------------------------------------------
    # D. CRAH Units (4 Perimeter + 12 In-Row = 16 IfcUnitaryEquipment)
    # -------------------------------------------------------------------------
    all_crahs = []
    for p in PERIMETER_CRAHS:
        all_crahs.append({
            **p, "row": "PERIMETER", "placement": "PERIMETER",
            "capacity_kw": 100.0, "airflow_m3h": 20000.0, "branch": "DN100",
        })
    all_crahs.extend(inrow_crahs)

    for c in all_crahs:
        crah = ifcopenshell.api.run(
            "root.create_entity", f, ifc_class="IfcUnitaryEquipment",
            name=c["tag"], predefined_type="AIRHANDLER",
        )
        crah.GlobalId = det_guid(c["tag"])
        crah.ObjectType = "CRAH"
        crah.Tag = c["tag"]
        crah.Description = f"{c['placement']} CRAH Unit ({c['branch']}, {c['capacity_kw']:.0f} kW)"
        ifcopenshell.api.run(
            "geometry.assign_representation", f, product=crah,
            representation=make_rect_solid_rep(f, body, c["w"], c["d"], c["h"]),
        )
        cx = c["x0"] + c["w"] / 2.0
        cy = c["y0"] + c["d"] / 2.0
        M = facing_matrix(cx, cy, FINISHED_FLOOR_Z, c["facing"])
        ifcopenshell.api.run("geometry.edit_object_placement", f, product=crah, matrix=M)
        add_pset(f, crah, "Pset_DCM_CRAH", {
            "Placement": c["placement"],
            "Row": c["row"],
            "Width_mm": c["w"],
            "Depth_mm": c["d"],
            "Height_mm": c["h"],
            "Capacity_kW": c["capacity_kw"],
            "Airflow_m3h": c["airflow_m3h"],
            "ChilledWaterBranch": c["branch"],
            "Facing": c["facing"],
            "TileAddress": c["tile"],
            "ServiceClearance_mm": 914.0,
        }, c["tag"])
        all_elements.append(crah)

    # Pre-compute segment AABBs & diagnostic clearances so we can embed Diagnostic #1 on PDUs, Sprinklers & Services
    tray_aabbs = [segment_aabb(s, TRAY_W, TRAY_H) for s in TRAY_SEGMENTS]
    busway_aabbs = [segment_aabb(s, BUSWAY_W, BUSWAY_H) for s in BUSWAY_SEGMENTS]
    chw_aabbs = [segment_aabb(s, CHW_INS_OD, CHW_INS_OD) for s in CHW_SEGMENTS]
    sprinklers = build_sprinkler_list()
    diag = compute_diagnostics(sprinklers, PDUS, tray_aabbs, busway_aabbs, chw_aabbs)

    # -------------------------------------------------------------------------
    # E. Power Distribution Units (4 PDUs: IfcElectricDistributionBoard)
    # -------------------------------------------------------------------------
    for p in PDUS:
        pdu = ifcopenshell.api.run(
            "root.create_entity", f, ifc_class="IfcElectricDistributionBoard",
            name=p["tag"], predefined_type="DISTRIBUTIONBOARD",
        )
        pdu.GlobalId = det_guid(p["tag"])
        pdu.ObjectType = "PDU"
        pdu.Tag = p["tag"]
        pdu.Description = f"Power Distribution Unit, 225 kVA, Serves Row {p['row']}"
        ifcopenshell.api.run(
            "geometry.assign_representation", f, product=pdu,
            representation=make_rect_solid_rep(f, body, p["w"], p["d"], p["h"]),
        )
        cx = p["x0"] + p["w"] / 2.0
        cy = p["y0"] + p["d"] / 2.0
        M = facing_matrix(cx, cy, FINISHED_FLOOR_Z, p["facing"])
        ifcopenshell.api.run("geometry.edit_object_placement", f, product=pdu, matrix=M)
        pclr = diag["pdu_clearances"][p["tag"]]
        add_pset(f, pdu, "Pset_DCM_PDU", {
            "ServesRow": p["row"],
            "Rating_kVA": 225.0,
            "Width_mm": p["w"],
            "Depth_mm": p["d"],
            "Height_mm": p["h"],
            "WorkingSpaceFront_mm": 900.0,
            "DedicatedElectricalSpaceAbove_mm": 1800.0,
            "Facing": p["facing"],
            "TileAddress": p["tile"],
            "ClearanceToNearestCHW_3D_mm": pclr["min_3d_dist_to_chw_mm"],
            "ClearanceToNearestCHW_XY_mm": pclr["min_xy_dist_to_chw_mm"],
            "VerticalOffsetBelowPDUTopToCHW_mm": pclr["vertical_offset_below_pdu_top_mm"],
            "CHWInDedicatedSpaceAbove": pclr["chw_in_1800mm_dedicated_space"],
        }, p["tag"])
        all_elements.append(pdu)

    # -------------------------------------------------------------------------
    # F. Cold-Aisle Containment CAC-BC (4 Roof Panels + 4 End Doors)
    # -------------------------------------------------------------------------
    for tag, x0, x1 in CAC_ROOF_PANELS:
        length = x1 - x0
        cx = (x0 + x1) / 2.0
        roof = ifcopenshell.api.run(
            "root.create_entity", f, ifc_class="IfcCovering",
            name=tag, predefined_type="USERDEFINED",
        )
        roof.GlobalId = det_guid(tag)
        roof.ObjectType = "ContainmentRoof"
        roof.Tag = tag
        roof.Description = "Cold-Aisle Containment Roof Panel (CAC-BC, Rows B/C)"
        ifcopenshell.api.run(
            "geometry.assign_representation", f, product=roof,
            representation=make_rect_solid_rep(f, body, length, CAC_ROOF_WIDTH, CAC_ROOF_THK),
        )
        M = facing_matrix(cx, CAC_Y_CENTER, CAC_ROOF_UNDERSIDE_Z, "NORTH")
        ifcopenshell.api.run("geometry.edit_object_placement", f, product=roof, matrix=M)
        add_pset(f, roof, "Pset_DCM_Containment", {
            "ContainmentTag": "CAC-BC",
            "ContainsRows": "B/C",
            "ElementRole": "ROOF_PANEL",
            "Length_mm": length,
            "Width_mm": CAC_ROOF_WIDTH,
            "Thickness_mm": CAC_ROOF_THK,
            "UndersideElevation_mm": CAC_ROOF_UNDERSIDE_Z,
        }, tag)
        all_elements.append(roof)

    for tag, x0, x1 in CAC_END_DOORS:
        thk = x1 - x0
        cx = (x0 + x1) / 2.0
        door = ifcopenshell.api.run(
            "root.create_entity", f, ifc_class="IfcDoor",
            name=tag, predefined_type="DOOR",
        )
        door.GlobalId = det_guid(tag)
        door.ObjectType = "ContainmentDoor"
        door.Tag = tag
        door.OverallWidth = CAC_ROOF_WIDTH
        door.OverallHeight = CAC_DOOR_HEIGHT
        door.Description = "Cold-Aisle Containment End Door (CAC-BC, Rows B/C)"
        ifcopenshell.api.run(
            "geometry.assign_representation", f, product=door,
            representation=make_rect_solid_rep(f, body, thk, CAC_ROOF_WIDTH, CAC_DOOR_HEIGHT),
        )
        M = facing_matrix(cx, CAC_Y_CENTER, FINISHED_FLOOR_Z, "NORTH")
        ifcopenshell.api.run("geometry.edit_object_placement", f, product=door, matrix=M)
        add_pset(f, door, "Pset_DCM_Containment", {
            "ContainmentTag": "CAC-BC",
            "ContainsRows": "B/C",
            "ElementRole": "END_DOOR",
            "Thickness_mm": thk,
            "Width_mm": CAC_ROOF_WIDTH,
            "Height_mm": CAC_DOOR_HEIGHT,
        }, tag)
        all_elements.append(door)

    # -------------------------------------------------------------------------
    # G. Sprinkler Heads (94 Ceiling + 10 In-Aisle = 104 IfcFireSuppressionTerminal)
    # -------------------------------------------------------------------------
    for s in sprinklers:
        spr = ifcopenshell.api.run(
            "root.create_entity", f, ifc_class="IfcFireSuppressionTerminal",
            name=s["tag"], predefined_type="SPRINKLER",
        )
        spr.GlobalId = det_guid(s["tag"])
        spr.ObjectType = "CeilingSprinkler" if s["kind"] == "CEILING" else "InAisleSprinkler"
        spr.Tag = s["tag"]
        spr.Description = f"Wet-Pipe Pendent Sprinkler Head ({s['kind']})"
        h_head = s["z1"] - s["z0"]
        ifcopenshell.api.run(
            "geometry.assign_representation", f, product=spr,
            representation=make_circle_solid_rep(f, body, SPRINKLER_RADIUS, h_head),
        )
        M = facing_matrix(s["x"], s["y"], s["z0"], "NORTH")
        ifcopenshell.api.run("geometry.edit_object_placement", f, product=spr, matrix=M)
        sc = diag["spr_clearances"][s["tag"]]
        add_pset(f, spr, "Pset_DCM_Sprinkler", {
            "HeadType": s["kind"],
            "DeflectorElevation_mm": s["deflector_z"],
            "StandoffRequired_mm": SPRINKLER_STANDOFF,
            "VerticalClearanceToTray_mm": sc["tray_v_clear_mm"],
            "VerticalClearanceToBusway_mm": sc["busway_v_clear_mm"],
            "VerticalClearanceToCHW_mm": sc["chw_v_clear_mm"],
            "MinVerticalClearanceAnyService_mm": sc["min_v_clear_mm"],
            "TrayPassesUnderHead": sc["tray_passes_under"],
            "BuswayPassesUnderHead": sc["busway_passes_under"],
            "CHWPassesUnderHead": sc["chw_passes_under"],
        }, s["tag"])
        all_elements.append(spr)

    # -------------------------------------------------------------------------
    # H. Routed MEP Services (3 Connected Under-Floor Networks)
    # -------------------------------------------------------------------------

    # H1. Telecom Cable Tray (CT-1)
    tray_sys = ifcopenshell.api.run("system.add_system", f, ifc_class="IfcDistributionSystem")
    tray_sys.GlobalId = det_guid("sys::CT-1")
    tray_sys.Name = "CT-1 Telecom Cable Tray"
    tray_sys.PredefinedType = "DATA"
    tray_elems = []
    tray_total_len = 0.0
    for i, seg in enumerate(TRAY_SEGMENTS):
        tag, axis, fixed, s0, s1, zc = seg
        L = s1 - s0
        tray_total_len += L
        e = ifcopenshell.api.run(
            "root.create_entity", f, ifc_class="IfcCableCarrierSegment",
            name=tag, predefined_type="CABLELADDERSEGMENT",
        )
        e.GlobalId = det_guid(tag)
        e.ObjectType = "CableTray"
        e.Tag = tag
        e.Description = f"Telecom Ladder Cable Tray CT-1 (683x127 mm, {axis}-run, L={L:.1f} mm)"
        ifcopenshell.api.run(
            "geometry.assign_representation", f, product=e,
            representation=make_rect_solid_rep(f, body, TRAY_W, TRAY_H, L),
        )
        M = segment_matrix(axis, fixed, s0, zc)
        ifcopenshell.api.run("geometry.edit_object_placement", f, product=e, matrix=M)
        add_pset(f, e, "Pset_DCM_CableTray", {
            "PathwayTag": "CT-1",
            "Service": "TELECOM",
            "Axis": axis,
            "SectionWidth_mm": TRAY_W,
            "SectionHeight_mm": TRAY_H,
            "Length_mm": round(L, 2),
            "Zone": "UNDER_FLOOR_PLENUM",
            "ElevationCenter_mm": zc,
            "ElevationBottom_mm": zc - TRAY_H / 2.0,
            "ElevationTop_mm": zc + TRAY_H / 2.0,
            "UnderFloorLength_mm": round(L, 2),
            "OverheadLength_mm": 0.0,
            "MinSeparationToBusway_mm": round(diag["tray_min_sep"][i], 2),
        }, tag)
        tray_elems.append(e)
        all_elements.append(e)
    rel_sys_ct = ifcopenshell.api.run("system.assign_system", f, products=tray_elems, system=tray_sys)
    rel_sys_ct.GlobalId = det_guid("sysassign::CT-1")
    add_pset(f, tray_sys, "Pset_DCM_SystemSummary", {
        "PathwayTag": "CT-1",
        "Service": "TELECOM",
        "SegmentCount": len(tray_elems),
        "TotalLength_mm": round(tray_total_len, 2),
        "UnderFloorLength_mm": round(tray_total_len, 2),
        "OverheadLength_mm": 0.0,
        "ClearHeightBandLength_mm": 0.0,
        "TierCenterElevation_mm": TRAY_ZC,
        "MinSeparationToBusway_mm": round(diag["global_min_tb_sep"], 2),
    }, "sys::CT-1")

    # H2. Power Busway (BW-1)
    bw_sys = ifcopenshell.api.run("system.add_system", f, ifc_class="IfcDistributionSystem")
    bw_sys.GlobalId = det_guid("sys::BW-1")
    bw_sys.Name = "BW-1 Power Busway"
    bw_sys.PredefinedType = "ELECTRICAL"
    bw_elems = []
    bw_total_len = 0.0
    for i, seg in enumerate(BUSWAY_SEGMENTS):
        tag, axis, fixed, s0, s1, zc = seg
        L = s1 - s0
        bw_total_len += L
        e = ifcopenshell.api.run(
            "root.create_entity", f, ifc_class="IfcCableSegment",
            name=tag, predefined_type="BUSBARSEGMENT",
        )
        e.GlobalId = det_guid(tag)
        e.ObjectType = "Busway"
        e.Tag = tag
        e.Description = f"Power Busway BW-1 (128x147 mm, {axis}-run, L={L:.1f} mm)"
        ifcopenshell.api.run(
            "geometry.assign_representation", f, product=e,
            representation=make_rect_solid_rep(f, body, BUSWAY_W, BUSWAY_H, L),
        )
        M = segment_matrix(axis, fixed, s0, zc)
        ifcopenshell.api.run("geometry.edit_object_placement", f, product=e, matrix=M)
        add_pset(f, e, "Pset_DCM_Busway", {
            "PathwayTag": "BW-1",
            "Service": "POWER",
            "Axis": axis,
            "SectionWidth_mm": BUSWAY_W,
            "SectionHeight_mm": BUSWAY_H,
            "Length_mm": round(L, 2),
            "MaxSupportSpacing_mm": 1500.0,
            "Zone": "UNDER_FLOOR_PLENUM",
            "ElevationCenter_mm": zc,
            "ElevationBottom_mm": zc - BUSWAY_H / 2.0,
            "ElevationTop_mm": zc + BUSWAY_H / 2.0,
            "UnderFloorLength_mm": round(L, 2),
            "OverheadLength_mm": 0.0,
            "MinSeparationToTray_mm": round(diag["bw_min_sep"][i], 2),
        }, tag)
        bw_elems.append(e)
        all_elements.append(e)
    rel_sys_bw = ifcopenshell.api.run("system.assign_system", f, products=bw_elems, system=bw_sys)
    rel_sys_bw.GlobalId = det_guid("sysassign::BW-1")

    # H3. Chilled-Water Pipe (CHW-1, DN100, Insulated ASTM C585 OD 168.3 mm)
    chw_sys = ifcopenshell.api.run("system.add_system", f, ifc_class="IfcDistributionSystem")
    chw_sys.GlobalId = det_guid("sys::CHW-1")
    chw_sys.Name = "CHW-1 Chilled Water Main"
    chw_sys.PredefinedType = "CHILLEDWATER"
    chw_elems = []
    chw_total_len = 0.0
    for seg in CHW_SEGMENTS:
        tag, axis, fixed, s0, s1, zc = seg
        L = s1 - s0
        chw_total_len += L
        e = ifcopenshell.api.run(
            "root.create_entity", f, ifc_class="IfcPipeSegment",
            name=tag, predefined_type="RIGIDSEGMENT",
        )
        e.GlobalId = det_guid(tag)
        e.ObjectType = "ChilledWaterPipe"
        e.Tag = tag
        e.Description = f"Insulated Chilled-Water Steel Pipe CHW-1 (DN100, Bare 114.3 / Ins OD 168.3 mm, {axis}-run, L={L:.1f} mm)"
        ifcopenshell.api.run(
            "geometry.assign_representation", f, product=e,
            representation=make_circle_solid_rep(f, body, CHW_INS_R, L),
        )
        M = segment_matrix(axis, fixed, s0, zc)
        ifcopenshell.api.run("geometry.edit_object_placement", f, product=e, matrix=M)
        add_pset(f, e, "Pset_DCM_ChilledWater", {
            "PathwayTag": "CHW-1",
            "Service": "CHILLED_WATER",
            "Axis": axis,
            "NominalDiameter": "DN100",
            "BareOD_mm": CHW_BARE_OD,
            "InsulationThickness_mm": round((CHW_INS_OD - CHW_BARE_OD) / 2.0, 2),
            "InsulatedOD_mm": CHW_INS_OD,
            "Length_mm": round(L, 2),
            "Zone": "UNDER_FLOOR_PLENUM",
            "ElevationCenter_mm": zc,
            "ElevationBottom_mm": zc - CHW_INS_R,
            "ElevationTop_mm": zc + CHW_INS_R,
            "UnderFloorLength_mm": round(L, 2),
            "OverheadLength_mm": 0.0,
        }, tag)
        chw_elems.append(e)
        all_elements.append(e)
    rel_sys_chw = ifcopenshell.api.run("system.assign_system", f, products=chw_elems, system=chw_sys)
    rel_sys_chw.GlobalId = det_guid("sysassign::CHW-1")
    add_pset(f, chw_sys, "Pset_DCM_SystemSummary", {
        "PathwayTag": "CHW-1",
        "Service": "CHILLED_WATER",
        "SegmentCount": len(chw_elems),
        "TotalLength_mm": round(chw_total_len, 2),
        "UnderFloorLength_mm": round(chw_total_len, 2),
        "OverheadLength_mm": 0.0,
        "ClearHeightBandLength_mm": 0.0,
        "TierCenterElevation_mm": CHW_ZC,
        "InsulatedOD_mm": CHW_INS_OD,
    }, "sys::CHW-1")

    # -------------------------------------------------------------------------
    # I. Busway Support Stanchions (Diagnostic #4, <= 1400 mm < 1500 mm limit)
    # -------------------------------------------------------------------------
    supports, max_bw_span = build_busway_supports()
    for sup in supports:
        se = ifcopenshell.api.run(
            "root.create_entity", f, ifc_class="IfcBuildingElementProxy",
            name=sup["tag"], predefined_type="USERDEFINED",
        )
        se.GlobalId = det_guid(sup["tag"])
        se.ObjectType = "BuswaySupport"
        se.Tag = sup["tag"]
        se.Description = f"Floor-Mounted Busway Support Stanchion for {sup['parent_seg']}"
        ifcopenshell.api.run(
            "geometry.assign_representation", f, product=se,
            representation=make_rect_solid_rep(f, body, sup["wx"], sup["wy"], sup["h"]),
        )
        M = facing_matrix(sup["cx"], sup["cy"], sup["z0"], "NORTH")
        ifcopenshell.api.run("geometry.edit_object_placement", f, product=se, matrix=M)
        add_pset(f, se, "Pset_DCM_Support", {
            "SupportedService": "POWER",
            "ParentSegment": sup["parent_seg"],
            "CenterSpacing_mm": sup["spacing_mm"],
            "MaxAllowableSpacing_mm": 1500.0,
        }, sup["tag"])
        all_elements.append(se)

    add_pset(f, bw_sys, "Pset_DCM_SystemSummary", {
        "PathwayTag": "BW-1",
        "Service": "POWER",
        "SegmentCount": len(bw_elems),
        "TotalLength_mm": round(bw_total_len, 2),
        "UnderFloorLength_mm": round(bw_total_len, 2),
        "OverheadLength_mm": 0.0,
        "ClearHeightBandLength_mm": 0.0,
        "TierCenterElevation_mm": BUSWAY_ZC,
        "MinSeparationToTray_mm": round(diag["global_min_tb_sep"], 2),
        "SupportCount": len(supports),
        "MaxUnsupportedSpan_mm": round(max_bw_span, 2),
    }, "sys::BW-1")

    # -------------------------------------------------------------------------
    # J. Explicit Service Taps & Terminations (Diagnostic #5)
    # -------------------------------------------------------------------------
    taps = build_service_taps_and_terminations(inrow_crahs)
    for tp in taps:
        te = ifcopenshell.api.run(
            "root.create_entity", f, ifc_class="IfcBuildingElementProxy",
            name=tp["tag"], predefined_type="USERDEFINED",
        )
        te.GlobalId = det_guid(tp["tag"])
        te.ObjectType = tp["object_type"]
        te.Tag = tp["tag"]
        te.Description = f"{tp['service']} {tp['object_type']} serving {tp['serves']}"
        ifcopenshell.api.run(
            "geometry.assign_representation", f, product=te,
            representation=make_rect_solid_rep(f, body, tp["wx"], tp["wy"], tp["h"]),
        )
        M = facing_matrix(tp["cx"], tp["cy"], tp["z0"], "NORTH")
        ifcopenshell.api.run("geometry.edit_object_placement", f, product=te, matrix=M)
        add_pset(f, te, "Pset_DCM_Termination", {
            "Service": tp["service"],
            "Serves": tp["serves"],
            "ElevationBottom_mm": tp["z0"],
            "ElevationTop_mm": tp["z0"] + tp["h"],
        }, tp["tag"])
        all_elements.append(te)

    # Contain all physical elements in Level 1 BuildingStorey deterministically
    # (Direct entity creation preserves exact element order and avoids set-order placement rewrites)
    f.createIfcRelContainedInSpatialStructure(
        det_guid("spatial::storey_elements"),
        None,
        "DataHall1Containment",
        None,
        all_elements,
        storey,
    )

    # Ensure deterministic GlobalIds on all remaining IfcRelationship entities created by API
    for idx, rel in enumerate(f.by_type("IfcRelationship")):
        if not rel.GlobalId:
            rel.GlobalId = det_guid(f"rel::{idx}")
    # Also deterministically stabilize any API-generated IfcRelDefinesByProperties GlobalIds
    for idx, rel in enumerate(f.by_type("IfcRelDefinesByProperties")):
        pset_name = rel.RelatingPropertyDefinition.Name if rel.RelatingPropertyDefinition else str(idx)
        objs = ",".join(o.Name or o.GlobalId for o in rel.RelatedObjects)
        rel.GlobalId = det_guid(f"reldef::{objs}::{pset_name}")

    # Write IFC file
    out_dir = os.path.dirname(os.path.abspath(output_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    f.write(output_path)

    # Write companion reconciliation.json alongside IFC (Diagnostic #6)
    rec_path = os.path.join(out_dir, "reconciliation.json")
    rec_log = build_reconciliation_log(
        tray_total_len, bw_total_len, chw_total_len,
        max_bw_span, diag["global_min_tb_sep"],
        len(supports), len(taps),
    )
    with open(rec_path, "w", encoding="utf-8") as fp:
        json.dump(rec_log, fp, indent=2)


def main():
    output_path = sys.argv[1] if len(sys.argv) > 1 else "output/model.ifc"
    build_ifc(output_path)


if __name__ == "__main__":
    main()
