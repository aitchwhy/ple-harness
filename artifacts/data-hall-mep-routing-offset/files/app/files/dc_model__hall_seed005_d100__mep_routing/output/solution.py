#!/usr/bin/env python3
"""
Meridian Data Center — Phase 1 — Data Hall 1 (hall_seed005_d100)
Coordinated IFC4 BIM Model Generator (Architecture + Structure + Fire Protection + Overhead/Plenum MEP)

Generates a deterministic, schema-validated IFC4 model (millimetre project units,
metre placement-matrix translations, 2D profile points) from drawing-sheet literals
(A-101, A-301, A-601, A-602, M-101, E-101, F-101), plus a drawing-note reconciliation
JSON log alongside the IFC file.

Usage:
    python3 output/solution.py [output_ifc_path]
Default output:
    output/model.ifc  (+ output/reconciliation.json)
"""

import json
import math
import os
import sys
import uuid

import ifcopenshell
import ifcopenshell.api
import ifcopenshell.guid
import numpy as np


# ==============================================================================
# 1. DRAWING-DERIVED CONSTANTS (BAKED LITERALS — NO RUNTIME PNG READING)
# ==============================================================================

# Room outline (A-101): 27000 x 24000 mm with 8400 x 8400 mm NE cutout (577.44 m^2)
ROOM_WIDTH_MM = 27000.0
ROOM_DEPTH_MM = 24000.0
CUTOUT_WIDTH_MM = 8400.0
CUTOUT_DEPTH_MM = 8400.0
ROOM_POLYGON_MM = [
    (0.0, 0.0),
    (27000.0, 0.0),
    (27000.0, 15600.0),
    (18600.0, 15600.0),
    (18600.0, 24000.0),
    (0.0, 24000.0),
]

# Vertical datums (A-301, A-602)
FINISHED_FLOOR_Z = 0.0
ACCESS_FLOOR_THK = 35.0          # Z = [-35.0, 0.0]
STRUCTURAL_SLAB_Z = -600.0       # Plenum void = 565 mm (-600 to -35)
PLENUM_CLEAR_UNDER_PANEL = 20.0  # ANSI/TIA-942-B 8.6.2 -> max pathway top = -55 mm
UNDERFLOOR_PATHWAY_TOP_Z = -ACCESS_FLOOR_THK - PLENUM_CLEAR_UNDER_PANEL  # -55.0 mm
CEILING_SOFFIT_Z = 3050.0
MIN_CLEAR_HEIGHT_Z = 2600.0      # ANSI/TIA-942
SPRINKLER_DEFLECTOR_DROP = 25.4  # Below soffit -> 3024.6 mm
CEILING_DEFLECTOR_Z = CEILING_SOFFIT_Z - SPRINKLER_DEFLECTOR_DROP  # 3024.6 mm
SPRINKLER_STANDOFF_MM = 460.0    # 3024.6 - 460 = 2564.6 < 2600 -> no overhead band
IN_AISLE_DEFLECTOR_Z = 1890.0    # 110 mm below containment roof underside (+2000)

# Floor tile grid & structural grid (A-101)
TILE_PITCH_MM = 600.0
STRUCT_GRID_PITCH_MM = 7200.0
STRUCT_GRID_OFFSET_MM = 150.0
COL_WIDTH_MM = 600.0
COL_DEPTH_MM = 600.0
COL_HEIGHT_MM = CEILING_SOFFIT_Z  # 3050.0 mm (A-301 Note 4: FF ±0 to soffit)

STRUCT_COLS = [
    ("COL-A1", "A", "1", 7050.0, 7050.0),
    ("COL-B1", "B", "1", 14250.0, 7050.0),
    ("COL-C1", "C", "1", 21450.0, 7050.0),
    ("COL-A2", "A", "2", 7050.0, 14250.0),
    ("COL-B2", "B", "2", 14250.0, 14250.0),
    ("COL-C2", "C", "2", 21450.0, 14250.0),
    ("COL-A3", "A", "3", 7050.0, 21450.0),
    ("COL-B3", "B", "3", 14250.0, 21450.0),
]

# Cabinet rows & bay sequences (A-101, A-601)
ROW_START_X = 1800.0             # Tile col D (3 * 600)
CROSS_AISLE_EAST_X = 12600.0     # Re-registers all rows onto tile line 21
CABINET_HEIGHT_MM = 2000.0
CABINET_RU = 42
CABINET_KW = 8.0
CABINET_LOAD_KG = 1363.0

BAY_WIDTHS = {
    "C1": 600.0,
    "C2": 600.0,
    "N1": 800.0,
    "N2": 800.0,
    "CU": 600.0,
    "SP": 600.0,
}

ROWS_DEF = [
    {
        "row": "A",
        "yc": 3000.0,
        "depth": 1200.0,
        "facing": "SOUTH",
        "seq": ["4C1", "CU", "4C1", "N1", "4C1", "CU", "CA", "7C1", "SP", "CU", "6C1"],
    },
    {
        "row": "B",
        "yc": 5935.0,
        "depth": 1070.0,
        "facing": "NORTH",
        "seq": ["4C2", "CU", "3C2", "2-600", "2C2", "2N2", "CU", "CA",
                "2C2", "2-600", "3C2", "CU", "SP", "5C2", "2-600"],
    },
    {
        "row": "C",
        "yc": 8400.0,
        "depth": 1200.0,
        "facing": "SOUTH",
        "seq": ["4C1", "CU", "3C1", "2-600", "2C1", "CU", "2C1", "CA",
                "N1", "2-600", "4C1", "SP", "CU", "4C1", "2-600"],
    },
    {
        "row": "D",
        "yc": 11335.0,
        "depth": 1070.0,
        "facing": "NORTH",
        "seq": ["5C2", "CU", "3C2", "2N2", "3C2", "CU", "CA", "8C2", "SP", "CU", "6C2"],
    },
]

# Perimeter CRAHs (A-101, A-601, M-101)
PERIMETER_CRAHS = [
    {"tag": "CRAH-01", "tile": "B01", "x0": 600.0, "y0": 0.0, "w": 1200.0, "d": 900.0, "h": 2000.0, "facing": "NORTH"},
    {"tag": "CRAH-02", "tile": "P01", "x0": 9000.0, "y0": 0.0, "w": 1200.0, "d": 900.0, "h": 2000.0, "facing": "NORTH"},
    {"tag": "CRAH-03", "tile": "AC01", "x0": 16800.0, "y0": 0.0, "w": 1200.0, "d": 900.0, "h": 2000.0, "facing": "NORTH"},
    {"tag": "CRAH-04", "tile": "AQ01", "x0": 25200.0, "y0": 0.0, "w": 1200.0, "d": 900.0, "h": 2000.0, "facing": "NORTH"},
]

# PDUs (A-101 Note 8, A-601, E-101): 762 W x 813 D x 1959 H, 1800 mm east of row end, front flush with row front
PDUS_DEF = [
    {"tag": "PDU-01", "row": "A", "tile": "AN05", "x0": 23400.0, "y0": 2400.0, "w": 762.0, "d": 813.0, "h": 1959.0, "facing": "SOUTH"},
    {"tag": "PDU-02", "row": "B", "tile": "AM10", "x0": 22800.0, "y0": 5657.0, "w": 762.0, "d": 813.0, "h": 1959.0, "facing": "NORTH"},
    {"tag": "PDU-03", "row": "C", "tile": "AL14", "x0": 22400.0, "y0": 7800.0, "w": 762.0, "d": 813.0, "h": 1959.0, "facing": "SOUTH"},
    {"tag": "PDU-04", "row": "D", "tile": "AO19", "x0": 24000.0, "y0": 11057.0, "w": 762.0, "d": 813.0, "h": 1959.0, "facing": "NORTH"},
]

# Cold-Aisle Containment CAC-BC (A-101, A-301, A-602)
# Cold aisle between Row B (front 6470) and Row C (front 7800): clear = 1330, roof width = 1530 (Y = 6370..7900, yc = 7135)
CAC_Y0 = 6370.0
CAC_Y1 = 7900.0
CAC_YC = 7135.0
CAC_ROOF_WIDTH = 1530.0
CAC_ROOF_THK = 55.5
CAC_ROOF_Z0 = 2000.0
CAC_ROOF_Z1 = 2055.5
CAC_DOOR_THK = 60.0
CAC_DOOR_H = 2055.5

CAC_ROOF_PANELS = [
    ("CAC-BC-ROOF-01", 1800.0, 6750.0),    # West of Col A1
    ("CAC-BC-ROOF-02", 7350.0, 11400.0),   # Between Col A1 and Cross Aisle
    ("CAC-BC-ROOF-03", 12600.0, 13950.0),  # Between Cross Aisle and Col B1
    ("CAC-BC-ROOF-04", 14550.0, 21000.0),  # Between Col B1 and East End (west of Col C1)
]

CAC_END_DOORS = [
    ("CAC-BC-DOOR-01", 1740.0, 1800.0),
    ("CAC-BC-DOOR-02", 11400.0, 11460.0),
    ("CAC-BC-DOOR-03", 12540.0, 12600.0),
    ("CAC-BC-DOOR-04", 21000.0, 21060.0),
]

# Sprinkler Heads (F-101, A-301): 94 ceiling + 10 in-aisle = 104 total
SPRINKLER_RADIUS_MM = 25.0

IN_AISLE_HEADS_X = [
    2300.0, 4275.0, 6250.0,               # Under Roof Panel 1
    7850.0, 10900.0,                      # Under Roof Panel 2
    13275.0,                              # Under Roof Panel 3
    15050.0, 16866.7, 18683.3, 20500.0,   # Under Roof Panel 4
]

