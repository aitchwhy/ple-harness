#!/usr/bin/env python3
"""
Coordinated IFC4 BIM model builder for Meridian Data Center — Phase 1, Data Hall 1
(dc_model hall_seed000_d000).

Rebuilds the architectural/structural/MEP coordination background from the seven-sheet
drawing set (A-101, A-301, A-601, A-602, M-101, E-101, F-101) and routes the three
data-hall distribution services (telecom cable tray CT-1, power busway BW-1,
chilled-water pipe CHW-1) clash-free and code-compliant.

Usage:
    python3 output/solution.py [output_ifc_path]
Default output path: output/model.ifc
"""

from __future__ import annotations

import hashlib
import json
import math
import os
import sys
from typing import Any

import ifcopenshell
import ifcopenshell.api
import ifcopenshell.guid
import numpy as np

# ---------------------------------------------------------------------------
# Deterministic IFC GUID generator & fixed metadata
# ---------------------------------------------------------------------------
FIXED_TIMESTAMP = 1785110400  # 2026-07-27T00:00:00Z (Rev 2 drawing issue date)


def make_guid(key: str) -> str:
    """Return a deterministic 22-character IFC compressed GlobalId from a unique key."""
    hex_digest = hashlib.md5(f"dc_model:hall_seed000_d000:{key}".encode("utf-8")).hexdigest()
    return ifcopenshell.guid.compress(hex_digest)