# Service Entry (M-101, E-101)
SERVICE_ENTRY_XY = (0.0, 12470.0)

# Pathway Cross-Sections & Under-Floor Z-Tiers (A-602, M-101, E-101, A-301)
# Under-floor pathway zone: Z in [-600.0, -55.0] (545 mm clear void below 20 mm panel clearance)
TRAY_W = 683.0
TRAY_H = 127.0
TRAY_ZC = -136.5            # Z = [-200.0, -73.0], 38 mm clear below -35 panel underside

BUSWAY_W = 128.0
BUSWAY_H = 147.0
BUSWAY_ZC = -146.5          # Z = [-220.0, -73.0], 38 mm clear below -35 panel underside
BUSWAY_MAX_SUPPORT_MM = 1500.0

CHW_BARE_OD = 114.3         # DN100 (NPS 4)
CHW_INSUL_THK = 27.0        # ASTM C585 jacket (min 25.4 mm per ASHRAE 90.1 / prompt)
CHW_INSULATED_OD = 168.3    # M-101 Note 4: coordinate 168.3 mm OD over insulation
CHW_R = CHW_INSULATED_OD / 2.0  # 84.15 mm
CHW_ZC = -465.85            # Z = [-550.0, -381.7], 50 mm above -600 slab, 161.7 mm below busway

TRAY_BUSWAY_MIN_SEP_MM = 300.0
PDU_DEDICATED_SPACE_MM = 1800.0


# ==============================================================================
# 2. GEOMETRY EXPANSION HELPERS
# ==============================================================================

def idx_to_col_letters(idx_zero_based):
    """Convert 0-based tile column index to Excel-style letters (0->A, 26->AA)."""
    n = idx_zero_based + 1
    out = []
    while n > 0:
        n, rem = divmod(n - 1, 26)
        out.append(chr(ord("A") + rem))
    return "".join(reversed(out))


def tile_address(x_mm, y_mm):
    """Return access-floor tile address containing SW corner (x_mm, y_mm)."""
    col = int(math.floor((x_mm + 1e-6) / TILE_PITCH_MM))
    row = int(math.floor((y_mm + 1e-6) / TILE_PITCH_MM)) + 1
    return f"{idx_to_col_letters(col)}{row:02d}"


def parse_bay_token(tok):
    if tok == "CA":
        return [("CA", 0.0)]
    if "-" in tok:
        cnt, width = tok.split("-")
        return [("OMIT", float(width))] * int(cnt)
    i = 0
    while i < len(tok) and tok[i].isdigit():
        i += 1
    cnt = int(tok[:i]) if i > 0 else 1
    typ = tok[i:]
    return [(typ, BAY_WIDTHS[typ])] * cnt


def build_background_data():
    racks = []
    crahs = []
    row_bounds = {}

    for rdef in ROWS_DEF:
        rname = rdef["row"]
        yc = rdef["yc"]
        depth = rdef["depth"]
        facing = rdef["facing"]
        y0 = yc - depth / 2.0
        y1 = yc + depth / 2.0
        x = ROW_START_X
        cab_i = 0
        cu_i = 0
        rx0, rx1 = 1e9, -1e9
        for tok in rdef["seq"]:
            for typ, w in parse_bay_token(tok):
                if typ == "CA":
                    x = CROSS_AISLE_EAST_X
                    continue
                if typ in ("C1", "C2", "N1", "N2"):
                    cab_i += 1
                    racks.append({
                        "tag": f"RACK-{rname}{cab_i:02d}",
                        "row": rname,
                        "cab_type": typ,
                        "tile": tile_address(x, y0),
                        "x0": x,
                        "x1": x + w,
                        "y0": y0,
                        "y1": y1,
                        "z0": 0.0,
                        "z1": CABINET_HEIGHT_MM,
                        "w": w,
                        "d": depth,
                        "h": CABINET_HEIGHT_MM,
                        "facing": facing,
                    })
                    rx0 = min(rx0, x)
                    rx1 = max(rx1, x + w)
                elif typ == "CU":
                    cu_i += 1
                    crahs.append({
                        "tag": f"CRAH-{rname}{cu_i:02d}",
                        "placement": "IN_ROW",
                        "row": rname,
                        "tile": tile_address(x, y0),
                        "x0": x,
                        "x1": x + w,
                        "y0": y0,
                        "y1": y1,
                        "z0": 0.0,
                        "z1": CABINET_HEIGHT_MM,
                        "w": w,
                        "d": depth,
                        "h": CABINET_HEIGHT_MM,
                        "facing": facing,
                        "capacity_kw": 50.0,
                        "airflow_m3h": 9000.0,
                        "service": "CHILLED WATER, DN50",
                    })
                    rx0 = min(rx0, x)
                    rx1 = max(rx1, x + w)
                x += w
        row_bounds[rname] = (rx0, rx1, y0, y1, yc)

    for pc in PERIMETER_CRAHS:
        crahs.append({
            "tag": pc["tag"],
            "placement": "PERIMETER",
            "row": "PERIMETER",
            "tile": pc["tile"],
            "x0": pc["x0"],
            "x1": pc["x0"] + pc["w"],
            "y0": pc["y0"],
            "y1": pc["y0"] + pc["d"],
            "z0": 0.0,
            "z1": pc["h"],
            "w": pc["w"],
            "d": pc["d"],
            "h": pc["h"],
            "facing": pc["facing"],
            "capacity_kw": 100.0,
            "airflow_m3h": 20000.0,
            "service": "CHILLED WATER, DN100",
        })

    # Build 94 ceiling sprinkler heads + 10 in-aisle sprinkler heads (F-101)
    sprinklers = []
    c_idx = 0
    # Rows m = 0..4 (Y = 1250, 3750, 6250, 8750, 11250), 11 columns each = 55 heads
    for m in range(5):
        y = 1250.0 + 2500.0 * m
        for k in range(11):
            x = 1250.0 + 2500.0 * k
            c_idx += 1
            sprinklers.append({
                "tag": f"SPR-C{c_idx:02d}",
                "kind": "Ceiling",
                "x": x,
                "y": y,
                "z0": CEILING_DEFLECTOR_Z,
                "z1": CEILING_SOFFIT_Z,
                "deflector_z": CEILING_DEFLECTOR_Z,
            })
    # Row m = 5 (Y ~ 13750; east wing Y = 14350 except X=21250 relocated to Y=13750 for Col C2)
    for k in range(11):
        x = 1250.0 + 2500.0 * k
        if x > 18600.0 and abs(x - 21250.0) > 1.0:
            y = 14350.0
        else:
            y = 13750.0
        c_idx += 1
        sprinklers.append({
            "tag": f"SPR-C{c_idx:02d}",
            "kind": "Ceiling",
            "x": x,
            "y": y,
            "z0": CEILING_DEFLECTOR_Z,
            "z1": CEILING_SOFFIT_Z,
            "deflector_z": CEILING_DEFLECTOR_Z,
        })
    # Rows m = 6..9 (Y = 16250, 18750, 21250, 23750), 7 columns each (last col at X=17350) = 28 heads
    north_xs = [1250.0, 3750.0, 6250.0, 8750.0, 11250.0, 13750.0, 17350.0]
    for m in range(6, 10):
        y = 1250.0 + 2500.0 * m
        for x in north_xs:
            c_idx += 1
            sprinklers.append({
                "tag": f"SPR-C{c_idx:02d}",
                "kind": "Ceiling",
                "x": x,
                "y": y,
                "z0": CEILING_DEFLECTOR_Z,
                "z1": CEILING_SOFFIT_Z,
                "deflector_z": CEILING_DEFLECTOR_Z,
            })
    assert c_idx == 94

    for i, x in enumerate(IN_AISLE_HEADS_X, 1):
        sprinklers.append({
            "tag": f"SPR-A{i:02d}",
            "kind": "InAisle",
            "x": x,
            "y": CAC_YC,
            "z0": IN_AISLE_DEFLECTOR_Z,
            "z1": CAC_ROOF_Z0,
            "deflector_z": IN_AISLE_DEFLECTOR_Z,
        })
    assert len(sprinklers) == 104

    return racks, crahs, row_bounds, sprinklers


# ==============================================================================
# 3. COORDINATED MEP ROUTES, SUPPORTS, AND TERMINATIONS
# ==============================================================================

def make_segment(svc, tag, p1, p2, w, h, zc, shape="rect"):
    x1, y1 = p1
    x2, y2 = p2
    if abs(x2 - x1) >= abs(y2 - y1):
        axis = "X"
        x0, x1_hi = min(x1, x2), max(x1, x2)
        y0, y1_hi = y1 - w / 2.0, y1 + w / 2.0
        length = x1_hi - x0
    else:
        axis = "Y"
        y0, y1_hi = min(y1, y2), max(y1, y2)
        x0, x1_hi = x1 - w / 2.0, x1 + w / 2.0
        length = y1_hi - y0
    return {
        "svc": svc,
        "tag": tag,
        "p1": (float(x1), float(y1)),
        "p2": (float(x2), float(y2)),
        "axis": axis,
        "length": float(length),
        "w": float(w),
        "h": float(h),
        "zc": float(zc),
        "x0": float(x0),
        "x1": float(x1_hi),
        "y0": float(y0),
        "y1": float(y1_hi),
        "z0": float(zc - h / 2.0),
        "z1": float(zc + h / 2.0),
        "shape": shape,
    }


def build_mep_routes(crahs):
    """
    Construct clash-free, planar-separated, length-optimized under-floor plenum routes.

    Why under-floor plenum:
      Per A-602 Detail 4, ceiling soffit (+3050) minus deflector (25.4) minus standoff (460)
      equals +2564.6 mm < +2600 mm minimum clear height ("NO OVERHEAD PATHWAY ZONE IN THIS HALL").
      A-301 Note 3 & A-602 explicitly permit all three services in the 545 mm under-floor
      pathway zone (Z = -600 to -55 mm, maintaining >= 20 mm below the -35 mm panel underside).

    Non-crossing planar strategy for Tray vs Busway:
      - Busway enters at (0, 12110), drops south along West Trunk (X=1800), branches east
        in Hot Aisles CD (Y=10000) and AB (Y=4600).
      - Tray enters at (0, 12830), runs east along Row D (Y=12830) to East Trunk (X=20400),
        drops south, branches west along BC (Y=7750) and Row A (Y=3000).
      - Minimum Tray-Busway separation everywhere = 314.5 mm >= 300 mm (ANSI/TIA-942).
      - CHW runs in the lower plenum tier (Z = [-550.0, -381.7]), >160 mm vertically clear
        below Tray and Busway, entering at (0, 12470), dropping south at X=1200, and serving
        Row D (Y=12470), Rows B/C (Y=7550), and Row A + Perimeter CRAHs (Y=2000).
      - All segment junctions are flush face-to-face (0.0 mm solid overlap, 0.0 mm gap).
    """
    tray_segs = [
        make_segment("TRAY", "CT-ENTRY-D", (0.0, 12830.0), (20400.0 + TRAY_W / 2.0, 12830.0), TRAY_W, TRAY_H, TRAY_ZC),
        make_segment("TRAY", "CT-ETRUNK", (20400.0, 12830.0 - TRAY_W / 2.0), (20400.0, 3000.0 - TRAY_W / 2.0), TRAY_W, TRAY_H, TRAY_ZC),
        make_segment("TRAY", "CT-ROW-BC", (20400.0 - TRAY_W / 2.0, 7750.0), (2200.0, 7750.0), TRAY_W, TRAY_H, TRAY_ZC),
        make_segment("TRAY", "CT-ROW-A", (20400.0 - TRAY_W / 2.0, 3000.0), (2200.0, 3000.0), TRAY_W, TRAY_H, TRAY_ZC),
    ]
    tray_conns = [
        ("CT-ENTRY-D", "CT-ETRUNK"),
        ("CT-ETRUNK", "CT-ROW-BC"),
        ("CT-ETRUNK", "CT-ROW-A"),
    ]

    bus_segs = [
        make_segment("BUSWAY", "BW-ENTRY", (0.0, 12110.0), (1800.0 + BUSWAY_W / 2.0, 12110.0), BUSWAY_W, BUSWAY_H, BUSWAY_ZC),
        make_segment("BUSWAY", "BW-WTRUNK", (1800.0, 12110.0 - BUSWAY_W / 2.0), (1800.0, 4600.0 - BUSWAY_W / 2.0), BUSWAY_W, BUSWAY_H, BUSWAY_ZC),
        make_segment("BUSWAY", "BW-ROW-CD", (1800.0 + BUSWAY_W / 2.0, 10000.0), (19700.0, 10000.0), BUSWAY_W, BUSWAY_H, BUSWAY_ZC),
        make_segment("BUSWAY", "BW-ROW-AB", (1800.0 + BUSWAY_W / 2.0, 4600.0), (19700.0, 4600.0), BUSWAY_W, BUSWAY_H, BUSWAY_ZC),
    ]
    bus_conns = [
        ("BW-ENTRY", "BW-WTRUNK"),
        ("BW-WTRUNK", "BW-ROW-CD"),
        ("BW-WTRUNK", "BW-ROW-AB"),
    ]

    chw_segs = [
        make_segment("CHW", "CHW-ENTRY-D", (0.0, 12470.0), (19800.0, 12470.0), CHW_INSULATED_OD, CHW_INSULATED_OD, CHW_ZC, shape="circle"),
        make_segment("CHW", "CHW-WTRUNK", (1200.0, 12470.0 - CHW_R), (1200.0, 2000.0 - CHW_R), CHW_INSULATED_OD, CHW_INSULATED_OD, CHW_ZC, shape="circle"),
        make_segment("CHW", "CHW-ROW-BC", (1200.0 + CHW_R, 7550.0), (19200.0, 7550.0), CHW_INSULATED_OD, CHW_INSULATED_OD, CHW_ZC, shape="circle"),
        make_segment("CHW", "CHW-ROW-AP", (1200.0 + CHW_R, 2000.0), (24700.0, 2000.0), CHW_INSULATED_OD, CHW_INSULATED_OD, CHW_ZC, shape="circle"),
    ]
    chw_conns = [
        ("CHW-ENTRY-D", "CHW-WTRUNK"),
        ("CHW-WTRUNK", "CHW-ROW-BC"),
        ("CHW-WTRUNK", "CHW-ROW-AP"),
    ]

    # Busway floor-mounted support pedestals respecting E-101 1500 mm max spacing (NFPA 70 Art. 368)
    # Height: Z = [-600.0, -221.0] (1 mm clear below busway bottom -220.0), 40 x 40 mm square post
    supports = []
    sup_idx = 0
    max_span_overall = 0.0
    for seg in bus_segs:
        # Collect forbidden intervals along segment axis where CHW passes underneath
        forbidden = []
        for cs in chw_segs:
            if seg["axis"] == "X":
                if cs["y0"] <= seg["y1"] + 60.0 and cs["y1"] >= seg["y0"] - 60.0:
                    forbidden.append((cs["x0"] - 60.0, cs["x1"] + 60.0))
            else:
                if cs["x0"] <= seg["x1"] + 60.0 and cs["x1"] >= seg["x0"] - 60.0:
                    forbidden.append((cs["y0"] - 60.0, cs["y1"] + 60.0))

        s_lo = min(seg["p1"][0], seg["p2"][0]) if seg["axis"] == "X" else min(seg["p1"][1], seg["p2"][1])
        s_hi = max(seg["p1"][0], seg["p2"][0]) if seg["axis"] == "X" else max(seg["p1"][1], seg["p2"][1])
        # Start/end offsets inset 150 mm from segment ends, step <= 1400 mm
        p_start = s_lo + 150.0
        p_end = s_hi - 150.0
        n_spans = max(1, int(math.ceil((p_end - p_start) / 1400.0)))
        coords = [p_start + (p_end - p_start) * i / n_spans for i in range(n_spans + 1)]
        # Nudge any support point out of a CHW crossing zone while preserving <= 1500 mm span
        adjusted = []
        for c in coords:
            for f0, f1 in forbidden:
                if f0 <= c <= f1:
                    c = f0 - 80.0 if abs(c - f0) <= abs(f1 - c) else f1 + 80.0
            adjusted.append(c)
        # Check max span including ends
        all_pts = [s_lo] + adjusted + [s_hi]
        seg_max_span = max(all_pts[i + 1] - all_pts[i] for i in range(len(all_pts) - 1))
        max_span_overall = max(max_span_overall, seg_max_span)
        assert seg_max_span <= BUSWAY_MAX_SUPPORT_MM + 1e-6, f"Busway span {seg_max_span} > 1500 on {seg['tag']}"

        for c in adjusted:
            sup_idx += 1
            cx = c if seg["axis"] == "X" else seg["p1"][0]
            cy = seg["p1"][1] if seg["axis"] == "X" else c
            supports.append({
                "tag": f"BW-SUP-{sup_idx:02d}",
                "service": "Power",
                "segment": seg["tag"],
                "cx": float(cx),
                "cy": float(cy),
                "w": 40.0,
                "d": 40.0,
                "z0": STRUCTURAL_SLAB_Z,
                "z1": -221.0,
                "span_mm": float(seg_max_span),
            })

    # Service drops / taps / terminations (Additional Requirement 5)
    # All positioned cleanly inside under-floor plenum with >= 1 mm gap to all adjacent elements.
    terminations = []
    # 8 Tray drops (West & East sections of Rows A, B, C, D) -> Z = [-72.0, -37.0]
    tray_drop_defs = [
        ("CT-DROP-A-W", "Row A West", 6500.0, 3000.0),
        ("CT-DROP-A-E", "Row A East", 16000.0, 3000.0),
        ("CT-DROP-B-W", "Row B West", 6500.0, 7750.0),
        ("CT-DROP-B-E", "Row B East", 16000.0, 7750.0),
        ("CT-DROP-C-W", "Row C West", 9000.0, 7750.0),
        ("CT-DROP-C-E", "Row C East", 17500.0, 7750.0),
        ("CT-DROP-D-W", "Row D West", 6500.0, 12830.0),
        ("CT-DROP-D-E", "Row D East", 16000.0, 12830.0),
    ]
    for tag, target, cx, cy in tray_drop_defs:
        terminations.append({
            "tag": tag,
            "service": "Telecom",
            "obj_type": "TrayDrop",
            "target": target,
            "cx": cx,
            "cy": cy,
            "w": 150.0,
            "d": 150.0,
            "z0": -72.0,
            "z1": -37.0,
        })

    # 8 Busway tap-off boxes (West & East sections of Rows A, B, C, D) -> Z = [-72.0, -37.0]
    bus_tap_defs = [
        ("BW-TAP-A-W", "Row A West", 6500.0, 4600.0),
        ("BW-TAP-A-E", "Row A East", 16000.0, 4600.0),
        ("BW-TAP-B-W", "Row B West", 9000.0, 4600.0),
        ("BW-TAP-B-E", "Row B East", 17500.0, 4600.0),
        ("BW-TAP-C-W", "Row C West", 6500.0, 10000.0),
        ("BW-TAP-C-E", "Row C East", 16000.0, 10000.0),
        ("BW-TAP-D-W", "Row D West", 9000.0, 10000.0),
        ("BW-TAP-D-E", "Row D East", 17500.0, 10000.0),
    ]
    for tag, target, cx, cy in bus_tap_defs:
        terminations.append({
            "tag": tag,
            "service": "Power",
            "obj_type": "BuswayTap",
            "target": target,
            "cx": cx,
            "cy": cy,
            "w": 120.0,
            "d": 120.0,
            "z0": -72.0,
            "z1": -37.0,
        })

    # 16 CHW termination valve stubs (one nearest each of the 16 CRAHs) -> Z = [-380.0, -240.0]
    # Note: strictly above CHW pipe (-381.7) and below Busway (-220) / Tray (-200).
    for c in crahs:
        cx_c = (c["x0"] + c["x1"]) / 2.0
        cy_c = (c["y0"] + c["y1"]) / 2.0
        # Project onto nearest CHW horizontal segment
        best_pt = None
        best_d = 1e18
        for seg in chw_segs:
            if seg["axis"] == "X":
                px = min(max(cx_c, seg["x0"] + 100.0), seg["x1"] - 100.0)
                py = seg["p1"][1]
            else:
                px = seg["p1"][0]
                py = min(max(cy_c, seg["y0"] + 100.0), seg["y1"] - 100.0)
            d = math.hypot(cx_c - px, cy_c - py)
            if d < best_d:
                best_d = d
                best_pt = (px, py)
        # Deduplicate X slightly if two CRAHs project onto the same X along the same header
        tx, ty = best_pt
        for existing in terminations:
            if existing["obj_type"] == "CHWTermination":
                if abs(existing["cx"] - tx) < 120.0 and abs(existing["cy"] - ty) < 120.0:
                    tx += 150.0
        terminations.append({
            "tag": f"CHW-TERM-{c['tag']}",
            "service": "ChilledWater",
            "obj_type": "CHWTermination",
            "target": c["tag"],
            "cx": float(tx),
            "cy": float(ty),
            "w": 100.0,
            "d": 100.0,
            "z0": -380.0,
            "z1": -240.0,
        })

    return tray_segs, bus_segs, chw_segs, tray_conns, bus_conns, chw_conns, supports, terminations, max_span_overall