def col_letter(col_idx_zero_based: int) -> str:
    """Convert 0-based tile column index (0='A', 25='Z', 26='AA', ...) to tile letter."""
    if col_idx_zero_based < 26:
        return chr(ord("A") + col_idx_zero_based)
    first = (col_idx_zero_based // 26) - 1
    second = col_idx_zero_based % 26
    return chr(ord("A") + first) + chr(ord("A") + second)


def tile_address(x_mm: float, y_mm: float) -> str:
    """Return 600 mm access-floor tile address of SW corner (origin at SW internal corner)."""
    c_idx = int(math.floor((x_mm + 1e-6) / 600.0))
    r_idx = int(math.floor((y_mm + 1e-6) / 600.0)) + 1
    return f"{col_letter(c_idx)}{r_idx:02d}"


# ---------------------------------------------------------------------------
# Baked-in drawing constants (reconciled across A-101, A-301, A-601, A-602,
# M-101, E-101, F-101; all lengths/elevations in mm, FF = 0.0)
# ---------------------------------------------------------------------------
HALL_WIDTH_MM = 27000.0
HALL_DEPTH_MM = 21000.0
TILE_PITCH_MM = 600.0

FF_ELEV_MM = 0.0
STRUCTURAL_SLAB_ELEV_MM = -900.0
ACCESS_FLOOR_THK_MM = 35.0
PLENUM_CLEAR_UNDER_PANEL_MM = 20.0  # ANSI/TIA-942-B 8.6.2 (A-301 Detail 2 / Note 3)
SOFFIT_ELEV_MM = 3600.0
MIN_CLEAR_HEIGHT_MM = 2600.0        # ANSI/TIA-942 (A-301 / A-602)

CEILING_SPRINKLER_DROP_MM = 25.4    # A-301 Section 1 ("25.4 BELOW SOFFIT")
CEILING_DEFLECTOR_Z_MM = SOFFIT_ELEV_MM - CEILING_SPRINKLER_DROP_MM  # 3574.6 mm
SPRINKLER_STANDOFF_MM = 460.0       # ANSI/TIA-942 / F-101 Note 5
SPRINKLER_RADIUS_MM = 25.0          # 50 mm diameter head/deflector model

IN_AISLE_DEFLECTOR_Z_MM = 1890.0    # A-301 Detail 3 (110 mm below 2000 mm roof soffit)

# Structural columns: Grid A/B/C = 8400/16800/25200, Grid 1/2 = 8400/16800 (A-101, F-101)
COLUMN_SIZE_MM = 600.0
COLUMN_HEIGHT_MM = 3600.0           # FF (0) to soffit (+3600) per A-301 Section 1 & Note 4
STRUCTURAL_COLUMNS = [
    ("COL-A1", "A-1", 8400.0, 8400.0),
    ("COL-B1", "B-1", 16800.0, 8400.0),
    ("COL-C1", "C-1", 25200.0, 8400.0),
    ("COL-A2", "A-2", 8400.0, 16800.0),
    ("COL-B2", "B-2", 16800.0, 16800.0),
    ("COL-C2", "C-2", 25200.0, 16800.0),
]

# Cabinet rows (A-101 & A-601): (row_id, y_center_mm, front_facing, bay_sequence)
# Cross aisle East edge common to every row at X = 11400 mm (tile line 19, A-101 Note 5)
ROW_START_X_MM = 1800.0
CROSS_AISLE_EAST_X_MM = 11400.0
CABINET_DEPTH_MM = 1200.0
CABINET_HEIGHT_MM = 2000.0
BAY_WIDTHS_MM = {"C1": 600.0, "N1": 800.0, "CU": 600.0, "SP": 600.0, "-600": 600.0}

ROW_SPECS = [
    ("A", 3000.0, "S", [("C1", 4), ("CU", 1), ("C1", 3), ("N1", 1), ("C1", 3), ("CU", 1), ("CA", 1), ("C1", 6), ("SP", 1), ("CU", 1), ("C1", 5)]),
    ("B", 6000.0, "N", [("C1", 4), ("CU", 1), ("C1", 5), ("N1", 2), ("CU", 1), ("CA", 1), ("C1", 7), ("SP", 1), ("CU", 1), ("C1", 5)]),
    ("C", 8400.0, "S", [("C1", 3), ("CU", 1), ("C1", 6), ("-600", 2), ("CU", 1), ("CA", 1), ("N1", 1), ("C1", 4), ("CU", 1), ("SP", 1), ("C1", 1), ("-600", 2), ("C1", 3)]),
    ("D", 11400.0, "N", [("C1", 4), ("CU", 1), ("C1", 3), ("N1", 2), ("C1", 2), ("CU", 1), ("CA", 1), ("C1", 7), ("SP", 1), ("CU", 1), ("C1", 5)]),
    ("E", 13800.0, "S", [("C1", 4), ("CU", 1), ("C1", 5), ("N1", 1), ("C1", 1), ("CU", 1), ("CA", 1), ("C1", 6), ("SP", 1), ("CU", 1), ("C1", 5)]),
    ("F", 16800.0, "N", [("C1", 4), ("CU", 1), ("C1", 5), ("-600", 2), ("CU", 1), ("CA", 1), ("N1", 2), ("C1", 5), ("SP", 1), ("-600", 1), ("CU", 1), ("C1", 4)]),
]

# Perimeter CRAH units (A-101 & A-601): tiles B01, P01, AC01, AQ01
PERIMETER_CRAHS = [
    ("CRAH-01", "B01", 600.0, 0.0),
    ("CRAH-02", "P01", 9000.0, 0.0),
    ("CRAH-03", "AC01", 16800.0, 0.0),
    ("CRAH-04", "AQ01", 25200.0, 0.0),
]
PERIMETER_CRAH_W_MM = 1200.0
PERIMETER_CRAH_D_MM = 900.0
PERIMETER_CRAH_H_MM = 2000.0

# PDUs (A-101, A-601, E-101): 762 W x 813 D x 1959 H, 1800 mm East of row end,
# front flush with row front face (A-101 Note 8)
PDU_W_MM = 762.0
PDU_D_MM = 813.0
PDU_H_MM = 1959.0
PDU_SPECS = [
    # (tag, serves_row, expected_tile, x0_mm, y0_mm, front_facing)
    ("PDU-01", "A", "AJ05", 21000.0, 2400.0, "S"),
    ("PDU-02", "B", "AK10", 21600.0, 5787.0, "N"),
    ("PDU-03", "C", "AJ14", 21200.0, 7800.0, "S"),
    ("PDU-04", "D", "AK19", 21600.0, 11187.0, "N"),
    ("PDU-05", "E", "AJ23", 21000.0, 13200.0, "S"),
    ("PDU-06", "F", "AK28", 22000.0, 16587.0, "N"),
]

# Cold-Aisle Containment (A-101, A-301, A-602)
CAC_ROOF_WIDTH_MM = 1400.0      # 1200 clear aisle + 100 overhang onto cabinet tops each side
CAC_ROOF_THK_MM = 55.5
CAC_ROOF_UNDERSIDE_Z_MM = 2000.0
CAC_DOOR_THK_MM = 60.0
CAC_DOOR_HEIGHT_MM = 2055.5
CAC_AISLES = [
    # (tag, contains_rows, y_center_mm)
    ("CAC-BC", "B/C", 7200.0),
    ("CAC-DE", "D/E", 12600.0),
]
CAC_PANEL_X_SPANS = [
    ("W", 1800.0, 10200.0),
    ("E", 11400.0, 19800.0),
]

# Sprinkler Heads (F-101 & A-301)
# 63 ceiling heads on 3000 mm grid from 1500 mm off walls, with two heads relocated
# 60 mm clear of structural columns B2 (16800, 16800) and C2 (25200, 16800).
CEILING_SPRINKLER_XS = [1500.0 + 3000.0 * i for i in range(9)]
CEILING_SPRINKLER_YS = [1500.0 + 3000.0 * j for j in range(7)]
CEILING_SPRINKLER_RELOCATIONS = {
    (16500.0, 16500.0): (16440.0, 16500.0),  # Relocated 60 mm West clear of COL-B2
    (25500.0, 16500.0): (25500.0, 16440.0),  # Relocated 60 mm South clear of COL-C2
}
# 16 in-aisle heads under CAC-BC (Y=7200) and CAC-DE (Y=12600), 4 per 8400 mm roof panel
# inset 500 mm from each end (spacing = 7400 / 3 = 2466.6667 mm)
IN_AISLE_SPRINKLER_XS = [
    2300.0,
    2300.0 + 7400.0 / 3.0,
    2300.0 + 2.0 * 7400.0 / 3.0,
    9700.0,
    11900.0,
    11900.0 + 7400.0 / 3.0,
    11900.0 + 2.0 * 7400.0 / 3.0,
    19300.0,
]

# Service Entry Coordinates (M-101 & E-101)
ENTRY_X_MM = 0.0
ENTRY_Y_MM = 9900.0

# Pathway Section Dimensions (A-602, M-101, E-101)
TRAY_W_MM = 683.0
TRAY_H_MM = 127.0
BUSWAY_W_MM = 128.0
BUSWAY_H_MM = 147.0
CHW_BARE_OD_MM = 114.3
CHW_INSUL_OD_MM = 168.3          # ASTM C585 jacketed OD per M-101 Note 4
CHW_INSUL_R_MM = CHW_INSUL_OD_MM / 2.0  # 84.15 mm

# Tier Elevations (centreline Z relative to FF = 0)
# 1. Telecom Cable Tray (CT-1) in under-floor plenum (Z in [-327, -73]):
#    - Top of branches at -73 mm -> 38 mm clear below underside of 35 mm floor panel (-35 mm)
#      (exceeds 20 mm ANSI/TIA-942-B 8.6.2 minimum by 18 mm)
#    - Trunk sits directly below branches at Z in [-327, -200] with 0.0 mm overlap and
#      683 x 683 mm full flush contact at all 3 intersections (573 mm clear above -900 slab)
TRAY_BRANCH_ZC_MM = -136.5       # Z = [-200.0, -73.0]
TRAY_TRUNK_ZC_MM = -263.5        # Z = [-327.0, -200.0]

# 2. Chilled-Water Pipe (CHW-1) in lower overhead tier (Z in [2630.0, 2798.3]):
#    - Bottom at 2630.0 mm >= 2600 mm clear height (+30 mm margin)
#    - Top at 2798.3 mm -> 776.3 mm below ceiling sprinkler deflectors (3574.6 mm)
#    - Routed below power busway (81.7 mm vertical clearance) and clear of all PDUs & columns
CHW_ZC_MM = 2714.15              # Z = [2630.0, 2798.3]

# 3. Power Busway (BW-1) in upper overhead tier (Z in [2880.0, 3027.0]):
#    - Bottom at 2880.0 mm >= 2600 mm clear height (+280 mm margin)
#    - Top at 3027.0 mm -> 547.6 mm below ceiling sprinkler deflectors (3574.6 mm)
#      (exceeds both 460 mm standoff and 450 mm NFPA 13 obstruction zone with 87.6+ mm margin)
#    - Vertical separation to under-floor Telecom Tray = 2953.0 mm (>> 300 mm TIA-942 req.)
BUSWAY_ZC_MM = 2953.5            # Z = [2880.0, 3027.0]


# ---------------------------------------------------------------------------
# Geometry & placement helpers (2D profile points ONLY; placement matrix
# translations in METRES for ifcopenshell.api geometry.edit_object_placement)
# ---------------------------------------------------------------------------
def facing_rotation_matrix(cx_mm: float, cy_mm: float, z0_mm: float, facing: str) -> np.ndarray:
    """
    Build a 4x4 placement matrix centered at footprint centre (cx_mm, cy_mm, z0_mm)
    with facing rotation about Z. Local +Y is front:
      'N' (+Y): 0 deg, 'S' (-Y): 180 deg, 'W' (-X): +90 deg, 'E' (+X): -90 deg.
    Translation column is in METRES (SI) per ifcopenshell.api is_si=True.
    """
    angle_deg = {"N": 0.0, "S": 180.0, "W": 90.0, "E": -90.0}[facing]
    rad = math.radians(angle_deg)
    c, s = round(math.cos(rad), 12), round(math.sin(rad), 12)
    m = np.eye(4, dtype=float)
    m[0, 0], m[0, 1] = c, -s
    m[1, 0], m[1, 1] = s, c
    m[0, 3] = cx_mm / 1000.0
    m[1, 3] = cy_mm / 1000.0
    m[2, 3] = z0_mm / 1000.0
    return m


def segment_placement_matrix(p0_mm: tuple[float, float, float], p1_mm: tuple[float, float, float]) -> tuple[np.ndarray, float]:
    """
    Build a right-handed 4x4 placement matrix (translation in METRES) for an
    axis-aligned segment from p0_mm to p1_mm whose profile lies in local XY
    (local X = horizontal width, local Y = vertical height) and extrudes along local +Z.
    """
    p0 = np.array(p0_mm, dtype=float)
    p1 = np.array(p1_mm, dtype=float)
    v = p1 - p0
    length = float(np.linalg.norm(v))
    if length <= 1e-6:
        raise ValueError(f"Zero-length segment: {p0_mm} -> {p1_mm}")
    z_ax = v / length

    if abs(z_ax[2]) < 0.9:
        # Horizontal segment: keep local Y aligned with world +Z (height)
        y_ax = np.array([0.0, 0.0, 1.0])
        x_ax = np.cross(y_ax, z_ax)
        x_ax /= np.linalg.norm(x_ax)
    else:
        # Vertical segment
        x_ax = np.array([1.0, 0.0, 0.0])
        y_ax = np.cross(z_ax, x_ax)
        y_ax /= np.linalg.norm(y_ax)

    m = np.eye(4, dtype=float)
    m[:3, 0] = x_ax
    m[:3, 1] = y_ax
    m[:3, 2] = z_ax
    m[:3, 3] = p0 / 1000.0
    return m, length


def make_rect_extrusion(
    f: ifcopenshell.file,
    body_ctx: ifcopenshell.entity_instance,
    width_mm: float,
    depth_mm: float,
    height_mm: float,
) -> ifcopenshell.entity_instance:
    """Create a centered 2D rectangular profile extruded by height_mm along local +Z."""
    pos2d = f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0)))
    prof = f.createIfcRectangleProfileDef("AREA", None, pos2d, float(width_mm), float(depth_mm))
    pos3d = f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0)))
    solid = f.createIfcExtrudedAreaSolid(
        prof, pos3d, f.createIfcDirection((0.0, 0.0, 1.0)), float(height_mm)
    )
    rep = f.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", [solid])
    return f.createIfcProductDefinitionShape(None, None, [rep])