# ==============================================================================
# 4. DIAGNOSTIC METRICS COMPUTATION
# ==============================================================================

def box_axis_sep(a, b):
    dx = max(0.0, max(a["x0"] - b["x1"], b["x0"] - a["x1"]))
    dy = max(0.0, max(a["y0"] - b["y1"], b["y0"] - a["y1"]))
    dz = max(0.0, max(a["z0"] - b["z1"], b["z0"] - a["z1"]))
    return dx, dy, dz


def seg_pt_dist_2d(seg, x, y):
    x1, y1 = seg["p1"]
    x2, y2 = seg["p2"]
    cx = min(max(x, min(x1, x2)), max(x1, x2))
    cy = min(max(y, min(y1, y2)), max(y1, y2))
    return math.hypot(x - cx, y - cy)


def compute_diagnostics(tray_segs, bus_segs, chw_segs, sprinklers, crahs, pdus):
    # Tray-Busway minimum separation on any axis (max(dx, dy, dz) per pair)
    tb_min_global = 1e9
    tray_min_sep = {s["tag"]: 1e9 for s in tray_segs}
    bus_min_sep = {s["tag"]: 1e9 for s in bus_segs}
    for ts in tray_segs:
        for bs in bus_segs:
            dx, dy, dz = box_axis_sep(ts, bs)
            sep = max(dx, dy, dz)
            tb_min_global = min(tb_min_global, sep)
            tray_min_sep[ts["tag"]] = min(tray_min_sep[ts["tag"]], sep)
            bus_min_sep[bs["tag"]] = min(bus_min_sep[bs["tag"]], sep)

    # Sprinkler vertical clearances to each service
    sprinkler_clearances = {}
    tray_top = max(s["z1"] for s in tray_segs)
    bus_top = max(s["z1"] for s in bus_segs)
    chw_top = max(s["z1"] for s in chw_segs)
    for sp in sprinklers:
        dz_tray = sp["deflector_z"] - tray_top
        dz_bus = sp["deflector_z"] - bus_top
        dz_chw = sp["deflector_z"] - chw_top
        sprinkler_clearances[sp["tag"]] = {
            "tray": float(dz_tray),
            "busway": float(dz_bus),
            "chw": float(dz_chw),
            "min": float(min(dz_tray, dz_bus, dz_chw)),
        }

    # PDU vertical & 2D clearance to CHW
    pdu_clearances = {}
    for p in pdus:
        px = p["x0"] + p["w"] / 2.0
        py = p["y0"] + p["d"] / 2.0
        d2 = min(seg_pt_dist_2d(s, px, py) for s in chw_segs)
        # Vertical clearance from top of PDU (+1959) to CHW top (-381.7) -> pipe is 2340.7 mm below PDU top
        # and completely outside the [1959, 3759] dedicated space above the PDU.
        vert_diff = p["h"] - chw_top
        pdu_clearances[p["tag"]] = {
            "vertical_below_pdu_top_mm": float(vert_diff),
            "nearest_chw_2d_mm": float(d2),
            "chw_in_dedicated_space": False,
        }

    # CRAH reach to CHW
    crah_reach = {}
    for c in crahs:
        cx = (c["x0"] + c["x1"]) / 2.0
        cy = (c["y0"] + c["y1"]) / 2.0
        d2 = min(seg_pt_dist_2d(s, cx, cy) for s in chw_segs)
        d3 = math.hypot(d2, abs(CHW_ZC - 0.0))
        crah_reach[c["tag"]] = {"d2d": float(d2), "d3d": float(d3)}

    return tb_min_global, tray_min_sep, bus_min_sep, sprinkler_clearances, pdu_clearances, crah_reach


# ==============================================================================
# 5. IFC4 MODEL CONSTRUCTION (DETERMINISTIC, MM UNITS, METRE MATRICES, 2D PROFILES)
# ==============================================================================

def make_placement_matrix(cx_mm, cy_mm, z0_mm, rot_deg=0.0):
    """Return 4x4 homogeneous transform with translations in METRES (for ifcopenshell is_si=True)."""
    rad = math.radians(rot_deg)
    c, s = math.cos(rad), math.sin(rad)
    m = np.eye(4, dtype=float)
    m[0, 0] = c
    m[0, 1] = -s
    m[1, 0] = s
    m[1, 1] = c
    m[0, 3] = cx_mm / 1000.0
    m[1, 3] = cy_mm / 1000.0
    m[2, 3] = z0_mm / 1000.0
    return m


def make_rect_extrusion(model, body_ctx, w_mm, d_mm, h_mm):
    """Create centered 2D rectangular profile extruded along +Z by h_mm."""
    hw, hd = w_mm / 2.0, d_mm / 2.0
    pts = [
        model.createIfcCartesianPoint((float(x), float(y)))
        for x, y in [(-hw, -hd), (hw, -hd), (hw, hd), (-hw, hd), (-hw, -hd)]
    ]
    poly = model.createIfcPolyline(pts)
    profile = model.createIfcArbitraryClosedProfileDef("AREA", None, poly)
    pos = model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((0.0, 0.0, 0.0)))
    ext_dir = model.createIfcDirection((0.0, 0.0, 1.0))
    solid = model.createIfcExtrudedAreaSolid(profile, pos, ext_dir, float(h_mm))
    return model.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", [solid])


def make_poly_extrusion(model, body_ctx, poly_pts_mm, h_mm):
    """Create 2D arbitrary closed polygon extruded along +Z by h_mm."""
    closed = list(poly_pts_mm) + [poly_pts_mm[0]]
    pts = [model.createIfcCartesianPoint((float(x), float(y))) for x, y in closed]
    poly = model.createIfcPolyline(pts)
    profile = model.createIfcArbitraryClosedProfileDef("AREA", None, poly)
    pos = model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((0.0, 0.0, 0.0)))
    ext_dir = model.createIfcDirection((0.0, 0.0, 1.0))
    solid = model.createIfcExtrudedAreaSolid(profile, pos, ext_dir, float(h_mm))
    return model.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", [solid])


def make_cylinder_extrusion(model, body_ctx, radius_mm, length_mm):
    """Create 2D circular profile extruded along +Z by length_mm."""
    pos2d = model.createIfcAxis2Placement2D(model.createIfcCartesianPoint((0.0, 0.0)))
    profile = model.createIfcCircleProfileDef("AREA", None, pos2d, float(radius_mm))
    pos3d = model.createIfcAxis2Placement3D(model.createIfcCartesianPoint((0.0, 0.0, 0.0)))
    ext_dir = model.createIfcDirection((0.0, 0.0, 1.0))
    solid = model.createIfcExtrudedAreaSolid(profile, pos3d, ext_dir, float(length_mm))
    return model.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", [solid])