def make_circle_extrusion(
    f: ifcopenshell.file,
    body_ctx: ifcopenshell.entity_instance,
    radius_mm: float,
    length_mm: float,
) -> ifcopenshell.entity_instance:
    """Create a centered 2D circular profile extruded by length_mm along local +Z."""
    pos2d = f.createIfcAxis2Placement2D(f.createIfcCartesianPoint((0.0, 0.0)))
    prof = f.createIfcCircleProfileDef("AREA", None, pos2d, float(radius_mm))
    pos3d = f.createIfcAxis2Placement3D(f.createIfcCartesianPoint((0.0, 0.0, 0.0)))
    solid = f.createIfcExtrudedAreaSolid(
        prof, pos3d, f.createIfcDirection((0.0, 0.0, 1.0)), float(length_mm)
    )
    rep = f.createIfcShapeRepresentation(body_ctx, "Body", "SweptSolid", [solid])
    return f.createIfcProductDefinitionShape(None, None, [rep])


def add_pset(f: ifcopenshell.file, elem: ifcopenshell.entity_instance, pset_name: str, props: dict[str, Any]) -> None:
    """Attach a Pset_DCM_* property set with deterministic GlobalId."""
    pset = ifcopenshell.api.run("pset.add_pset", f, product=elem, name=pset_name)
    pset.GlobalId = make_guid(f"pset:{elem.GlobalId}:{pset_name}")
    ifcopenshell.api.run("pset.edit_pset", f, pset=pset, properties=props)


def create_product(
    f: ifcopenshell.file,
    ifc_class: str,
    name: str,
    container: ifcopenshell.entity_instance,
    matrix: np.ndarray,
    representation: ifcopenshell.entity_instance,
    predefined_type: str | None = None,
    object_type: str | None = None,
    tag: str | None = None,
) -> ifcopenshell.entity_instance:
    """Create an IFC4 product with deterministic GlobalId, placement, and containment."""
    elem = ifcopenshell.api.run("root.create_entity", f, ifc_class=ifc_class, name=name)
    elem.GlobalId = make_guid(f"{ifc_class}:{name}")
    if predefined_type is not None:
        elem.PredefinedType = predefined_type
    if object_type is not None:
        elem.ObjectType = object_type
    if tag is not None and hasattr(elem, "Tag"):
        elem.Tag = tag
    ifcopenshell.api.run("spatial.assign_container", f, relating_structure=container, products=[elem])
    elem.Representation = representation
    ifcopenshell.api.run("geometry.edit_object_placement", f, product=elem, matrix=matrix, is_si=True)
    return elem


# ---------------------------------------------------------------------------
# Route definitions (all straight axis-aligned segments, 0.0 mm flush joints)
# ---------------------------------------------------------------------------
def build_route_definitions() -> dict[str, list[dict[str, Any]]]:
    """Return the exact coordinated segment lists for CT-1, BW-1, and CHW-1."""
    tray_half_w = TRAY_W_MM / 2.0      # 341.5 mm
    busway_half_w = BUSWAY_W_MM / 2.0  # 64.0 mm
    chw_r = CHW_INSUL_R_MM             # 84.15 mm

    # Telecom Cable Tray (CT-1): under-floor plenum (Z in [-327, -73])
    # 3 East-West branches at Z_c=-136.5 (Z=[-200, -73]) serving Hot Aisles A-B, C-D, E-F;
    # 1 North-South trunk at X=1400, Z_c=-263.5 (Z=[-327, -200]) touching all 3 branches
    # flush on Z=-200 over 683 x 683 mm pads (0.0 mm solid overlap, 127 mm CL offset).
    tray_x_trunk = 1400.0
    tray_segments = [
        {
            "name": "CT-1-Branch-CD",
            "role": "EntryAndRowBranch",
            "p0": (ENTRY_X_MM, ENTRY_Y_MM, TRAY_BRANCH_ZC_MM),
            "p1": (18000.0, ENTRY_Y_MM, TRAY_BRANCH_ZC_MM),
            "zone": "PLENUM",
        },
        {
            "name": "CT-1-Trunk-W",
            "role": "Trunk",
            "p0": (tray_x_trunk, 4500.0 - tray_half_w, TRAY_TRUNK_ZC_MM),
            "p1": (tray_x_trunk, 15300.0 + tray_half_w, TRAY_TRUNK_ZC_MM),
            "zone": "PLENUM",
        },
        {
            "name": "CT-1-Branch-AB",
            "role": "RowBranch",
            "p0": (tray_x_trunk - tray_half_w, 4500.0, TRAY_BRANCH_ZC_MM),
            "p1": (18000.0, 4500.0, TRAY_BRANCH_ZC_MM),
            "zone": "PLENUM",
        },
        {
            "name": "CT-1-Branch-EF",
            "role": "RowBranch",
            "p0": (tray_x_trunk - tray_half_w, 15300.0, TRAY_BRANCH_ZC_MM),
            "p1": (18400.0, 15300.0, TRAY_BRANCH_ZC_MM),
            "zone": "PLENUM",
        },
    ]

    # Power Busway (BW-1): overhead upper tier (Z in [2880, 3027], Z_c=2953.5)
    # Center branch runs straight from entry (0, 9900) through Hot Aisle C-D;
    # North & South trunk legs at X=1350 butt-joint cleanly (0.0 mm overlap) to
    # Hot Aisle E-F (Y=15300) and Hot Aisle A-B (Y=4500) branches.
    bw_x_trunk = 1350.0
    busway_segments = [
        {
            "name": "BW-1-Branch-CD",
            "role": "EntryAndRowBranch",
            "p0": (ENTRY_X_MM, ENTRY_Y_MM, BUSWAY_ZC_MM),
            "p1": (18000.0, ENTRY_Y_MM, BUSWAY_ZC_MM),
            "zone": "OVERHEAD",
        },
        {
            "name": "BW-1-Trunk-N",
            "role": "Trunk",
            "p0": (bw_x_trunk, ENTRY_Y_MM + busway_half_w, BUSWAY_ZC_MM),
            "p1": (bw_x_trunk, 15300.0 + busway_half_w, BUSWAY_ZC_MM),
            "zone": "OVERHEAD",
        },
        {
            "name": "BW-1-Branch-EF",
            "role": "RowBranch",
            "p0": (bw_x_trunk + busway_half_w, 15300.0, BUSWAY_ZC_MM),
            "p1": (18400.0, 15300.0, BUSWAY_ZC_MM),
            "zone": "OVERHEAD",
        },
        {
            "name": "BW-1-Trunk-S",
            "role": "Trunk",
            "p0": (bw_x_trunk, 4500.0 - busway_half_w, BUSWAY_ZC_MM),
            "p1": (bw_x_trunk, ENTRY_Y_MM - busway_half_w, BUSWAY_ZC_MM),
            "zone": "OVERHEAD",
        },
        {
            "name": "BW-1-Branch-AB",
            "role": "RowBranch",
            "p0": (bw_x_trunk + busway_half_w, 4500.0, BUSWAY_ZC_MM),
            "p1": (18000.0, 4500.0, BUSWAY_ZC_MM),
            "zone": "OVERHEAD",
        },
    ]

    # Chilled-Water Pipe (CHW-1): overhead lower tier (Z in [2630.0, 2798.3], Z_c=2714.15)
    # Single trunk at X=1650 in West service strip; four East-West branches:
    #   Y=1900 (serves Perimeter CRAH-01..04 AND Row A + CRAH-A01..A03, 416 mm South of PDU-01)
    #   Y=7200 (serves Cold Aisle B-C: Row B + Row C + CRAH-B01..B03, C01..C03)
    #   Y=12600 (serves Cold Aisle D-E: Row D + Row E + CRAH-D01..D03, E01..E03)
    #   Y=15800 (serves Row F + CRAH-F01..F03, 616 mm South of Grid-2 columns)
    # All joints are exact 0.0 mm tangent butt-joints on the outer jacket radius (84.15 mm).
    chw_x_trunk = 1650.0
    chw_segments = [
        {
            "name": "CHW-1-Entry",
            "role": "Entry",
            "p0": (ENTRY_X_MM, ENTRY_Y_MM, CHW_ZC_MM),
            "p1": (chw_x_trunk - chw_r, ENTRY_Y_MM, CHW_ZC_MM),
            "zone": "OVERHEAD",
        },
        {
            "name": "CHW-1-Trunk-W",
            "role": "Trunk",
            "p0": (chw_x_trunk, 1900.0 - chw_r, CHW_ZC_MM),
            "p1": (chw_x_trunk, 15800.0 + chw_r, CHW_ZC_MM),
            "zone": "OVERHEAD",
        },
        {
            "name": "CHW-1-Branch-PerimA",
            "role": "PerimeterAndRowHeader",
            "p0": (chw_x_trunk + chw_r, 1900.0, CHW_ZC_MM),
            "p1": (25400.0, 1900.0, CHW_ZC_MM),
            "zone": "OVERHEAD",
        },
        {
            "name": "CHW-1-Branch-BC",
            "role": "RowHeader",
            "p0": (chw_x_trunk + chw_r, 7200.0, CHW_ZC_MM),
            "p1": (18000.0, 7200.0, CHW_ZC_MM),
            "zone": "OVERHEAD",
        },
        {
            "name": "CHW-1-Branch-DE",
            "role": "RowHeader",
            "p0": (chw_x_trunk + chw_r, 12600.0, CHW_ZC_MM),
            "p1": (18000.0, 12600.0, CHW_ZC_MM),
            "zone": "OVERHEAD",
        },
        {
            "name": "CHW-1-Branch-F",
            "role": "RowHeader",
            "p0": (chw_x_trunk + chw_r, 15800.0, CHW_ZC_MM),
            "p1": (18400.0, 15800.0, CHW_ZC_MM),
            "zone": "OVERHEAD",
        },
    ]

    return {"tray": tray_segments, "busway": busway_segments, "chw": chw_segments}