def make_pipe_matrix(seg):
    """Placement matrix orienting local +Z along segment axis (X or Y), origin at start centerline."""
    m = np.eye(4, dtype=float)
    if seg["axis"] == "X":
        # Local +Z -> World +X, Local +X -> World +Y, Local +Y -> World +Z
        m[:3, 0] = [0.0, 1.0, 0.0]
        m[:3, 1] = [0.0, 0.0, 1.0]
        m[:3, 2] = [1.0, 0.0, 0.0]
        m[:3, 3] = [seg["x0"] / 1000.0, seg["p1"][1] / 1000.0, seg["zc"] / 1000.0]
    else:
        # Local +Z -> World +Y, Local +X -> World -X, Local +Y -> World +Z
        m[:3, 0] = [-1.0, 0.0, 0.0]
        m[:3, 1] = [0.0, 0.0, 1.0]
        m[:3, 2] = [0.0, 1.0, 0.0]
        m[:3, 3] = [seg["p1"][0] / 1000.0, seg["y0"] / 1000.0, seg["zc"] / 1000.0]
    return m


def add_pset(model, product, name, props):
    pset = ifcopenshell.api.run("pset.add_pset", model, product=product, name=name)
    ifcopenshell.api.run("pset.edit_pset", model, pset=pset, properties=props)


def build_ifc(out_ifc_path):
    # Deterministic GUID generator
    ns = uuid.UUID("7f3c8e10-4b2a-4c9d-9a05-d10000000005")
    guid_counter = [0]
    orig_guid_new = ifcopenshell.guid.new

    def deterministic_guid():
        guid_counter[0] += 1
        return ifcopenshell.guid.compress(uuid.uuid5(ns, f"dcm-seed005-{guid_counter[0]}").hex)

    ifcopenshell.guid.new = deterministic_guid
    try:
        model = ifcopenshell.api.run("project.create_file", version="IFC4")
        model.header.file_name.time_stamp = "2026-07-27T00:00:00"
        model.header.file_name.name = os.path.basename(out_ifc_path)
        model.header.file_name.author = ("MEP Coordinator",)
        model.header.file_name.organization = ("Meridian Digital Infrastructure",)

        project = ifcopenshell.api.run(
            "root.create_entity", model, ifc_class="IfcProject", name="Meridian Data Center"
        )
        project.Description = "Phase 1 - Data Hall 1 (MDC-2026-014, hall_seed005_d100)"
        ifcopenshell.api.run("unit.assign_unit", model, length={"is_metric": True, "raw": "MILLIMETRES"})

        model_ctx = ifcopenshell.api.run("context.add_context", model, context_type="Model")
        body_ctx = ifcopenshell.api.run(
            "context.add_context",
            model,
            context_type="Model",
            context_identifier="Body",
            target_view="MODEL_VIEW",
            parent=model_ctx,
        )
        footprint_ctx = ifcopenshell.api.run(
            "context.add_context",
            model,
            context_type="Plan",
            context_identifier="FootPrint",
            target_view="PLAN_VIEW",
            parent=model_ctx,
        )

        site = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcSite", name="Meridian Site")
        building = ifcopenshell.api.run("root.create_entity", model, ifc_class="IfcBuilding", name="Phase 1")
        storey = ifcopenshell.api.run(
            "root.create_entity", model, ifc_class="IfcBuildingStorey", name="Data Hall 1"
        )
        storey.Elevation = 0.0
        space = ifcopenshell.api.run(
            "root.create_entity",
            model,
            ifc_class="IfcSpace",
            predefined_type="INTERNAL",
            name="Data Hall 1",
        )
        space.LongName = "Data Hall 1"

        ifcopenshell.api.run("aggregate.assign_object", model, relating_object=project, products=[site])
        ifcopenshell.api.run("aggregate.assign_object", model, relating_object=site, products=[building])
        ifcopenshell.api.run("aggregate.assign_object", model, relating_object=building, products=[storey])
        ifcopenshell.api.run("aggregate.assign_object", model, relating_object=storey, products=[space])

        # 2D FootPrint representation on IfcSpace (non-solid so it never falsely clashes)
        fp_closed = list(ROOM_POLYGON_MM) + [ROOM_POLYGON_MM[0]]
        fp_pts = [model.createIfcCartesianPoint((float(x), float(y))) for x, y in fp_closed]
        fp_poly = model.createIfcPolyline(fp_pts)
        fp_rep = model.createIfcShapeRepresentation(footprint_ctx, "FootPrint", "Curve2D", [fp_poly])
        ifcopenshell.api.run("geometry.assign_representation", model, product=space, representation=fp_rep)
        ifcopenshell.api.run(
            "geometry.edit_object_placement", model, product=space, matrix=make_placement_matrix(0.0, 0.0, 0.0)
        )

        # Build background & MEP data
        racks, crahs, row_bounds, sprinklers = build_background_data()
        (
            tray_segs,
            bus_segs,
            chw_segs,
            tray_conns,
            bus_conns,
            chw_conns,
            supports,
            terminations,
            max_bus_span,
        ) = build_mep_routes(crahs)
        (
            tb_min_global,
            tray_min_sep,
            bus_min_sep,
            sprinkler_clearances,
            pdu_clearances,
            crah_reach,
        ) = compute_diagnostics(tray_segs, bus_segs, chw_segs, sprinklers, crahs, PDUS_DEF)

        # Hall metadata & routing summary Psets on IfcSpace
        add_pset(
            model,
            space,
            "Pset_DCM_Hall",
            {
                "ProjectNumber": "MDC-2026-014",
                "HallName": "Data Hall 1",
                "RoomWidthMm": ROOM_WIDTH_MM,
                "RoomDepthMm": ROOM_DEPTH_MM,
                "CutoutWidthMm": CUTOUT_WIDTH_MM,
                "CutoutDepthMm": CUTOUT_DEPTH_MM,
                "FloorAreaM2": 577.44,
                "CeilingSoffitMm": CEILING_SOFFIT_Z,
                "MinClearHeightMm": MIN_CLEAR_HEIGHT_Z,
                "SprinklerDeflectorMm": CEILING_DEFLECTOR_Z,
                "SprinklerStandoffMm": SPRINKLER_STANDOFF_MM,
                "AccessFloorThicknessMm": ACCESS_FLOOR_THK,
                "PlenumDepthMm": abs(STRUCTURAL_SLAB_Z),
                "UnderFloorPathwayZoneMm": abs(STRUCTURAL_SLAB_Z) - ACCESS_FLOOR_THK - PLENUM_CLEAR_UNDER_PANEL,
                "TilePitchMm": TILE_PITCH_MM,
                "StructuralGridPitchMm": STRUCT_GRID_PITCH_MM,
                "StructuralGridOffsetMm": STRUCT_GRID_OFFSET_MM,
            },
        )

        tray_len = sum(s["length"] for s in tray_segs)
        bus_len = sum(s["length"] for s in bus_segs)
        chw_len = sum(s["length"] for s in chw_segs)
        add_pset(
            model,
            space,
            "Pset_DCM_RoutingSummary",
            {
                "TrayUnderFloorLengthMm": float(tray_len),
                "TrayOverheadLengthMm": 0.0,
                "TrayTotalLengthMm": float(tray_len),
                "BuswayUnderFloorLengthMm": float(bus_len),
                "BuswayOverheadLengthMm": 0.0,
                "BuswayTotalLengthMm": float(bus_len),
                "CHWUnderFloorLengthMm": float(chw_len),
                "CHWOverheadLengthMm": 0.0,
                "CHWTotalLengthMm": float(chw_len),
                "TotalRouteLengthMm": float(tray_len + bus_len + chw_len),
                "MinTrayBuswaySeparationMm": float(tb_min_global),
                "MaxBuswaySupportSpanMm": float(max_bus_span),
                "BuswaySupportCount": len(supports),
                "DropTerminationCount": len(terminations),
            },
        )

        contained_products = []

        # --- Access Floor Slab (35 mm panel, Z = -35..0) ---
        slab = ifcopenshell.api.run(
            "root.create_entity", model, ifc_class="IfcSlab", predefined_type="FLOOR", name="ACCESS-FLOOR"
        )
        slab.ObjectType = "AccessFloor"
        slab_rep = make_poly_extrusion(model, body_ctx, ROOM_POLYGON_MM, ACCESS_FLOOR_THK)
        ifcopenshell.api.run("geometry.assign_representation", model, product=slab, representation=slab_rep)
        ifcopenshell.api.run(
            "geometry.edit_object_placement",
            model,
            product=slab,
            matrix=make_placement_matrix(0.0, 0.0, -ACCESS_FLOOR_THK),
        )
        add_pset(
            model,
            slab,
            "Pset_DCM_AccessFloor",
            {
                "ThicknessMm": ACCESS_FLOOR_THK,
                "PlenumDepthMm": abs(STRUCTURAL_SLAB_Z),
                "ClearPlenumMm": abs(STRUCTURAL_SLAB_Z) - ACCESS_FLOOR_THK,
                "TilePitchMm": TILE_PITCH_MM,
                "TopElevationMm": FINISHED_FLOOR_Z,
                "BottomElevationMm": -ACCESS_FLOOR_THK,
            },
        )
        contained_products.append(slab)

        # --- 8 Structural Columns (600 x 600 x 3050 mm) ---
        for tag, gx_lbl, gy_lbl, cx, cy in STRUCT_COLS:
            col = ifcopenshell.api.run(
                "root.create_entity", model, ifc_class="IfcColumn", predefined_type="COLUMN", name=tag
            )
            col.ObjectType = "StructuralColumn"
            col.Tag = tag
            col_rep = make_rect_extrusion(model, body_ctx, COL_WIDTH_MM, COL_DEPTH_MM, COL_HEIGHT_MM)
            ifcopenshell.api.run("geometry.assign_representation", model, product=col, representation=col_rep)
            ifcopenshell.api.run(
                "geometry.edit_object_placement", model, product=col, matrix=make_placement_matrix(cx, cy, 0.0)
            )
            add_pset(
                model,
                col,
                "Pset_DCM_Column",
                {
                    "Tag": tag,
                    "GridX": gx_lbl,
                    "GridY": gy_lbl,
                    "CenterXMm": cx,
                    "CenterYMm": cy,
                    "WidthMm": COL_WIDTH_MM,
                    "DepthMm": COL_DEPTH_MM,
                    "HeightMm": COL_HEIGHT_MM,
                },
            )
            contained_products.append(col)

        # --- 94 Server Cabinets (IfcFurniture / USERDEFINED / "Rack") ---
        for r in racks:
            ent = ifcopenshell.api.run(
                "root.create_entity",
                model,
                ifc_class="IfcFurniture",
                predefined_type="USERDEFINED",
                name=r["tag"],
            )
            ent.ObjectType = "Rack"
            ent.Tag = r["tag"]
            rack_rep = make_rect_extrusion(model, body_ctx, r["w"], r["d"], r["h"])
            ifcopenshell.api.run("geometry.assign_representation", model, product=ent, representation=rack_rep)
            cx = (r["x0"] + r["x1"]) / 2.0
            cy = (r["y0"] + r["y1"]) / 2.0
            rot = 0.0 if r["facing"] == "NORTH" else 180.0
            ifcopenshell.api.run(
                "geometry.edit_object_placement",
                model,
                product=ent,
                matrix=make_placement_matrix(cx, cy, 0.0, rot),
            )
            add_pset(
                model,
                ent,
                "Pset_DCM_Rack",
                {
                    "Tag": r["tag"],
                    "Row": r["row"],
                    "CabinetType": r["cab_type"],
                    "TileAddress": r["tile"],
                    "WidthMm": r["w"],
                    "DepthMm": r["d"],
                    "HeightMm": r["h"],
                    "RU": CABINET_RU,
                    "PowerKW": CABINET_KW,
                    "LoadKg": CABINET_LOAD_KG,
                    "Facing": r["facing"],
                },
            )
            contained_products.append(ent)

        # --- 16 CRAH Units (4 Perimeter + 12 In-Row) ---
        for c in crahs:
            ent = ifcopenshell.api.run(
                "root.create_entity",
                model,
                ifc_class="IfcUnitaryEquipment",
                predefined_type="AIRHANDLER",
                name=c["tag"],
            )
            ent.ObjectType = "CRAH"
            ent.Tag = c["tag"]
            crah_rep = make_rect_extrusion(model, body_ctx, c["w"], c["d"], c["h"])
            ifcopenshell.api.run("geometry.assign_representation", model, product=ent, representation=crah_rep)
            cx = (c["x0"] + c["x1"]) / 2.0
            cy = (c["y0"] + c["y1"]) / 2.0
            rot = 0.0 if c["facing"] == "NORTH" else 180.0
            ifcopenshell.api.run(
                "geometry.edit_object_placement",
                model,
                product=ent,
                matrix=make_placement_matrix(cx, cy, 0.0, rot),
            )
            reach = crah_reach[c["tag"]]
            add_pset(
                model,
                ent,
                "Pset_DCM_CRAH",
                {
                    "Tag": c["tag"],
                    "Placement": c["placement"],
                    "Row": c["row"],
                    "TileAddress": c["tile"],
                    "WidthMm": c["w"],
                    "DepthMm": c["d"],
                    "HeightMm": c["h"],
                    "CapacityKW": c["capacity_kw"],
                    "AirflowM3H": c["airflow_m3h"],
                    "Facing": c["facing"],
                    "Service": c["service"],
                    "NearestCHWDistance2DMm": reach["d2d"],
                    "NearestCHWDistance3DMm": reach["d3d"],
                },
            )
            contained_products.append(ent)

        # --- 4 Power Distribution Units (IfcElectricDistributionBoard / USERDEFINED / "PDU") ---
        for p in PDUS_DEF:
            ent = ifcopenshell.api.run(
                "root.create_entity",
                model,
                ifc_class="IfcElectricDistributionBoard",
                predefined_type="USERDEFINED",
                name=p["tag"],
            )
            ent.ObjectType = "PDU"
            ent.Tag = p["tag"]
            pdu_rep = make_rect_extrusion(model, body_ctx, p["w"], p["d"], p["h"])
            ifcopenshell.api.run("geometry.assign_representation", model, product=ent, representation=pdu_rep)
            cx = p["x0"] + p["w"] / 2.0
            cy = p["y0"] + p["d"] / 2.0
            rot = 0.0 if p["facing"] == "NORTH" else 180.0
            ifcopenshell.api.run(
                "geometry.edit_object_placement",
                model,
                product=ent,
                matrix=make_placement_matrix(cx, cy, 0.0, rot),
            )
            pc = pdu_clearances[p["tag"]]
            add_pset(
                model,
                ent,
                "Pset_DCM_PDU",
                {
                    "Tag": p["tag"],
                    "ServesRow": p["row"],
                    "TileAddress": p["tile"],
                    "WidthMm": p["w"],
                    "DepthMm": p["d"],
                    "HeightMm": p["h"],
                    "RatingKVA": 225.0,
                    "Facing": p["facing"],
                    "WorkingSpaceMm": 900.0,
                    "DedicatedSpaceHeightMm": PDU_DEDICATED_SPACE_MM,
                    "NearestCHWVerticalClearanceMm": pc["vertical_below_pdu_top_mm"],
                    "NearestCHWDistance2DMm": pc["nearest_chw_2d_mm"],
                    "CHWInDedicatedSpace": pc["chw_in_dedicated_space"],
                },
            )
            contained_products.append(ent)

        # --- Cold-Aisle Containment CAC-BC (4 Roof Panels + 4 End Doors) ---
        for tag, x0, x1 in CAC_ROOF_PANELS:
            ent = ifcopenshell.api.run(
                "root.create_entity",
                model,
                ifc_class="IfcCovering",
                predefined_type="USERDEFINED",
                name=tag,
            )
            ent.ObjectType = "ContainmentRoof"
            ent.Tag = tag
            rep = make_rect_extrusion(model, body_ctx, x1 - x0, CAC_ROOF_WIDTH, CAC_ROOF_THK)
            ifcopenshell.api.run("geometry.assign_representation", model, product=ent, representation=rep)
            ifcopenshell.api.run(
                "geometry.edit_object_placement",
                model,
                product=ent,
                matrix=make_placement_matrix((x0 + x1) / 2.0, CAC_YC, CAC_ROOF_Z0),
            )
            add_pset(
                model,
                ent,
                "Pset_DCM_Containment",
                {
                    "ContainmentTag": "CAC-BC",
                    "ContainsRows": "B/C",
                    "ComponentRole": "RoofPanel",
                    "LengthMm": x1 - x0,
                    "RoofWidthMm": CAC_ROOF_WIDTH,
                    "RoofThicknessMm": CAC_ROOF_THK,
                    "RoofUndersideMm": CAC_ROOF_Z0,
                },
            )
            contained_products.append(ent)

        for tag, x0, x1 in CAC_END_DOORS:
            ent = ifcopenshell.api.run(
                "root.create_entity",
                model,
                ifc_class="IfcDoor",
                predefined_type="DOOR",
                name=tag,
            )
            ent.ObjectType = "ContainmentDoor"
            ent.Tag = tag
            ent.OverallHeight = CAC_DOOR_H
            ent.OverallWidth = CAC_ROOF_WIDTH
            door_rep = make_rect_extrusion(model, body_ctx, CAC_DOOR_THK, CAC_ROOF_WIDTH, CAC_DOOR_H)
            ifcopenshell.api.run("geometry.assign_representation", model, product=ent, representation=door_rep)
            ifcopenshell.api.run(
                "geometry.edit_object_placement",
                model,
                product=ent,
                matrix=make_placement_matrix((x0 + x1) / 2.0, CAC_YC, 0.0),
            )
            add_pset(
                model,
                ent,
                "Pset_DCM_Containment",
                {
                    "ContainmentTag": "CAC-BC",
                    "ContainsRows": "B/C",
                    "ComponentRole": "EndDoor",
                    "DoorThicknessMm": CAC_DOOR_THK,
                    "DoorWidthMm": CAC_ROOF_WIDTH,
                    "DoorHeightMm": CAC_DOOR_H,
                },
            )
            contained_products.append(ent)

        # --- 104 Sprinkler Heads (94 Ceiling + 10 In-Aisle) ---
        for sp in sprinklers:
            ent = ifcopenshell.api.run(
                "root.create_entity",
                model,
                ifc_class="IfcFireSuppressionTerminal",
                predefined_type="SPRINKLER",
                name=sp["tag"],
            )
            ent.ObjectType = "PendentSprinkler"
            ent.Tag = sp["tag"]
            h_spr = SPRINKLER_DEFLECTOR_DROP if sp["kind"] == "Ceiling" else (CAC_ROOF_Z0 - IN_AISLE_DEFLECTOR_Z)
            rep = make_cylinder_extrusion(model, body_ctx, SPRINKLER_RADIUS_MM, h_spr)
            ifcopenshell.api.run("geometry.assign_representation", model, product=ent, representation=rep)
            ifcopenshell.api.run(
                "geometry.edit_object_placement",
                model,
                product=ent,
                matrix=make_placement_matrix(sp["x"], sp["y"], sp["z0"]),
            )
            clr = sprinkler_clearances[sp["tag"]]
            add_pset(
                model,
                ent,
                "Pset_DCM_Sprinkler",
                {
                    "Tag": sp["tag"],
                    "LocationType": sp["kind"],
                    "DeflectorElevationMm": sp["deflector_z"],
                    "StandoffClearMm": SPRINKLER_STANDOFF_MM,
                    "ClearanceToTrayMm": clr["tray"],
                    "ClearanceToBuswayMm": clr["busway"],
                    "ClearanceToCHWMm": clr["chw"],
                    "MinServiceClearanceMm": clr["min"],
                },
            )
            contained_products.append(ent)

        # --- MEP Systems ---
        sys_tray = ifcopenshell.api.run(
            "system.add_system", model, ifc_class="IfcDistributionSystem"
        )
        sys_tray.Name = "Telecom Cable Tray"
        sys_tray.PredefinedType = "DATA"

        sys_bus = ifcopenshell.api.run(
            "system.add_system", model, ifc_class="IfcDistributionSystem"
        )
        sys_bus.Name = "Power Busway"
        sys_bus.PredefinedType = "ELECTRICAL"

        sys_chw = ifcopenshell.api.run(
            "system.add_system", model, ifc_class="IfcDistributionSystem"
        )
        sys_chw.Name = "Chilled Water"
        sys_chw.PredefinedType = "CHILLEDWATER"

        seg_entities = {}

        # --- Telecom Cable Tray Segments ---
        tray_ents = []
        for s in tray_segs:
            ent = ifcopenshell.api.run(
                "root.create_entity",
                model,
                ifc_class="IfcCableCarrierSegment",
                predefined_type="CABLELADDERSEGMENT",
                name=s["tag"],
            )
            ent.ObjectType = "TelecomCableTray"
            ent.Tag = s["tag"]
            dx = s["x1"] - s["x0"]
            dy = s["y1"] - s["y0"]
            rep = make_rect_extrusion(model, body_ctx, dx, dy, s["h"])
            ifcopenshell.api.run("geometry.assign_representation", model, product=ent, representation=rep)
            ifcopenshell.api.run(
                "geometry.edit_object_placement",
                model,
                product=ent,
                matrix=make_placement_matrix((s["x0"] + s["x1"]) / 2.0, (s["y0"] + s["y1"]) / 2.0, s["z0"]),
            )
            add_pset(
                model,
                ent,
                "Pset_DCM_Pathway",
                {
                    "Tag": s["tag"],
                    "PathwayType": "CT-1",
                    "Service": "Telecom",
                    "Zone": "UnderFloorPlenum",
                    "ElevationBand": "BelowFinishedFloor",
                    "Axis": s["axis"],
                    "CenterlineLengthMm": s["length"],
                    "WidthMm": TRAY_W,
                    "HeightMm": TRAY_H,
                    "ElevationBottomMm": s["z0"],
                    "ElevationCenterMm": s["zc"],
                    "ElevationTopMm": s["z1"],
                    "ClearBelowFloorPanelMm": -ACCESS_FLOOR_THK - s["z1"],
                    "MinSeparationToBuswayMm": tray_min_sep[s["tag"]],
                },
            )
            seg_entities[s["tag"]] = ent
            tray_ents.append(ent)
            contained_products.append(ent)
        ifcopenshell.api.run("system.assign_system", model, products=tray_ents, system=sys_tray)

        # --- Power Busway Segments ---
        bus_ents = []
        for s in bus_segs:
            ent = ifcopenshell.api.run(
                "root.create_entity",
                model,
                ifc_class="IfcCableCarrierSegment",
                predefined_type="USERDEFINED",
                name=s["tag"],
            )
            ent.ObjectType = "Busway"
            ent.Tag = s["tag"]
            dx = s["x1"] - s["x0"]
            dy = s["y1"] - s["y0"]
            rep = make_rect_extrusion(model, body_ctx, dx, dy, s["h"])
            ifcopenshell.api.run("geometry.assign_representation", model, product=ent, representation=rep)
            ifcopenshell.api.run(
                "geometry.edit_object_placement",
                model,
                product=ent,
                matrix=make_placement_matrix((s["x0"] + s["x1"]) / 2.0, (s["y0"] + s["y1"]) / 2.0, s["z0"]),
            )
            add_pset(
                model,
                ent,
                "Pset_DCM_Pathway",
                {
                    "Tag": s["tag"],
                    "PathwayType": "BW-1",
                    "Service": "Power",
                    "Zone": "UnderFloorPlenum",
                    "ElevationBand": "BelowFinishedFloor",
                    "Axis": s["axis"],
                    "CenterlineLengthMm": s["length"],
                    "WidthMm": BUSWAY_W,
                    "HeightMm": BUSWAY_H,
                    "ElevationBottomMm": s["z0"],
                    "ElevationCenterMm": s["zc"],
                    "ElevationTopMm": s["z1"],
                    "ClearBelowFloorPanelMm": -ACCESS_FLOOR_THK - s["z1"],
                    "MaxSupportSpacingMm": BUSWAY_MAX_SUPPORT_MM,
                    "MaxUnsupportedSpanMm": max_bus_span,
                    "MinSeparationToTrayMm": bus_min_sep[s["tag"]],
                },
            )
            seg_entities[s["tag"]] = ent
            bus_ents.append(ent)
            contained_products.append(ent)
        ifcopenshell.api.run("system.assign_system", model, products=bus_ents, system=sys_bus)

        # --- Chilled-Water Pipe Segments (OD 168.3 mm including ASTM C585 jacketed insulation) ---
        chw_ents = []
        for s in chw_segs:
            ent = ifcopenshell.api.run(
                "root.create_entity",
                model,
                ifc_class="IfcPipeSegment",
                predefined_type="RIGIDSEGMENT",
                name=s["tag"],
            )
            ent.ObjectType = "ChilledWaterPipe"
            ent.Tag = s["tag"]
            rep = make_cylinder_extrusion(model, body_ctx, CHW_R, s["length"])
            ifcopenshell.api.run("geometry.assign_representation", model, product=ent, representation=rep)
            ifcopenshell.api.run(
                "geometry.edit_object_placement",
                model,
                product=ent,
                matrix=make_pipe_matrix(s),
            )
            add_pset(
                model,
                ent,
                "Pset_DCM_Pathway",
                {
                    "Tag": s["tag"],
                    "PathwayType": "CHW-1",
                    "Service": "ChilledWater",
                    "Zone": "UnderFloorPlenum",
                    "ElevationBand": "BelowFinishedFloor",
                    "Axis": s["axis"],
                    "CenterlineLengthMm": s["length"],
                    "NominalDiameter": "DN100",
                    "BareODMm": CHW_BARE_OD,
                    "InsulationThicknessMm": CHW_INSUL_THK,
                    "InsulatedODMm": CHW_INSULATED_OD,
                    "ElevationBottomMm": s["z0"],
                    "ElevationCenterMm": s["zc"],
                    "ElevationTopMm": s["z1"],
                },
            )
            seg_entities[s["tag"]] = ent
            chw_ents.append(ent)
            contained_products.append(ent)
        ifcopenshell.api.run("system.assign_system", model, products=chw_ents, system=sys_chw)

        # Explicit topological segment-to-segment connectivity relationships
        for idx, (a_tag, b_tag) in enumerate(tray_conns + bus_conns + chw_conns, 1):
            model.createIfcRelConnectsElements(
                GlobalId=ifcopenshell.guid.new(),
                Name=f"CONN-{idx:02d}",
                RelatingElement=seg_entities[a_tag],
                RelatedElement=seg_entities[b_tag],
            )

        # --- Busway Support Pedestals (E-101 <= 1500 mm spacing) ---
        for sup in supports:
            ent = ifcopenshell.api.run(
                "root.create_entity",
                model,
                ifc_class="IfcBuildingElementProxy",
                predefined_type="USERDEFINED",
                name=sup["tag"],
            )
            ent.ObjectType = "BuswaySupport"
            ent.Tag = sup["tag"]
            sup_rep = make_rect_extrusion(model, body_ctx, 40.0, 40.0, abs(STRUCTURAL_SLAB_Z) - 221.0)
            ifcopenshell.api.run("geometry.assign_representation", model, product=ent, representation=sup_rep)
            ifcopenshell.api.run(
                "geometry.edit_object_placement",
                model,
                product=ent,
                matrix=make_placement_matrix(sup["cx"], sup["cy"], sup["z0"]),
            )
            add_pset(
                model,
                ent,
                "Pset_DCM_Support",
                {
                    "Service": sup["service"],
                    "SupportedSegment": sup["segment"],
                    "MaxSpacingMm": BUSWAY_MAX_SUPPORT_MM,
                    "ActualMaxSpanMm": sup["span_mm"],
                },
            )
            contained_products.append(ent)

        # --- Service Drops / Taps / Terminations ---
        for tm in terminations:
            h = tm["z1"] - tm["z0"]
            ent = ifcopenshell.api.run(
                "root.create_entity",
                model,
                ifc_class="IfcBuildingElementProxy",
                predefined_type="USERDEFINED",
                name=tm["tag"],
            )
            ent.ObjectType = tm["obj_type"]
            ent.Tag = tm["tag"]
            term_rep = make_rect_extrusion(model, body_ctx, tm["w"], tm["d"], h)
            ifcopenshell.api.run("geometry.assign_representation", model, product=ent, representation=term_rep)
            ifcopenshell.api.run(
                "geometry.edit_object_placement",
                model,
                product=ent,
                matrix=make_placement_matrix(tm["cx"], tm["cy"], tm["z0"]),
            )
            add_pset(
                model,
                ent,
                "Pset_DCM_Termination",
                {
                    "Service": tm["service"],
                    "TerminationType": tm["obj_type"],
                    "ServesTarget": tm["target"],
                    "ElevationBottomMm": tm["z0"],
                    "ElevationTopMm": tm["z1"],
                },
            )
            contained_products.append(ent)

        # Assign all physical elements to Data Hall 1 storey
        ifcopenshell.api.run(
            "spatial.assign_container", model, relating_structure=storey, products=contained_products
        )

        os.makedirs(os.path.dirname(os.path.abspath(out_ifc_path)), exist_ok=True)
        model.write(out_ifc_path)

        # Write drawing-note reconciliation log next to the IFC
        recon_path = os.path.join(os.path.dirname(os.path.abspath(out_ifc_path)), "reconciliation.json")
        reconciliation = {
            "project": "Meridian Data Center - Phase 1 - Data Hall 1 (MDC-2026-014, hall_seed005_d100)",
            "ifc_file": os.path.basename(out_ifc_path),
            "summary": {
                "cabinets": len(racks),
                "crahs": len(crahs),
                "pdus": len(PDUS_DEF),
                "columns": len(STRUCT_COLS),
                "sprinklers": len(sprinklers),
                "containment_roof_panels": len(CAC_ROOF_PANELS),
                "containment_end_doors": len(CAC_END_DOORS),
                "busway_supports": len(supports),
                "service_drops_terminations": len(terminations),
                "lengths_mm": {
                    "tray": {"under_floor": round(tray_len, 1), "overhead": 0.0, "total": round(tray_len, 1)},
                    "busway": {"under_floor": round(bus_len, 1), "overhead": 0.0, "total": round(bus_len, 1)},
                    "chw": {"under_floor": round(chw_len, 1), "overhead": 0.0, "total": round(chw_len, 1)},
                    "grand_total": round(tray_len + bus_len + chw_len, 1),
                },
                "min_tray_busway_separation_mm": round(tb_min_global, 1),
                "max_busway_support_span_mm": round(max_bus_span, 1),
            },
            "notes": [
                {
                    "sheet": "A-101",
                    "item": "Room outline 27000 x 24000 mm with 8400 x 8400 mm NE cutout",
                    "value_mm": [27000, 24000, 8400, 8400],
                    "application": "Applied verbatim to IfcSlab access floor panel and IfcSpace 2D FootPrint (577.44 m^2).",
                },
                {
                    "sheet": "A-101",
                    "item": "Access floor tile grid 600 mm; structural grid 7200 mm offset 150 mm (first grid at 7050 mm)",
                    "value_mm": [600, 7200, 150, 7050],
                    "application": "Columns placed at 7050/14250/21450 (600x600 mm); cabinet rows set on 600 mm tile grid with omitted 2-600 bays at Grid 1 columns per A-601.",
                },
                {
                    "sheet": "A-101",
                    "item": "Row centrelines 3000 / 5935 / 8400 / 11335 mm; cross-aisle 1200 mm clear re-registering east edge at 12600 mm",
                    "value_mm": [3000, 5935, 8400, 11335, 1200, 12600],
                    "application": "Applied verbatim; 1800 mm hot aisles (A-B, C-D), 1330 mm cold aisle (B-C), all four rows re-registered at X=12600 mm.",
                },
                {
                    "sheet": "A-101",
                    "item": "PDU front flush with served row front; 1800 mm east of row end",
                    "value_mm": 1800,
                    "application": "All 4 PDUs placed flush with served row fronts (A:2400, B:6470, C:7800, D:11870) inside tiles AN05/AM10/AL14/AO19.",
                },
                {
                    "sheet": "A-301",
                    "item": "Ceiling soffit +3050 mm, minimum clear height 2600 mm, deflector 25.4 mm below soffit (+3024.6 mm), 460 mm standoff",
                    "value_mm": [3050, 2600, 25.4, 460],
                    "application": "Standoff bottom (+2564.6 mm) falls below 2600 mm clear height; all three MEP services routed in the permitted 545 mm under-floor plenum so zero headroom and zero sprinkler violations occur.",
                },
                {
                    "sheet": "A-301",
                    "item": "Access floor 35 mm panel (Z=-35..0), structural slab -600 mm, 20 mm clear below floor panel for under-floor trays (ANSI/TIA-942-B 8.6.2)",
                    "value_mm": [35, -600, 20],
                    "application": "Access floor modelled as 35 mm IfcSlab (-35..0); all under-floor Tray/Busway tops placed at Z=-73 mm (38 mm clear >= 20 mm), CHW top at Z=-381.7 mm.",
                },
                {
                    "sheet": "A-301",
                    "item": "Structural columns run full height FF ±0 to soffit +3050 mm",
                    "value_mm": 3050,
                    "application": "All 8 IfcColumn elements modelled Z=0..3050 mm; MEP routes also kept clear of all column XY footprints in the under-floor plenum.",
                },
                {
                    "sheet": "A-301",
                    "item": "In-aisle sprinkler deflector +1890 mm (110 mm below containment roof underside +2000 mm)",
                    "value_mm": [1890, 110, 2000],
                    "application": "All 10 in-aisle sprinkler heads modelled at Z=1890..2000 mm under the 4 CAC-BC roof panels.",
                },
                {
                    "sheet": "A-601",
                    "item": "94 cabinets (44 C1, 44 C2, 2 N1, 4 N2; widths 600/800, depths 1200/1070, height 2000 mm, 42U, 8 kW, 1363 kg)",
                    "value_mm": [600, 800, 1070, 1200, 2000],
                    "application": "All 94 racks modelled as IfcFurniture/USERDEFINED/Rack with facing rotations (NORTH=0 deg, SOUTH=180 deg) about footprint centre.",
                },
                {
                    "sheet": "A-601",
                    "item": "4 perimeter CRAHs (1200x900x2000, 100 kW, DN100) + 12 in-row CRAHs (600x1070/1200x2000, 50 kW, DN50)",
                    "value_mm": [1200, 900, 600, 1070, 2000],
                    "application": "All 16 CRAHs modelled as IfcUnitaryEquipment/AIRHANDLER; CHW header within <= 1901 mm 2D of every CRAH with explicit CHW termination stubs.",
                },
                {
                    "sheet": "A-601",
                    "item": "4 PDUs (762x813x1959 mm, 225 kVA, 900 mm front working space)",
                    "value_mm": [762, 813, 1959, 900],
                    "application": "All 4 PDUs modelled as IfcElectricDistributionBoard/USERDEFINED/PDU with correct facing rotations.",
                },
                {
                    "sheet": "A-602",
                    "item": "CAC-BC cold-aisle containment: 4 roof panels (1530 W x 55.5 thk, underside 2000 mm), 4 end doors (60 x 2055.5 mm)",
                    "value_mm": [1530, 55.5, 2000, 60, 2055.5],
                    "application": "4 roof panels span between columns/cross-aisle (zero column clash); 4 doors sit flush outside panel ends (zero cabinet/column clash).",
                },
                {
                    "sheet": "A-602",
                    "item": "Pathway sections: CT-1 683x127 mm, BW-1 128x147 mm, CHW-1 DN100 bare OD 114.3 mm (insulated 168.3 mm); permitted overhead or plenum",
                    "value_mm": [683, 127, 128, 147, 114.3, 168.3],
                    "application": "All sections modelled at exact dimensions in under-floor plenum; CHW coordinated at full 168.3 mm insulated OD.",
                },
                {
                    "sheet": "M-101",
                    "item": "CHW entry at West wall (0, 12470); DN100 bare 114.3 mm + min 25 mm insulation -> ASTM C585 jacket OD 168.3 mm; serve all 16 CRAHs and all rows",
                    "value_mm": [12470, 114.3, 25.4, 168.3],
                    "application": "CHW enters at (0, 12470), routed in lower plenum tier Z=[-550.0, -381.7] with OD 168.3 mm, serving all 4 rows (>=88% X-coverage) and all 16 CRAHs (<=1901 mm 2D).",
                },
                {
                    "sheet": "E-101",
                    "item": "Busway + Telecom entry at West wall (0, 12470); 300 mm min tray-busway separation (ANSI/TIA-942); 1500 mm max busway support spacing (NFPA 70 Art. 368); 1800 mm dedicated electrical space above PDUs (NFPA 70 110.26(E))",
                    "value_mm": [12470, 300, 1500, 1800],
                    "application": f"Non-crossing planar under-floor layout achieves {round(tb_min_global, 1)} mm min tray-busway separation (>=300 mm); {len(supports)} busway support pedestals placed at <= {round(max_bus_span, 1)} mm max span (<=1500 mm); CHW completely below floor and outside all PDU footprints (zero intrusion into 1800 mm dedicated space).",
                },
                {
                    "sheet": "F-101",
                    "item": "94 ceiling sprinkler heads (2500 typ, 1250 from wall, relocated clear of Col C2) + 10 in-aisle heads under CAC-BC; 460 mm standoff; no sprinklers below access floor",
                    "value_mm": [2500, 1250, 460],
                    "application": "All 104 heads modelled at exact coordinates; under-floor routing keeps > 3090 mm vertical clearance below ceiling deflectors and > 1960 mm below in-aisle deflectors.",
                },
            ],
        }
        with open(recon_path, "w", encoding="utf-8") as fp:
            json.dump(reconciliation, fp, indent=2)
    finally:
        ifcopenshell.guid.new = orig_guid_new


def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join("output", "model.ifc")
    build_ifc(out_path)


if __name__ == "__main__":
    main()