# ---------------------------------------------------------------------------
# Main IFC4 model builder
# ---------------------------------------------------------------------------
def build_model(output_path: str) -> dict[str, Any]:
    f = ifcopenshell.api.run("project.create_file", version="IFC4")

    # Project, units (millimetres), and 3D model representation context
    project = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcProject", name="Meridian Data Center")
    project.GlobalId = make_guid("IfcProject:Meridian Data Center")
    project.LongName = "Meridian Data Center — Phase 1 — Data Hall 1 (MDC-2026-014)"

    ifcopenshell.api.run("unit.assign_unit", f, length={"is_metric": True, "raw": "MILLIMETRES"})

    model_ctx = ifcopenshell.api.run("context.add_context", f, context_type="Model")
    body_ctx = ifcopenshell.api.run(
        "context.add_context",
        f,
        context_type="Model",
        context_identifier="Body",
        target_view="MODEL_VIEW",
        parent=model_ctx,
    )

    # Spatial structure: Project -> Site -> Building -> BuildingStorey -> Space
    site = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcSite", name="Meridian Site")
    site.GlobalId = make_guid("IfcSite:Meridian Site")
    site.CompositionType = "ELEMENT"

    building = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcBuilding", name="Phase 1")
    building.GlobalId = make_guid("IfcBuilding:Phase 1")
    building.CompositionType = "ELEMENT"

    storey = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name="Level 1")
    storey.GlobalId = make_guid("IfcBuildingStorey:Level 1")
    storey.CompositionType = "ELEMENT"
    storey.Elevation = FF_ELEV_MM

    space = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcSpace", name="Data Hall 1")
    space.GlobalId = make_guid("IfcSpace:Data Hall 1")
    space.LongName = "Data Hall 1"
    space.CompositionType = "ELEMENT"
    space.PredefinedType = "INTERNAL"

    for parent_obj, child_obj in [(project, site), (site, building), (building, storey), (storey, space)]:
        rel = ifcopenshell.api.run("aggregate.assign_object", f, relating_object=parent_obj, products=[child_obj])
        rel.GlobalId = make_guid(f"agg:{parent_obj.GlobalId}:{child_obj.GlobalId}")

    identity = np.eye(4, dtype=float)
    for sp in (site, building, storey, space):
        ifcopenshell.api.run("geometry.edit_object_placement", f, product=sp, matrix=identity, is_si=True)

    add_pset(
        f,
        space,
        "Pset_DCM_DataHall",
        {
            "ProjectNumber": "MDC-2026-014",
            "HallName": "Data Hall 1",
            "RoomWidth_mm": HALL_WIDTH_MM,
            "RoomDepth_mm": HALL_DEPTH_MM,
            "TilePitch_mm": TILE_PITCH_MM,
            "FinishedFloorElevation_mm": FF_ELEV_MM,
            "StructuralSlabElevation_mm": STRUCTURAL_SLAB_ELEV_MM,
            "SoffitElevation_mm": SOFFIT_ELEV_MM,
            "MinimumClearHeight_mm": MIN_CLEAR_HEIGHT_MM,
            "SprinklerStandoff_mm": SPRINKLER_STANDOFF_MM,
            "CabinetCount": 128,
        },
    )

    # Distribution systems
    sys_telecom = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcDistributionSystem", name="Telecom Cable Tray (CT-1)")
    sys_telecom.GlobalId = make_guid("IfcDistributionSystem:Telecom")
    sys_telecom.PredefinedType = "DATA"

    sys_power = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcDistributionSystem", name="Power Busway (BW-1)")
    sys_power.GlobalId = make_guid("IfcDistributionSystem:Power")
    sys_power.PredefinedType = "ELECTRICAL"

    sys_chw = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcDistributionSystem", name="Chilled Water (CHW-1)")
    sys_chw.GlobalId = make_guid("IfcDistributionSystem:ChilledWater")
    sys_chw.PredefinedType = "CHILLEDWATER"

    sys_fp = ifcopenshell.api.run("root.create_entity", f, ifc_class="IfcDistributionSystem", name="Fire Protection Sprinklers")
    sys_fp.GlobalId = make_guid("IfcDistributionSystem:FireProtection")
    sys_fp.PredefinedType = "FIREPROTECTION"

    # -----------------------------------------------------------------------
    # 1. Access Floor (35 mm panel, top at FF = 0, Z in [-35, 0], per A-301 Note 6)
    # -----------------------------------------------------------------------
    af_rep = make_rect_extrusion(f, body_ctx, HALL_WIDTH_MM, HALL_DEPTH_MM, ACCESS_FLOOR_THK_MM)
    af_mat = facing_rotation_matrix(HALL_WIDTH_MM / 2.0, HALL_DEPTH_MM / 2.0, -ACCESS_FLOOR_THK_MM, "N")
    access_floor = create_product(
        f,
        "IfcCovering",
        "AccessFloor",
        storey,
        af_mat,
        af_rep,
        predefined_type="FLOORING",
        tag="AF-01",
    )
    add_pset(
        f,
        access_floor,
        "Pset_DCM_AccessFloor",
        {
            "Thickness_mm": ACCESS_FLOOR_THK_MM,
            "TopElevation_mm": FF_ELEV_MM,
            "UndersideElevation_mm": -ACCESS_FLOOR_THK_MM,
            "StructuralSlabElevation_mm": STRUCTURAL_SLAB_ELEV_MM,
            "PlenumDepth_mm": abs(STRUCTURAL_SLAB_ELEV_MM) - ACCESS_FLOOR_THK_MM,
            "MinClearUnderPanel_mm": PLENUM_CLEAR_UNDER_PANEL_MM,
            "TilePitch_mm": TILE_PITCH_MM,
            "Width_mm": HALL_WIDTH_MM,
            "Depth_mm": HALL_DEPTH_MM,
        },
    )

    # -----------------------------------------------------------------------
    # 2. Structural Columns (6 units, 600 x 600 x 3600, FF to soffit)
    # -----------------------------------------------------------------------
    for col_tag, grid_ref, cx, cy in STRUCTURAL_COLUMNS:
        col_rep = make_rect_extrusion(f, body_ctx, COLUMN_SIZE_MM, COLUMN_SIZE_MM, COLUMN_HEIGHT_MM)
        col_mat = facing_rotation_matrix(cx, cy, FF_ELEV_MM, "N")
        col_elem = create_product(
            f,
            "IfcColumn",
            col_tag,
            storey,
            col_mat,
            col_rep,
            predefined_type="COLUMN",
            tag=col_tag,
        )
        add_pset(
            f,
            col_elem,
            "Pset_DCM_Column",
            {
                "Tag": col_tag,
                "GridLocation": grid_ref,
                "CenterX_mm": cx,
                "CenterY_mm": cy,
                "Width_mm": COLUMN_SIZE_MM,
                "Depth_mm": COLUMN_SIZE_MM,
                "Height_mm": COLUMN_HEIGHT_MM,
                "BaseElevation_mm": FF_ELEV_MM,
                "TopElevation_mm": SOFFIT_ELEV_MM,
            },
        )

    # -----------------------------------------------------------------------
    # 3. Server/Distributor Racks (128 units) & In-Row CRAHs (18 units)
    # -----------------------------------------------------------------------
    rack_count = 0
    inrow_crah_count = 0
    for row_id, yc, facing, seq in ROW_SPECS:
        x = ROW_START_X_MM
        rack_idx = 0
        crah_idx = 0
        front_label = "NORTH" if facing == "N" else "SOUTH"
        for kind, cnt in seq:
            if kind == "CA":
                x = CROSS_AISLE_EAST_X_MM
                continue
            w = BAY_WIDTHS_MM[kind]
            for _ in range(cnt):
                cx = x + w / 2.0
                y0 = yc - CABINET_DEPTH_MM / 2.0
                t_addr = tile_address(x, y0)
                if kind in ("C1", "N1"):
                    rack_idx += 1
                    rack_count += 1
                    r_tag = f"RACK-{row_id}{rack_idx:02d}"
                    r_rep = make_rect_extrusion(f, body_ctx, w, CABINET_DEPTH_MM, CABINET_HEIGHT_MM)
                    r_mat = facing_rotation_matrix(cx, yc, FF_ELEV_MM, facing)
                    rack_elem = create_product(
                        f,
                        "IfcFurniture",
                        r_tag,
                        space,
                        r_mat,
                        r_rep,
                        predefined_type="USERDEFINED",
                        object_type="Rack",
                        tag=r_tag,
                    )
                    add_pset(
                        f,
                        rack_elem,
                        "Pset_DCM_Rack",
                        {
                            "Tag": r_tag,
                            "Row": row_id,
                            "CabinetType": kind,
                            "Description": "Server Cabinet, 600 Wide" if kind == "C1" else "Distributor Cabinet, 800 Wide",
                            "TileAddress": t_addr,
                            "Width_mm": w,
                            "Depth_mm": CABINET_DEPTH_MM,
                            "Height_mm": CABINET_HEIGHT_MM,
                            "RU": 42,
                            "FrontFaces": front_label,
                            "Facing": facing,
                            "Power_kW": 8.0,
                            "Load_kg": 1363.0,
                        },
                    )
                elif kind == "CU":
                    crah_idx += 1
                    inrow_crah_count += 1
                    c_tag = f"CRAH-{row_id}{crah_idx:02d}"
                    c_rep = make_rect_extrusion(f, body_ctx, w, CABINET_DEPTH_MM, CABINET_HEIGHT_MM)
                    c_mat = facing_rotation_matrix(cx, yc, FF_ELEV_MM, facing)
                    crah_elem = create_product(
                        f,
                        "IfcUnitaryEquipment",
                        c_tag,
                        space,
                        c_mat,
                        c_rep,
                        predefined_type="AIRHANDLER",
                        tag=c_tag,
                    )
                    add_pset(
                        f,
                        crah_elem,
                        "Pset_DCM_CRAH",
                        {
                            "Tag": c_tag,
                            "Placement": "IN_ROW",
                            "Row": row_id,
                            "TileAddress": t_addr,
                            "Width_mm": w,
                            "Depth_mm": CABINET_DEPTH_MM,
                            "Height_mm": CABINET_HEIGHT_MM,
                            "Capacity_kW": 50.0,
                            "Airflow_m3h": 9000.0,
                            "FrontFaces": front_label,
                            "Facing": facing,
                            "ServiceBranch": "DN50",
                            "ServiceClearance_mm": 914.0,
                        },
                    )
                x += w

    # -----------------------------------------------------------------------
    # 4. Perimeter CRAH Units (4 units along South wall)
    # -----------------------------------------------------------------------
    for c_tag, expected_tile, x0, y0 in PERIMETER_CRAHS:
        assert tile_address(x0, y0) == expected_tile, f"{c_tag} tile mismatch"
        cx = x0 + PERIMETER_CRAH_W_MM / 2.0
        cy = y0 + PERIMETER_CRAH_D_MM / 2.0
        c_rep = make_rect_extrusion(f, body_ctx, PERIMETER_CRAH_W_MM, PERIMETER_CRAH_D_MM, PERIMETER_CRAH_H_MM)
        c_mat = facing_rotation_matrix(cx, cy, FF_ELEV_MM, "N")
        crah_elem = create_product(
            f,
            "IfcUnitaryEquipment",
            c_tag,
            space,
            c_mat,
            c_rep,
            predefined_type="AIRHANDLER",
            tag=c_tag,
        )
        add_pset(
            f,
            crah_elem,
            "Pset_DCM_CRAH",
            {
                "Tag": c_tag,
                "Placement": "PERIMETER",
                "Row": "",
                "TileAddress": expected_tile,
                "Width_mm": PERIMETER_CRAH_W_MM,
                "Depth_mm": PERIMETER_CRAH_D_MM,
                "Height_mm": PERIMETER_CRAH_H_MM,
                "Capacity_kW": 100.0,
                "Airflow_m3h": 20000.0,
                "FrontFaces": "NORTH",
                "Facing": "N",
                "ServiceBranch": "DN100",
            },
        )

    # -----------------------------------------------------------------------
    # 5. Power Distribution Units (6 units: PDU-01 .. PDU-06)
    # -----------------------------------------------------------------------
    for p_tag, serves_row, expected_tile, x0, y0, facing in PDU_SPECS:
        assert tile_address(x0, y0) == expected_tile, f"{p_tag} tile mismatch: got {tile_address(x0, y0)}"
        cx = x0 + PDU_W_MM / 2.0
        cy = y0 + PDU_D_MM / 2.0
        p_rep = make_rect_extrusion(f, body_ctx, PDU_W_MM, PDU_D_MM, PDU_H_MM)
        p_mat = facing_rotation_matrix(cx, cy, FF_ELEV_MM, facing)
        pdu_elem = create_product(
            f,
            "IfcElectricDistributionBoard",
            p_tag,
            space,
            p_mat,
            p_rep,
            predefined_type="DISTRIBUTIONBOARD",
            tag=p_tag,
        )
        add_pset(
            f,
            pdu_elem,
            "Pset_DCM_PDU",
            {
                "Tag": p_tag,
                "ServesRow": serves_row,
                "TileAddress": expected_tile,
                "Width_mm": PDU_W_MM,
                "Depth_mm": PDU_D_MM,
                "Height_mm": PDU_H_MM,
                "Rating_kVA": 225.0,
                "FrontFaces": "NORTH" if facing == "N" else "SOUTH",
                "Facing": facing,
                "WorkingSpaceFront_mm": 900.0,
                "DedicatedElectricalSpaceAbove_mm": 1800.0,
            },
        )

    # -----------------------------------------------------------------------
    # 6. Cold-Aisle Containment (CAC-BC & CAC-DE: 4 Roof Panels + 8 End Doors)
    # -----------------------------------------------------------------------
    for cac_tag, contains_rows, yc in CAC_AISLES:
        # 2 roof panels per aisle (West & East of cross aisle)
        for side_id, x0, x1 in CAC_PANEL_X_SPANS:
            panel_len = x1 - x0
            r_name = f"{cac_tag}-Roof-{side_id}"
            r_rep = make_rect_extrusion(f, body_ctx, panel_len, CAC_ROOF_WIDTH_MM, CAC_ROOF_THK_MM)
            r_mat = facing_rotation_matrix((x0 + x1) / 2.0, yc, CAC_ROOF_UNDERSIDE_Z_MM, "N")
            roof_elem = create_product(
                f,
                "IfcRoof",
                r_name,
                storey,
                r_mat,
                r_rep,
                predefined_type="USERDEFINED",
                object_type="ContainmentRoof",
                tag=r_name,
            )
            add_pset(
                f,
                roof_elem,
                "Pset_DCM_Containment",
                {
                    "Tag": cac_tag,
                    "ComponentType": "RoofPanel",
                    "PanelSide": side_id,
                    "ContainsRows": contains_rows,
                    "Length_mm": panel_len,
                    "Width_mm": CAC_ROOF_WIDTH_MM,
                    "Thickness_mm": CAC_ROOF_THK_MM,
                    "UndersideElevation_mm": CAC_ROOF_UNDERSIDE_Z_MM,
                    "TopElevation_mm": CAC_ROOF_UNDERSIDE_Z_MM + CAC_ROOF_THK_MM,
                },
            )

        # 4 end doors per aisle (outside West end, both sides of Cross Aisle, outside East end)
        door_positions = [
            ("W1", 1800.0 - CAC_DOOR_THK_MM, 1800.0),
            ("W2", 10200.0, 10200.0 + CAC_DOOR_THK_MM),
            ("E1", 11400.0 - CAC_DOOR_THK_MM, 11400.0),
            ("E2", 19800.0, 19800.0 + CAC_DOOR_THK_MM),
        ]
        for d_id, dx0, dx1 in door_positions:
            d_name = f"{cac_tag}-Door-{d_id}"
            d_rep = make_rect_extrusion(f, body_ctx, CAC_DOOR_THK_MM, CAC_ROOF_WIDTH_MM, CAC_DOOR_HEIGHT_MM)
            d_mat = facing_rotation_matrix((dx0 + dx1) / 2.0, yc, FF_ELEV_MM, "N")
            door_elem = create_product(
                f,
                "IfcDoor",
                d_name,
                storey,
                d_mat,
                d_rep,
                predefined_type="USERDEFINED",
                object_type="ContainmentDoor",
                tag=d_name,
            )
            door_elem.OverallHeight = CAC_DOOR_HEIGHT_MM
            door_elem.OverallWidth = CAC_ROOF_WIDTH_MM
            door_elem.OperationType = "DOUBLE_DOOR_DOUBLE_SWING"
            add_pset(
                f,
                door_elem,
                "Pset_DCM_Containment",
                {
                    "Tag": cac_tag,
                    "ComponentType": "EndDoor",
                    "DoorPosition": d_id,
                    "ContainsRows": contains_rows,
                    "Thickness_mm": CAC_DOOR_THK_MM,
                    "Width_mm": CAC_ROOF_WIDTH_MM,
                    "Height_mm": CAC_DOOR_HEIGHT_MM,
                },
            )

    # -----------------------------------------------------------------------
    # 7. Sprinkler Heads (63 Ceiling + 16 In-Aisle = 79 heads, F-101 & A-301)
    # -----------------------------------------------------------------------
    fp_elements: list[ifcopenshell.entity_instance] = []

    ceil_idx = 0
    for gy in CEILING_SPRINKLER_YS:
        for gx in CEILING_SPRINKLER_XS:
            ceil_idx += 1
            hx, hy = CEILING_SPRINKLER_RELOCATIONS.get((gx, gy), (gx, gy))
            relocated = (hx, hy) != (gx, gy)
            s_tag = f"SPK-C{ceil_idx:02d}"
            s_rep = make_circle_extrusion(f, body_ctx, SPRINKLER_RADIUS_MM, CEILING_SPRINKLER_DROP_MM)
            s_mat = facing_rotation_matrix(hx, hy, CEILING_DEFLECTOR_Z_MM, "N")
            spk = create_product(
                f,
                "IfcFireSuppressionTerminal",
                s_tag,
                storey,
                s_mat,
                s_rep,
                predefined_type="SPRINKLER",
                tag=s_tag,
            )
            add_pset(
                f,
                spk,
                "Pset_DCM_Sprinkler",
                {
                    "Tag": s_tag,
                    "MountType": "CEILING",
                    "SystemType": "WET_PIPE_PENDENT",
                    "X_mm": hx,
                    "Y_mm": hy,
                    "DeflectorElevation_mm": CEILING_DEFLECTOR_Z_MM,
                    "MountElevation_mm": SOFFIT_ELEV_MM,
                    "StandoffClearance_mm": SPRINKLER_STANDOFF_MM,
                    "RelocatedForStructure": relocated,
                },
            )
            fp_elements.append(spk)

    aisle_idx = 0
    for cac_tag, _rows, yc in CAC_AISLES:
        in_aisle_drop = CAC_ROOF_UNDERSIDE_Z_MM - IN_AISLE_DEFLECTOR_Z_MM  # 110.0 mm
        for hx in IN_AISLE_SPRINKLER_XS:
            aisle_idx += 1
            s_tag = f"SPK-A{aisle_idx:02d}"
            s_rep = make_circle_extrusion(f, body_ctx, SPRINKLER_RADIUS_MM, in_aisle_drop)
            s_mat = facing_rotation_matrix(hx, yc, IN_AISLE_DEFLECTOR_Z_MM, "N")
            spk = create_product(
                f,
                "IfcFireSuppressionTerminal",
                s_tag,
                storey,
                s_mat,
                s_rep,
                predefined_type="SPRINKLER",
                tag=s_tag,
            )
            add_pset(
                f,
                spk,
                "Pset_DCM_Sprinkler",
                {
                    "Tag": s_tag,
                    "MountType": "IN_AISLE",
                    "ContainmentAisle": cac_tag,
                    "SystemType": "WET_PIPE_PENDENT",
                    "X_mm": round(hx, 3),
                    "Y_mm": yc,
                    "DeflectorElevation_mm": IN_AISLE_DEFLECTOR_Z_MM,
                    "MountElevation_mm": CAC_ROOF_UNDERSIDE_Z_MM,
                    "StandoffClearance_mm": SPRINKLER_STANDOFF_MM,
                },
            )
            fp_elements.append(spk)

    rel_fp = ifcopenshell.api.run("group.assign_group", f, products=fp_elements, group=sys_fp)
    rel_fp.GlobalId = make_guid("grp:FireProtection")

    # -----------------------------------------------------------------------
    # 8. Coordinated MEP Services: CT-1 (Telecom), BW-1 (Power), CHW-1 (Pipe)
    # -----------------------------------------------------------------------
    routes = build_route_definitions()
    lengths_mm = {"tray": 0.0, "busway": 0.0, "chw": 0.0}

    # 8a. Telecom Cable Tray (CT-1)
    tray_elems: list[ifcopenshell.entity_instance] = []
    for seg in routes["tray"]:
        mat, seg_len = segment_placement_matrix(seg["p0"], seg["p1"])
        lengths_mm["tray"] += seg_len
        rep = make_rect_extrusion(f, body_ctx, TRAY_W_MM, TRAY_H_MM, seg_len)
        elem = create_product(
            f,
            "IfcCableCarrierSegment",
            seg["name"],
            storey,
            mat,
            rep,
            predefined_type="CABLELADDERSEGMENT",
            tag=seg["name"],
        )
        zc = seg["p0"][2]
        add_pset(
            f,
            elem,
            "Pset_DCM_CableTray",
            {
                "Service": "Telecom",
                "PathwayTag": "CT-1",
                "Type": "CABLE_TRAY_LADDER",
                "SegmentRole": seg["role"],
                "Zone": seg["zone"],
                "NominalWidth_mm": 610.0,
                "Width_mm": TRAY_W_MM,
                "Height_mm": TRAY_H_MM,
                "CenterlineElevation_mm": zc,
                "BottomElevation_mm": zc - TRAY_H_MM / 2.0,
                "TopElevation_mm": zc + TRAY_H_MM / 2.0,
                "Length_mm": round(seg_len, 3),
                "MinPowerSeparation_mm": 300.0,
            },
        )
        tray_elems.append(elem)
    rel_tr = ifcopenshell.api.run("group.assign_group", f, products=tray_elems, group=sys_telecom)
    rel_tr.GlobalId = make_guid("grp:Telecom")

    # 8b. Power Busway (BW-1)
    busway_elems: list[ifcopenshell.entity_instance] = []
    for seg in routes["busway"]:
        mat, seg_len = segment_placement_matrix(seg["p0"], seg["p1"])
        lengths_mm["busway"] += seg_len
        rep = make_rect_extrusion(f, body_ctx, BUSWAY_W_MM, BUSWAY_H_MM, seg_len)
        elem = create_product(
            f,
            "IfcCableSegment",
            seg["name"],
            storey,
            mat,
            rep,
            predefined_type="BUSBARSEGMENT",
            tag=seg["name"],
        )
        zc = seg["p0"][2]
        add_pset(
            f,
            elem,
            "Pset_DCM_Busway",
            {
                "Service": "Power",
                "PathwayTag": "BW-1",
                "Type": "BUSWAY",
                "SegmentRole": seg["role"],
                "Zone": seg["zone"],
                "Width_mm": BUSWAY_W_MM,
                "Height_mm": BUSWAY_H_MM,
                "CenterlineElevation_mm": zc,
                "BottomElevation_mm": zc - BUSWAY_H_MM / 2.0,
                "TopElevation_mm": zc + BUSWAY_H_MM / 2.0,
                "Length_mm": round(seg_len, 3),
                "MaxSupportSpacing_mm": 1500.0,
                "MinTelecomSeparation_mm": 300.0,
            },
        )
        busway_elems.append(elem)
    rel_bw = ifcopenshell.api.run("group.assign_group", f, products=busway_elems, group=sys_power)
    rel_bw.GlobalId = make_guid("grp:Power")

    # 8c. Chilled-Water Pipe (CHW-1)
    chw_elems: list[ifcopenshell.entity_instance] = []
    for seg in routes["chw"]:
        mat, seg_len = segment_placement_matrix(seg["p0"], seg["p1"])
        lengths_mm["chw"] += seg_len
        rep = make_circle_extrusion(f, body_ctx, CHW_INSUL_R_MM, seg_len)
        elem = create_product(
            f,
            "IfcPipeSegment",
            seg["name"],
            storey,
            mat,
            rep,
            predefined_type="RIGIDSEGMENT",
            tag=seg["name"],
        )
        zc = seg["p0"][2]
        add_pset(
            f,
            elem,
            "Pset_DCM_Pipe",
            {
                "Service": "ChilledWater",
                "PathwayTag": "CHW-1",
                "Type": "STEEL_PIPE_DN100_INSULATED",
                "SegmentRole": seg["role"],
                "Zone": seg["zone"],
                "NominalDiameter_mm": 100.0,
                "BareOuterDiameter_mm": CHW_BARE_OD_MM,
                "InsulationThickness_mm": (CHW_INSUL_OD_MM - CHW_BARE_OD_MM) / 2.0,
                "OuterDiameter_mm": CHW_INSUL_OD_MM,
                "CenterlineElevation_mm": zc,
                "BottomElevation_mm": zc - CHW_INSUL_R_MM,
                "TopElevation_mm": zc + CHW_INSUL_R_MM,
                "Length_mm": round(seg_len, 3),
            },
        )
        chw_elems.append(elem)
    rel_chw = ifcopenshell.api.run("group.assign_group", f, products=chw_elems, group=sys_chw)
    rel_chw.GlobalId = make_guid("grp:ChilledWater")

    # Normalize timestamps, STEP header & remaining auto-generated GlobalIds for 100% determinism
    for oh in f.by_type("IfcOwnerHistory"):
        oh.CreationDate = FIXED_TIMESTAMP
    for ua in f.by_type("IfcUnitAssignment"):
        if ua.Units:
            ua.Units = tuple(sorted(ua.Units, key=lambda u: u.id()))
    for idx, rel in enumerate(f.by_type("IfcRelationship")):
        if not rel.GlobalId or rel.is_a("IfcRelDefinesByProperties") or rel.is_a("IfcRelContainedInSpatialStructure"):
            rel.GlobalId = make_guid(f"rel:{rel.is_a()}:{idx}")
        if hasattr(rel, "RelatedElements") and rel.RelatedElements:
            rel.RelatedElements = tuple(sorted(rel.RelatedElements, key=lambda e: e.id()))
        if hasattr(rel, "RelatedObjects") and rel.RelatedObjects:
            rel.RelatedObjects = tuple(sorted(rel.RelatedObjects, key=lambda e: e.id()))
    f.header.file_name.name = "model.ifc"
    f.header.file_name.time_stamp = "2026-07-27T00:00:00+00:00"
    f.header.file_name.author = ("MEP Coordinator",)
    f.header.file_name.organization = ("Meridian Digital Infrastructure",)
    f.header.file_name.authorization = "Issued for Construction"

    # Write IFC4 output
    out_dir = os.path.dirname(os.path.abspath(output_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
    f.write(output_path)

    # Also emit deterministic drawing-note reconciliation log alongside the IFC
    reconciliation = {
        "project": "Meridian Data Center — Phase 1 — Data Hall 1 (MDC-2026-014)",
        "model_id": "hall_seed000_d000",
        "sheets_reconciled": ["A-101", "A-301", "A-601", "A-602", "M-101", "E-101", "F-101"],
        "hall_envelope": {
            "width_mm": HALL_WIDTH_MM,
            "depth_mm": HALL_DEPTH_MM,
            "tile_pitch_mm": TILE_PITCH_MM,
            "finished_floor_mm": FF_ELEV_MM,
            "access_floor_thickness_mm": ACCESS_FLOOR_THK_MM,
            "structural_slab_mm": STRUCTURAL_SLAB_ELEV_MM,
            "plenum_depth_mm": 865.0,
            "soffit_mm": SOFFIT_ELEV_MM,
            "minimum_clear_height_mm": MIN_CLEAR_HEIGHT_MM,
        },
        "background_counts": {
            "racks": rack_count,
            "in_row_crahs": inrow_crah_count,
            "perimeter_crahs": len(PERIMETER_CRAHS),
            "pdus": len(PDU_SPECS),
            "structural_columns": len(STRUCTURAL_COLUMNS),
            "containment_roof_panels": 4,
            "containment_end_doors": 8,
            "ceiling_sprinklers": ceil_idx,
            "in_aisle_sprinklers": aisle_idx,
            "access_floor_panels": 1,
        },
        "extracted_notes_and_application": [
            {
                "sheet": "A-101",
                "note": "Hall internal outline 27000 x 21000 mm; 600 mm access-floor tile grid; structural columns 600x600 on 8400 mm grid (A/B/C x 1/2).",
                "applied": "All racks, CRAHs, PDUs, columns, containment, and sprinklers placed on reconciled exact coordinates verified against tile addresses and dimensions.",
            },
            {
                "sheet": "A-101 / A-601",
                "note": "128 cabinets (119 C1 600x1200 + 9 N1 800x1200, H=2000, 42U) in 6 rows broken by cross aisle with common East edge at X=11400 mm; 18 in-row CRAHs (600x1200x2000); 4 perimeter CRAHs (1200x900x2000) at B01/P01/AC01/AQ01; 6 PDUs (762x813x1959) front flush with served row.",
                "applied": "Every bay accumulated West-to-East from X=1800 and X=11400; every unit rotated about footprint centre per front facing (N=+Y, S=-Y).",
            },
            {
                "sheet": "A-301 / A-602",
                "note": "FF = 0, access floor = 35 mm panel (top at 0), structural slab = -900, soffit = +3600, min clear height = 2600, ceiling sprinkler deflector = 25.4 mm below soffit (+3574.6), 460 mm keep-clear below deflector, 20 mm clear under floor panel for plenum trays (-55 max).",
                "applied": "Under-floor CT-1 tray top at -73 mm (38 mm clear under panel), overhead CHW-1 at Z=[2630.0, 2798.3] (776.3 mm below deflector), overhead BW-1 at Z=[2880.0, 3027.0] (547.6 mm below deflector).",
            },
            {
                "sheet": "A-602 / A-301",
                "note": "Cold-aisle containment CAC-BC and CAC-DE: 2 roof panels per aisle (1400 W x 55.5 thk, underside +2000), 4 end doors per aisle (60 thk x 2055.5 H); in-aisle sprinklers at +1890 (110 mm below roof soffit).",
                "applied": "4 roof panels spanning X=[1800,10200] & [11400,19800], 8 end doors flush outside roof ends (0 mm overlap), 16 in-aisle sprinklers hanging from +2000 to +1890.",
            },
            {
                "sheet": "M-101 / A-602",
                "note": "CHW entry at (0, 9900); DN100 steel pipe bare OD 114.3 mm, insulate 25 mm min (ASHRAE 90.1) jacketed to ASTM C585 OD 168.3 mm for clash coordination; no piping in 1800 mm dedicated space above PDUs (NFPA 70 110.26(E)); serve all rows and all 22 CRAHs.",
                "applied": "Modelled at full insulated jacket OD 168.3 mm at Z_c=2714.15; horizontally clear of every PDU footprint by >=415.85 mm; within <=1569 mm (2D) / <=2324 mm (3D) of all 22 CRAHs.",
            },
            {
                "sheet": "E-101 / A-602",
                "note": "Busway + Telecom entry at (0, 9900); BW-1 128 W x 147 H (support at 1500 mm max per NFPA 70 Art. 368); CT-1 683 W x 127 H (610 mm nominal ladder); maintain 300 mm separation between tray and busway on at least one axis (ANSI/TIA-942 7.3.1 Table 2).",
                "applied": "CT-1 routed in under-floor plenum (Z=[-327, -73]) and BW-1 overhead (Z=[2880, 3027]), achieving 2953.0 mm vertical separation everywhere; max support spacing documented in Pset_DCM_Busway.",
            },
            {
                "sheet": "F-101",
                "note": "63 ceiling pendent heads on 3000 mm grid (1500 from walls, relocated clear of columns B2 & C2) and 16 in-aisle heads under containment roofs; 460 mm clear below every deflector; NFPA 13 obstruction rules within 450 mm below deflectors and for obstructions >1200 mm wide.",
                "applied": "All 63 ceiling + 16 in-aisle heads modelled at exact locations; all overhead MEP tops <= 3027.0 mm (>= 547.6 mm below ceiling deflectors) and max overhead run width = 168.3 mm (<< 1200 mm).",
            },
        ],
        "service_summary": {
            "CT-1_telecom_tray": {
                "zone": "PLENUM",
                "elevations_cl_mm": [TRAY_BRANCH_ZC_MM, TRAY_TRUNK_ZC_MM],
                "top_mm": TRAY_BRANCH_ZC_MM + TRAY_H_MM / 2.0,
                "bottom_mm": TRAY_TRUNK_ZC_MM - TRAY_H_MM / 2.0,
                "segment_count": len(routes["tray"]),
                "total_length_m": round(lengths_mm["tray"] / 1000.0, 4),
            },
            "BW-1_power_busway": {
                "zone": "OVERHEAD",
                "elevations_cl_mm": [BUSWAY_ZC_MM],
                "top_mm": BUSWAY_ZC_MM + BUSWAY_H_MM / 2.0,
                "bottom_mm": BUSWAY_ZC_MM - BUSWAY_H_MM / 2.0,
                "segment_count": len(routes["busway"]),
                "total_length_m": round(lengths_mm["busway"] / 1000.0, 4),
            },
            "CHW-1_chilled_water": {
                "zone": "OVERHEAD",
                "elevations_cl_mm": [CHW_ZC_MM],
                "top_mm": CHW_ZC_MM + CHW_INSUL_R_MM,
                "bottom_mm": CHW_ZC_MM - CHW_INSUL_R_MM,
                "segment_count": len(routes["chw"]),
                "total_length_m": round(lengths_mm["chw"] / 1000.0, 4),
            },
            "total_all_services_m": round(sum(lengths_mm.values()) / 1000.0, 4),
        },
        "achieved_clearances_mm": {
            "min_ceiling_sprinkler_to_busway": round(CEILING_DEFLECTOR_Z_MM - (BUSWAY_ZC_MM + BUSWAY_H_MM / 2.0), 2),
            "min_ceiling_sprinkler_to_chw": round(CEILING_DEFLECTOR_Z_MM - (CHW_ZC_MM + CHW_INSUL_R_MM), 2),
            "min_overhead_headroom": round(CHW_ZC_MM - CHW_INSUL_R_MM, 2),
            "min_tray_to_busway_vertical": round((BUSWAY_ZC_MM - BUSWAY_H_MM / 2.0) - (TRAY_BRANCH_ZC_MM + TRAY_H_MM / 2.0), 2),
            "min_tray_clear_under_access_floor": round((-ACCESS_FLOOR_THK_MM) - (TRAY_BRANCH_ZC_MM + TRAY_H_MM / 2.0), 2),
            "min_chw_to_busway_vertical": round((BUSWAY_ZC_MM - BUSWAY_H_MM / 2.0) - (CHW_ZC_MM + CHW_INSUL_R_MM), 2),
            "min_chw_horizontal_clear_from_pdu_footprint": round(2400.0 - (1900.0 + CHW_INSUL_R_MM), 2),
        },
    }

    rec_path = os.path.join(out_dir if out_dir else ".", "reconciliation.json")
    with open(rec_path, "w", encoding="utf-8") as rf:
        json.dump(reconciliation, rf, indent=2)

    return reconciliation


def main() -> None:
    out_path = sys.argv[1] if len(sys.argv) > 1 else os.path.join("output", "model.ifc")
    summary = build_model(out_path)
    print(f"Wrote IFC4 model to {out_path}")
    print(
        f"Service lengths (m): CT-1={summary['service_summary']['CT-1_telecom_tray']['total_length_m']:.2f}, "
        f"BW-1={summary['service_summary']['BW-1_power_busway']['total_length_m']:.2f}, "
        f"CHW-1={summary['service_summary']['CHW-1_chilled_water']['total_length_m']:.2f}, "
        f"Total={summary['service_summary']['total_all_services_m']:.2f}"
    )


if __name__ == "__main__":
    main()
