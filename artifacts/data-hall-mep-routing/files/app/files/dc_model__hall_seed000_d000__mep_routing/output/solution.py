#!/usr/bin/env python3
"""
Coordinated 3D IFC4 model generator for Meridian Data Center — Data Hall 1
(dc_model hall_seed000_d000).

Rebuilds the complete hall coordination background (access floor, structural/ceiling
slabs, 6 structural columns, 128 server/distributor cabinets, 22 CRAHs, 6 PDUs,
2 cold-aisle containment assemblies, and 79 sprinkler heads) and routes the three
MEP services (Telecom Cable Tray CT-1, Power Busway BW-1, Chilled-Water Pipe CHW-1)
clash-free and code-compliant from their entries at (0, 9900).

All dimensions and coordinates are baked in as literals from sheets
A-101, A-301, A-601, A-602, M-101, E-101, and F-101.
"""

import hashlib
import json
import os
import sys
import uuid
import numpy as np

import ifcopenshell
import ifcopenshell.api.aggregate
import ifcopenshell.api.context
import ifcopenshell.api.geometry
import ifcopenshell.api.project
import ifcopenshell.api.pset
import ifcopenshell.api.root
import ifcopenshell.api.spatial
import ifcopenshell.api.system
import ifcopenshell.api.unit
import ifcopenshell.guid


# =============================================================================
# 1. DRAWING CONSTANTS (ALL DIMENSIONS IN MILLIMETRES UNLESS NOTED)
# =============================================================================

ROOM_W = 27000.0
ROOM_D = 21000.0
TILE_PITCH = 600.0

# Vertical datums (A-301 & A-602)
Z_FINISHED_FLOOR = 0.0
Z_ACCESS_FLOOR_THK = 35.0
Z_ACCESS_FLOOR_BOT = -35.0
Z_STRUCTURAL_SLAB_TOP = -900.0
Z_STRUCTURAL_SLAB_THK = 200.0
Z_CEILING_SOFFIT = 3600.0
Z_CEILING_SLAB_THK = 200.0
Z_MIN_CLEAR_HEIGHT = 2600.0
Z_SPRINKLER_DEFLECTOR = 3574.6  # 25.4 mm below 3600 soffit (A-301; A-602 rounds to +3575)
Z_SPRINKLER_STANDOFF = 460.0
Z_UNDERFLOOR_PANEL_CLEAR = 20.0  # ANSI/TIA-942-B 8.6.2 -> max top = -55 mm

# Structural columns (A-101, A-301 Note 4, F-101 Detail 2)
COL_SIZE = 600.0
COL_HEIGHT = 3600.0  # FF (0) to soffit (3600)
STRUCTURAL_COLUMNS = [
    ("COL-A1", "A", "1", 8400.0, 8400.0),
    ("COL-A2", "A", "2", 8400.0, 16800.0),
    ("COL-B1", "B", "1", 16800.0, 8400.0),
    ("COL-B2", "B", "2", 16800.0, 16800.0),
    ("COL-C1", "C", "1", 25200.0, 8400.0),
    ("COL-C2", "C", "2", 25200.0, 16800.0),
]

# Cabinet & In-Row CRAH geometry (A-601, A-602)
CAB_DEPTH = 1200.0
CAB_HEIGHT = 2000.0
CAB_WIDTHS = {"C1": 600.0, "N1": 800.0, "CU": 600.0, "SP": 600.0, "OM600": 600.0}
ROW_WEST_START_X = 1800.0   # Tile col D (3 * 600)
CROSS_AISLE_EAST_X = 11400.0  # Common east edge of cross aisle (19 * 600)

# Row definitions from A-101 & A-601:
# (row_id, y_center, facing, west_bay_seq, east_bay_seq)
ROW_SPECS = [
    (
        "A", 3000.0, "SOUTH",
        [("C1", 4), ("CU", 1), ("C1", 3), ("N1", 1), ("C1", 3), ("CU", 1)],
        [("C1", 6), ("SP", 1), ("CU", 1), ("C1", 5)],
    ),
    (
        "B", 6000.0, "NORTH",
        [("C1", 4), ("CU", 1), ("C1", 5), ("N1", 2), ("CU", 1)],
        [("C1", 7), ("SP", 1), ("CU", 1), ("C1", 5)],
    ),
    (
        "C", 8400.0, "SOUTH",
        [("C1", 3), ("CU", 1), ("C1", 6), ("OM600", 2), ("CU", 1)],
        [("N1", 1), ("C1", 4), ("CU", 1), ("SP", 1), ("C1", 1), ("OM600", 2), ("C1", 3)],
    ),
    (
        "D", 11400.0, "NORTH",
        [("C1", 4), ("CU", 1), ("C1", 3), ("N1", 2), ("C1", 2), ("CU", 1)],
        [("C1", 7), ("SP", 1), ("CU", 1), ("C1", 5)],
    ),
    (
        "E", 13800.0, "SOUTH",
        [("C1", 4), ("CU", 1), ("C1", 5), ("N1", 1), ("C1", 1), ("CU", 1)],
        [("C1", 6), ("SP", 1), ("CU", 1), ("C1", 5)],
    ),
    (
        "F", 16800.0, "NORTH",
        [("C1", 4), ("CU", 1), ("C1", 5), ("OM600", 2), ("CU", 1)],
        [("N1", 2), ("C1", 5), ("SP", 1), ("OM600", 1), ("CU", 1), ("C1", 4)],
    ),
]

# Perimeter CRAHs (A-601, A-101, M-101): SW corner at tiles B01, P01, AC01, AQ01
PERIM_CRAH_W = 1200.0
PERIM_CRAH_D = 900.0
PERIM_CRAH_H = 2000.0
PERIMETER_CRAHS = [
    ("CRAH-01", "B01", 600.0, 0.0),
    ("CRAH-02", "P01", 9000.0, 0.0),
    ("CRAH-03", "AC01", 16800.0, 0.0),
    ("CRAH-04", "AQ01", 25200.0, 0.0),
]

# PDUs (A-601, A-101 Note 8, E-101): 762 W x 813 D x 1959 H, front flush with row front
# X_sw = row_east_end + 1800 mm (verified against 4238 dim on A-101 and E-101 plan)
PDU_W = 762.0
PDU_D = 813.0
PDU_H = 1959.0
PDU_SPECS = [
    ("PDU-01", "A", "AJ05", 21000.0, 2400.0, "SOUTH"),
    ("PDU-02", "B", "AK10", 21600.0, 5787.0, "NORTH"),
    ("PDU-03", "C", "AJ14", 21200.0, 7800.0, "SOUTH"),
    ("PDU-04", "D", "AK19", 21600.0, 11187.0, "NORTH"),
    ("PDU-05", "E", "AJ23", 21000.0, 13200.0, "SOUTH"),
    ("PDU-06", "F", "AK28", 22000.0, 16587.0, "NORTH"),
]

# Cold-Aisle Containment (A-101 Detail 2, A-301 Detail 3, A-602)
CAC_ROOF_W = 1400.0       # 1200 aisle + 100 overhang each side
CAC_ROOF_THK = 55.5
CAC_ROOF_Z_BOT = 2000.0
CAC_DOOR_THK = 60.0
CAC_DOOR_H = 2055.5
CAC_WEST_X0, CAC_WEST_X1 = 1800.0, 10000.0   # 8200 mm panel (aligned with Row B/D west end)
CAC_EAST_X0, CAC_EAST_X1 = 11400.0, 19800.0  # 8400 mm panel (aligned with Row B/D east end)
CAC_AISLES = [
    ("CAC-BC", "B / C", 7200.0),
    ("CAC-DE", "D / E", 12600.0),
]

# Sprinklers (F-101, A-301)
SPR_RADIUS = 25.0  # 50 mm diameter sprinkler head
SPR_CEIL_XS = [1500.0 + 3000.0 * i for i in range(9)]
SPR_CEIL_YS = [1500.0 + 3000.0 * j for j in range(7)]
# Relocated heads per F-101 Note 3 & Detail 2 (clear of Columns B2 and C2)
SPR_CEIL_RELOCATIONS = {
    (16500.0, 16500.0): (16425.0, 16500.0),
    (25500.0, 16500.0): (25500.0, 16425.0),
}
SPR_AISLE_Z_DEFLECTOR = 1890.0  # 110 mm below containment roof underside (+2000)
SPR_AISLE_XS = [
    2300.0, 4766.67, 7233.33, 9700.0,
    11900.0, 14366.67, 16833.33, 19300.0,
]

# MEP service entries & pathway sections (A-602, E-101, M-101)
SERVICE_ENTRY_X = 0.0
SERVICE_ENTRY_Y = 9900.0

CT_W = 683.0
CT_H = 127.0
BW_W = 128.0
BW_H = 147.0
CHW_BARE_OD = 114.3
CHW_INSUL_THK = 25.4
CHW_INSUL_OD = 168.3  # ASTM C585 jacket OD per M-101 Note 4
CHW_R = CHW_INSUL_OD / 2.0

# Coordinated MEP tiers (zero clashes, >= 300 mm CT-BW separation everywhere)
# - BW-1: Overhead tier (Z = 2640 .. 2787, mid = 2713.5)
#   * >= 2600 clear height (+40 mm margin)
#   * <= 3114.6 sprinkler standoff (787.6 mm below deflector >= 460 mm, +327.6 mm margin)
# - CT-1: Under-floor upper tier (Z = -250 .. -123, mid = -186.5)
#   * 88 mm clear below access-floor panel underside (-35 mm) >= 20 mm required
#   * 2763 mm vertical separation from BW-1 everywhere (>= 300 mm required)
# - CHW-1: Under-floor lower tier (Z = -600 .. -431.7, mid = -515.85)
#   * 181.7 mm clear below CT-1 (-250 mm), 300 mm clear above structural slab (-900 mm)
#   * Completely clear of overhead PDU 1800 mm dedicated space & sprinklers
Z_BW_BOT = 2640.0
Z_BW_MID = Z_BW_BOT + BW_H / 2.0
Z_CT_BOT = -250.0
Z_CT_MID = Z_CT_BOT + CT_H / 2.0
Z_CHW_MID = -515.85  # Z = -600.0 .. -431.7

# Horizontal routing coordinates (paired hot-aisle headers + south perimeter CHW header)
X_SPINE = 1350.0
Y_AB = 4500.0
Y_CD = 9900.0
Y_EF = 15300.0
Y_PERIM = 1200.0
X_END_AB = 17600.0
X_END_CD = 17600.0
X_END_EF = 18200.0
X_END_PERIM = 25200.0


# =============================================================================
# 2. DETERMINISTIC HELPERS & IFC GEOMETRY BUILDERS
# =============================================================================

def det_guid(key: str) -> str:
    """Return a deterministic IFC 22-character GlobalId from a string key."""
    digest = hashlib.md5(f"dc_model:hall_seed000_d000:{key}".encode("utf-8")).digest()
    return ifcopenshell.guid.compress(uuid.UUID(bytes=digest).hex)


def idx_to_col(idx: int) -> str:
    n = idx + 1
    out = ""
    while n > 0:
        n, r = divmod(n - 1, 26)
        out = chr(ord("A") + r) + out
    return out


def xy_to_tile(x_mm: float, y_mm: float) -> str:
    c = int(x_mm // TILE_PITCH)
    r = int(y_mm // TILE_PITCH) + 1
    return f"{idx_to_col(c)}{r:02d}"


def facing_rot_deg(facing: str) -> float:
    """Local -Y is equipment front (per A-602 Detail 5 & E-101 Detail 2)."""
    return 0.0 if facing == "SOUTH" else 180.0


class ModelBuilder:
    def __init__(self):
        self.model = ifcopenshell.api.project.create_file(version="IFC4")
        self.project = ifcopenshell.api.root.create_entity(
            self.model, ifc_class="IfcProject", name="Meridian Data Center - Data Hall 1"
        )
        self.project.GlobalId = det_guid("project")
        self.project.Description = "Coordinated 3D BIM model for Data Hall 1 (hall_seed000_d000)"

        # Millimetre project units
        ifcopenshell.api.unit.assign_unit(
            self.model, length={"is_metric": True, "raw": "MILLIMETRE"}
        )

        # Model geometric context
        self.ctx = ifcopenshell.api.context.add_context(self.model, context_type="Model")
        self.body = ifcopenshell.api.context.add_context(
            self.model,
            context_type="Model",
            context_identifier="Body",
            target_view="MODEL_VIEW",
            parent=self.ctx,
        )

        # Spatial hierarchy: Project -> Site -> Building -> BuildingStorey
        self.site = ifcopenshell.api.root.create_entity(
            self.model, ifc_class="IfcSite", name="Meridian Data Center"
        )
        self.site.GlobalId = det_guid("site")

        self.building = ifcopenshell.api.root.create_entity(
            self.model, ifc_class="IfcBuilding", name="Phase 1 - Data Hall 1"
        )
        self.building.GlobalId = det_guid("building")

        self.storey = ifcopenshell.api.root.create_entity(
            self.model, ifc_class="IfcBuildingStorey", name="Data Hall 1"
        )
        self.storey.GlobalId = det_guid("storey")
        self.storey.Elevation = 0.0

        self._assign_agg(self.project, [self.site], "agg:site")
        self._assign_agg(self.site, [self.building], "agg:building")
        self._assign_agg(self.building, [self.storey], "agg:storey")

        self.all_products = []

        # Project-level metadata Pset on BuildingStorey
        self.add_pset(
            self.storey,
            "Pset_DCM_Hall",
            {
                "RoomWidth_mm": ROOM_W,
                "RoomDepth_mm": ROOM_D,
                "TilePitch_mm": TILE_PITCH,
                "FinishedFloorElevation_mm": Z_FINISHED_FLOOR,
                "AccessFloorThickness_mm": Z_ACCESS_FLOOR_THK,
                "StructuralSlabElevation_mm": Z_STRUCTURAL_SLAB_TOP,
                "CeilingSoffitElevation_mm": Z_CEILING_SOFFIT,
                "MinClearHeight_mm": Z_MIN_CLEAR_HEIGHT,
                "SprinklerDeflectorElevation_mm": Z_SPRINKLER_DEFLECTOR,
                "SprinklerStandoff_mm": Z_SPRINKLER_STANDOFF,
            },
            key="pset:hall",
        )

    def _assign_agg(self, parent, children, key: str):
        rel = ifcopenshell.api.aggregate.assign_object(
            self.model, relating_object=parent, products=children
        )
        if rel is not None:
            rel.GlobalId = det_guid(key)

    def make_box_rep(self, w_mm: float, d_mm: float, h_mm: float):
        """Create a unique 2D-profile extruded box [ -w/2..w/2, -d/2..d/2, 0..h ] (WR11 compliant)."""
        pos2d = self.model.create_entity(
            "IfcAxis2Placement2D",
            Location=self.model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0)),
        )
        prof = self.model.create_entity(
            "IfcRectangleProfileDef",
            ProfileType="AREA",
            Position=pos2d,
            XDim=float(w_mm),
            YDim=float(d_mm),
        )
        pos3d = self.model.create_entity(
            "IfcAxis2Placement3D",
            Location=self.model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)),
        )
        direction = self.model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0))
        solid = self.model.create_entity(
            "IfcExtrudedAreaSolid",
            SweptArea=prof,
            Position=pos3d,
            ExtrudedDirection=direction,
            Depth=float(h_mm),
        )
        return self.model.create_entity(
            "IfcShapeRepresentation",
            ContextOfItems=self.body,
            RepresentationIdentifier="Body",
            RepresentationType="SweptSolid",
            Items=[solid],
        )

    def make_cyl_rep(self, r_mm: float, length_mm: float):
        """Create a unique 2D circle profile extruded along local +Z from 0 to length_mm (WR11 compliant)."""
        pos2d = self.model.create_entity(
            "IfcAxis2Placement2D",
            Location=self.model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0)),
        )
        prof = self.model.create_entity(
            "IfcCircleProfileDef",
            ProfileType="AREA",
            Position=pos2d,
            Radius=float(r_mm),
        )
        pos3d = self.model.create_entity(
            "IfcAxis2Placement3D",
            Location=self.model.create_entity("IfcCartesianPoint", Coordinates=(0.0, 0.0, 0.0)),
        )
        direction = self.model.create_entity("IfcDirection", DirectionRatios=(0.0, 0.0, 1.0))
        solid = self.model.create_entity(
            "IfcExtrudedAreaSolid",
            SweptArea=prof,
            Position=pos3d,
            ExtrudedDirection=direction,
            Depth=float(length_mm),
        )
        return self.model.create_entity(
            "IfcShapeRepresentation",
            ContextOfItems=self.body,
            RepresentationIdentifier="Body",
            RepresentationType="SweptSolid",
            Items=[solid],
        )

    def place_rot_z(self, elem, cx_mm: float, cy_mm: float, z0_mm: float, rot_z_deg: float = 0.0):
        """Place product at (cx, cy, z0) with rotation about Z. Translations in metres (is_si=True)."""
        if rot_z_deg == 0.0:
            c, s = 1.0, 0.0
        elif rot_z_deg == 180.0:
            c, s = -1.0, 0.0
        else:
            th = np.radians(rot_z_deg)
            c, s = float(np.cos(th)), float(np.sin(th))
        M = np.eye(4, dtype=float)
        M[0, 0] = c
        M[0, 1] = -s
        M[1, 0] = s
        M[1, 1] = c
        M[0, 3] = cx_mm / 1000.0
        M[1, 3] = cy_mm / 1000.0
        M[2, 3] = z0_mm / 1000.0
        ifcopenshell.api.geometry.edit_object_placement(
            self.model, product=elem, matrix=M, is_si=True
        )

    def place_pipe_axis(self, elem, start_xyz_mm, axis: str):
        """Orient local +Z of cylinder along global +X, +Y, or +Z starting at start_xyz_mm."""
        M = np.eye(4, dtype=float)
        if axis == "X":
            M[:3, 0] = [0.0, 0.0, -1.0]
            M[:3, 1] = [0.0, 1.0, 0.0]
            M[:3, 2] = [1.0, 0.0, 0.0]
        elif axis == "Y":
            M[:3, 0] = [1.0, 0.0, 0.0]
            M[:3, 1] = [0.0, 0.0, -1.0]
            M[:3, 2] = [0.0, 1.0, 0.0]
        elif axis == "Z":
            pass
        else:
            raise ValueError(f"Unsupported axis: {axis}")
        M[0, 3] = start_xyz_mm[0] / 1000.0
        M[1, 3] = start_xyz_mm[1] / 1000.0
        M[2, 3] = start_xyz_mm[2] / 1000.0
        ifcopenshell.api.geometry.edit_object_placement(
            self.model, product=elem, matrix=M, is_si=True
        )

    def add_pset(self, product, pset_name: str, props: dict, key: str):
        pset = ifcopenshell.api.pset.add_pset(self.model, product=product, name=pset_name)
        pset.GlobalId = det_guid(key)
        # Assign deterministic GlobalId to the relationship as well
        for rel in self.model.get_inverse(pset):
            if rel.is_a("IfcRelDefinesByProperties"):
                rel.GlobalId = det_guid(f"rel:{key}")
        ifcopenshell.api.pset.edit_pset(self.model, pset=pset, properties=props)
        return pset

    def create_product(
        self,
        ifc_class: str,
        name: str,
        predefined_type: str,
        object_type: str | None = None,
        tag: str | None = None,
        guid_key: str | None = None,
    ):
        elem = ifcopenshell.api.root.create_entity(
            self.model,
            ifc_class=ifc_class,
            name=name,
            predefined_type=predefined_type,
        )
        elem.GlobalId = det_guid(guid_key or f"{ifc_class}:{name}")
        if predefined_type == "USERDEFINED":
            assert object_type is not None, f"ObjectType required for USERDEFINED {name}"
            elem.ObjectType = object_type
        if tag is not None:
            elem.Tag = tag
        self.all_products.append(elem)
        return elem

    def connect_segments(self, elem_a, elem_b, key: str):
        rel = self.model.create_entity(
            "IfcRelConnectsElements",
            GlobalId=det_guid(f"conn:{key}"),
            RelatingElement=elem_a,
            RelatedElement=elem_b,
        )
        return rel

    def finalize_spatial_and_systems(self, systems_map: dict):
        # Directly create deterministic IfcRelContainedInSpatialStructure (avoids set iteration order)
        self.model.create_entity(
            "IfcRelContainedInSpatialStructure",
            GlobalId=det_guid("spatial:storey_contents"),
            RelatedElements=tuple(self.all_products),
            RelatingStructure=self.storey,
        )

        for sys_name, (predef, products) in systems_map.items():
            sys_ent = ifcopenshell.api.system.add_system(
                self.model, ifc_class="IfcDistributionSystem"
            )
            sys_ent.GlobalId = det_guid(f"system:{sys_name}")
            sys_ent.Name = sys_name
            sys_ent.PredefinedType = predef
            self.model.create_entity(
                "IfcRelAssignsToGroup",
                GlobalId=det_guid(f"rel:system:{sys_name}"),
                RelatedObjects=tuple(products),
                RelatingGroup=sys_ent,
            )


# =============================================================================
# 3. BUILD HALL COORDINATION BACKGROUND
# =============================================================================

def build_background(b: ModelBuilder):
    # --- 3.1 Access Floor, Structural Slab, Ceiling Slab ---
    access_floor = b.create_product(
        "IfcSlab", "AccessFloor", predefined_type="FLOOR", tag="AF-01"
    )
    ifcopenshell.api.geometry.assign_representation(
        b.model, product=access_floor, representation=b.make_box_rep(ROOM_W, ROOM_D, Z_ACCESS_FLOOR_THK)
    )
    b.place_rot_z(access_floor, ROOM_W / 2.0, ROOM_D / 2.0, Z_ACCESS_FLOOR_BOT, 0.0)
    b.add_pset(
        access_floor,
        "Pset_DCM_AccessFloor",
        {
            "PanelThickness_mm": Z_ACCESS_FLOOR_THK,
            "TopElevation_mm": Z_FINISHED_FLOOR,
            "UndersideElevation_mm": Z_ACCESS_FLOOR_BOT,
            "PlenumClearDepth_mm": abs(Z_STRUCTURAL_SLAB_TOP - Z_ACCESS_FLOOR_BOT),
            "UnderFloorTrayClearance_mm": Z_UNDERFLOOR_PANEL_CLEAR,
            "TilePitch_mm": TILE_PITCH,
        },
        key="pset:AccessFloor",
    )

    struct_slab = b.create_product(
        "IfcSlab", "StructuralSlab", predefined_type="BASESLAB", tag="SLAB-STRUCT"
    )
    ifcopenshell.api.geometry.assign_representation(
        b.model, product=struct_slab, representation=b.make_box_rep(ROOM_W, ROOM_D, Z_STRUCTURAL_SLAB_THK)
    )
    b.place_rot_z(
        struct_slab, ROOM_W / 2.0, ROOM_D / 2.0, Z_STRUCTURAL_SLAB_TOP - Z_STRUCTURAL_SLAB_THK, 0.0
    )

    ceil_slab = b.create_product(
        "IfcSlab", "CeilingSlab", predefined_type="ROOF", tag="SLAB-CEIL"
    )
    ifcopenshell.api.geometry.assign_representation(
        b.model, product=ceil_slab, representation=b.make_box_rep(ROOM_W, ROOM_D, Z_CEILING_SLAB_THK)
    )
    b.place_rot_z(ceil_slab, ROOM_W / 2.0, ROOM_D / 2.0, Z_CEILING_SOFFIT, 0.0)

    # --- 3.2 Structural Columns (6) ---
    for name, gx, gy, cx, cy in STRUCTURAL_COLUMNS:
        col = b.create_product("IfcColumn", name, predefined_type="COLUMN", tag=name)
        ifcopenshell.api.geometry.assign_representation(
            b.model, product=col, representation=b.make_box_rep(COL_SIZE, COL_SIZE, COL_HEIGHT)
        )
        b.place_rot_z(col, cx, cy, 0.0, 0.0)
        b.add_pset(
            col,
            "Pset_DCM_Column",
            {
                "GridX": gx,
                "GridY": gy,
                "CenterX_mm": cx,
                "CenterY_mm": cy,
                "Width_mm": COL_SIZE,
                "Depth_mm": COL_SIZE,
                "Height_mm": COL_HEIGHT,
            },
            key=f"pset:{name}",
        )

    # --- 3.3 Server & Distributor Cabinets (128) + In-Row CRAHs (18) ---
    for row_id, y_center, facing, west_seq, east_seq in ROW_SPECS:
        rot = facing_rot_deg(facing)
        rack_num = 0
        crah_num = 0
        bay_idx = 0

        for start_x, seq in [(ROW_WEST_START_X, west_seq), (CROSS_AISLE_EAST_X, east_seq)]:
            x = start_x
            for kind, count in seq:
                w = CAB_WIDTHS[kind]
                for _ in range(count):
                    bay_idx += 1
                    cx = x + w / 2.0
                    y_sw = y_center - CAB_DEPTH / 2.0
                    tile = xy_to_tile(x, y_sw)

                    if kind in ("C1", "N1"):
                        rack_num += 1
                        tag = f"RACK-{row_id}{rack_num:02d}"
                        rack = b.create_product(
                            "IfcFurniture",
                            tag,
                            predefined_type="USERDEFINED",
                            object_type="Rack",
                            tag=tag,
                        )
                        ifcopenshell.api.geometry.assign_representation(
                            b.model,
                            product=rack,
                            representation=b.make_box_rep(w, CAB_DEPTH, CAB_HEIGHT),
                        )
                        b.place_rot_z(rack, cx, y_center, 0.0, rot)
                        b.add_pset(
                            rack,
                            "Pset_DCM_Rack",
                            {
                                "Row": row_id,
                                "BayIndex": bay_idx,
                                "CabinetType": kind,
                                "RackUnits": 42,
                                "Width_mm": w,
                                "Depth_mm": CAB_DEPTH,
                                "Height_mm": CAB_HEIGHT,
                                "FrontFacing": facing,
                                "PowerCapacity_kW": 8.0,
                                "MaxLoad_kg": 1363.0,
                                "TileAddress": tile,
                            },
                            key=f"pset:{tag}",
                        )
                    elif kind == "CU":
                        crah_num += 1
                        tag = f"CRAH-{row_id}{crah_num:02d}"
                        crah = b.create_product(
                            "IfcUnitaryEquipment",
                            tag,
                            predefined_type="AIRHANDLER",
                            tag=tag,
                        )
                        ifcopenshell.api.geometry.assign_representation(
                            b.model,
                            product=crah,
                            representation=b.make_box_rep(w, CAB_DEPTH, CAB_HEIGHT),
                        )
                        b.place_rot_z(crah, cx, y_center, 0.0, rot)
                        b.add_pset(
                            crah,
                            "Pset_DCM_CRAH",
                            {
                                "Placement": "IN_ROW",
                                "Row": row_id,
                                "Width_mm": w,
                                "Depth_mm": CAB_DEPTH,
                                "Height_mm": CAB_HEIGHT,
                                "Capacity_kW": 50.0,
                                "Airflow_m3h": 9000.0,
                                "FrontFacing": facing,
                                "ChilledWaterBranch": "DN50",
                                "TileAddress": tile,
                            },
                            key=f"pset:{tag}",
                        )
                    x += w

    # --- 3.4 Perimeter CRAHs (4) ---
    for tag, tile, x_sw, y_sw in PERIMETER_CRAHS:
        cx = x_sw + PERIM_CRAH_W / 2.0
        cy = y_sw + PERIM_CRAH_D / 2.0
        crah = b.create_product(
            "IfcUnitaryEquipment", tag, predefined_type="AIRHANDLER", tag=tag
        )
        ifcopenshell.api.geometry.assign_representation(
            b.model,
            product=crah,
            representation=b.make_box_rep(PERIM_CRAH_W, PERIM_CRAH_D, PERIM_CRAH_H),
        )
        b.place_rot_z(crah, cx, cy, 0.0, facing_rot_deg("NORTH"))
        b.add_pset(
            crah,
            "Pset_DCM_CRAH",
            {
                "Placement": "PERIMETER",
                "Row": "PERIMETER",
                "Width_mm": PERIM_CRAH_W,
                "Depth_mm": PERIM_CRAH_D,
                "Height_mm": PERIM_CRAH_H,
                "Capacity_kW": 100.0,
                "Airflow_m3h": 20000.0,
                "FrontFacing": "NORTH",
                "ChilledWaterBranch": "DN100",
                "TileAddress": tile,
            },
            key=f"pset:{tag}",
        )

    # --- 3.5 Power Distribution Units (6) ---
    for tag, serves_row, tile, x_sw, y_sw, facing in PDU_SPECS:
        cx = x_sw + PDU_W / 2.0
        cy = y_sw + PDU_D / 2.0
        pdu = b.create_product(
            "IfcElectricDistributionBoard",
            tag,
            predefined_type="DISTRIBUTIONBOARD",
            tag=tag,
        )
        ifcopenshell.api.geometry.assign_representation(
            b.model, product=pdu, representation=b.make_box_rep(PDU_W, PDU_D, PDU_H)
        )
        b.place_rot_z(pdu, cx, cy, 0.0, facing_rot_deg(facing))
        b.add_pset(
            pdu,
            "Pset_DCM_PDU",
            {
                "ServesRow": serves_row,
                "TileAddress": tile,
                "Width_mm": PDU_W,
                "Depth_mm": PDU_D,
                "Height_mm": PDU_H,
                "Rating_kVA": 225.0,
                "FrontFacing": facing,
                "WorkingSpaceFront_mm": 900.0,
                "DedicatedSpaceAbove_mm": 1800.0,
            },
            key=f"pset:{tag}",
        )

    # --- 3.6 Cold-Aisle Containment (2 aisles: 4 roof panels + 8 end doors) ---
    for aisle_tag, rows_contained, yc in CAC_AISLES:
        # Roof panels (West and East of cross aisle)
        for side, x0, x1 in [("West", CAC_WEST_X0, CAC_WEST_X1), ("East", CAC_EAST_X0, CAC_EAST_X1)]:
            length = x1 - x0
            rname = f"{aisle_tag}-Roof-{side}"
            roof = b.create_product(
                "IfcBuildingElementProxy",
                rname,
                predefined_type="USERDEFINED",
                object_type="ContainmentRoof",
                tag=rname,
            )
            ifcopenshell.api.geometry.assign_representation(
                b.model,
                product=roof,
                representation=b.make_box_rep(length, CAC_ROOF_W, CAC_ROOF_THK),
            )
            b.place_rot_z(roof, (x0 + x1) / 2.0, yc, CAC_ROOF_Z_BOT, 0.0)
            b.add_pset(
                roof,
                "Pset_DCM_Containment",
                {
                    "Aisle": aisle_tag,
                    "RowsContained": rows_contained,
                    "Component": "Roof",
                    "Section": side,
                    "Length_mm": length,
                    "Width_mm": CAC_ROOF_W,
                    "Thickness_mm": CAC_ROOF_THK,
                    "UndersideElevation_mm": CAC_ROOF_Z_BOT,
                },
                key=f"pset:{rname}",
            )

        # 4 End doors per aisle, placed flush outside roof ends (0 mm overlap with roof/racks)
        door_positions = [
            ("W1", CAC_WEST_X0 - CAC_DOOR_THK / 2.0),
            ("W2", CAC_WEST_X1 + CAC_DOOR_THK / 2.0),
            ("E1", CAC_EAST_X0 - CAC_DOOR_THK / 2.0),
            ("E2", CAC_EAST_X1 + CAC_DOOR_THK / 2.0),
        ]
        for did, door_cx in door_positions:
            dname = f"{aisle_tag}-Door-{did}"
            door = b.create_product(
                "IfcDoor",
                dname,
                predefined_type="USERDEFINED",
                object_type="ContainmentDoor",
                tag=dname,
            )
            door.OverallHeight = CAC_DOOR_H
            door.OverallWidth = CAC_ROOF_W
            ifcopenshell.api.geometry.assign_representation(
                b.model,
                product=door,
                representation=b.make_box_rep(CAC_DOOR_THK, CAC_ROOF_W, CAC_DOOR_H),
            )
            b.place_rot_z(door, door_cx, yc, 0.0, 0.0)
            b.add_pset(
                door,
                "Pset_DCM_Containment",
                {
                    "Aisle": aisle_tag,
                    "RowsContained": rows_contained,
                    "Component": "EndDoor",
                    "Section": did,
                    "Width_mm": CAC_ROOF_W,
                    "Thickness_mm": CAC_DOOR_THK,
                    "Height_mm": CAC_DOOR_H,
                },
                key=f"pset:{dname}",
            )

    # --- 3.7 Sprinkler Heads (63 ceiling + 16 in-aisle = 79 heads) ---
    sprinkler_elems = []
    ceil_h = Z_CEILING_SOFFIT - Z_SPRINKLER_DEFLECTOR  # 25.4 mm
    ceil_idx = 0
    for ny in SPR_CEIL_YS:
        for nx in SPR_CEIL_XS:
            ceil_idx += 1
            relocated = (nx, ny) in SPR_CEIL_RELOCATIONS
            sx, sy = SPR_CEIL_RELOCATIONS.get((nx, ny), (nx, ny))
            sname = f"SPR-C{ceil_idx:02d}"
            spr = b.create_product(
                "IfcFireSuppressionTerminal",
                sname,
                predefined_type="SPRINKLER",
                tag=sname,
            )
            ifcopenshell.api.geometry.assign_representation(
                b.model, product=spr, representation=b.make_cyl_rep(SPR_RADIUS, ceil_h)
            )
            b.place_rot_z(spr, sx, sy, Z_SPRINKLER_DEFLECTOR, 0.0)
            b.add_pset(
                spr,
                "Pset_DCM_Sprinkler",
                {
                    "LocationType": "CEILING",
                    "Orientation": "PENDENT",
                    "DeflectorElevation_mm": Z_SPRINKLER_DEFLECTOR,
                    "StandoffClearance_mm": Z_SPRINKLER_STANDOFF,
                    "MaxProtectionArea_m2": 20.9,
                    "MaxSpacing_mm": 4600.0,
                    "Relocated": relocated,
                },
                key=f"pset:{sname}",
            )
            sprinkler_elems.append(spr)

    aisle_h = CAC_ROOF_Z_BOT - SPR_AISLE_Z_DEFLECTOR  # 110.0 mm
    aisle_idx = 0
    for aisle_tag, _, yc in CAC_AISLES:
        for sx in SPR_AISLE_XS:
            aisle_idx += 1
            sname = f"SPR-A{aisle_idx:02d}"
            spr = b.create_product(
                "IfcFireSuppressionTerminal",
                sname,
                predefined_type="SPRINKLER",
                tag=sname,
            )
            ifcopenshell.api.geometry.assign_representation(
                b.model, product=spr, representation=b.make_cyl_rep(SPR_RADIUS, aisle_h)
            )
            b.place_rot_z(spr, sx, yc, SPR_AISLE_Z_DEFLECTOR, 0.0)
            b.add_pset(
                spr,
                "Pset_DCM_Sprinkler",
                {
                    "LocationType": "IN_AISLE",
                    "Aisle": aisle_tag,
                    "Orientation": "PENDENT",
                    "DeflectorElevation_mm": SPR_AISLE_Z_DEFLECTOR,
                    "StandoffClearance_mm": Z_SPRINKLER_STANDOFF,
                    "Relocated": False,
                },
                key=f"pset:{sname}",
            )
            sprinkler_elems.append(spr)

    return sprinkler_elems


# =============================================================================
# 4. BUILD COORDINATED MEP SERVICES (CT-1, BW-1, CHW-1)
# =============================================================================

def add_rect_segment(
    b: ModelBuilder,
    ifc_class: str,
    predefined_type: str,
    name: str,
    service: str,
    pathway_tag: str,
    zone: str,
    p0: tuple[float, float],
    p1: tuple[float, float],
    width_mm: float,
    height_mm: float,
    z_bot_mm: float,
):
    """Add an axis-aligned rectangular MEP segment between p0 and p1 in XY at [z_bot, z_bot+H]."""
    x0, y0 = p0
    x1, y1 = p1
    if abs(y1 - y0) < 1e-6:
        axis = "X"
        length = abs(x1 - x0)
        box_x, box_y = length, width_mm
        cx, cy = (x0 + x1) / 2.0, y0
    elif abs(x1 - x0) < 1e-6:
        axis = "Y"
        length = abs(y1 - y0)
        box_x, box_y = width_mm, length
        cx, cy = x0, (y0 + y1) / 2.0
    else:
        raise ValueError(f"Non-axis-aligned segment {name}: {p0} -> {p1}")

    elem = b.create_product(ifc_class, name, predefined_type=predefined_type, tag=name)
    ifcopenshell.api.geometry.assign_representation(
        b.model, product=elem, representation=b.make_box_rep(box_x, box_y, height_mm)
    )
    b.place_rot_z(elem, cx, cy, z_bot_mm, 0.0)
    b.add_pset(
        elem,
        "Pset_DCM_Pathway",
        {
            "Service": service,
            "PathwayTag": pathway_tag,
            "Zone": zone,
            "Axis": axis,
            "Length_mm": round(length, 3),
            "Width_mm": width_mm,
            "Height_mm": height_mm,
            "BottomElevation_mm": z_bot_mm,
            "CenterlineElevation_mm": z_bot_mm + height_mm / 2.0,
            "TopElevation_mm": z_bot_mm + height_mm,
        },
        key=f"pset:{name}",
    )
    return elem


def add_pipe_segment(
    b: ModelBuilder,
    name: str,
    zone: str,
    p0: tuple[float, float],
    p1: tuple[float, float],
    z_mid_mm: float,
):
    """Add an axis-aligned circular CHW pipe segment (insulated OD 168.3 mm) from p0 to p1."""
    x0, y0 = p0
    x1, y1 = p1
    if abs(y1 - y0) < 1e-6:
        axis = "X"
        sx, ex = (x0, x1) if x0 <= x1 else (x1, x0)
        length = ex - sx
        start_xyz = (sx, y0, z_mid_mm)
    elif abs(x1 - x0) < 1e-6:
        axis = "Y"
        sy, ey = (y0, y1) if y0 <= y1 else (y1, y0)
        length = ey - sy
        start_xyz = (x0, sy, z_mid_mm)
    else:
        raise ValueError(f"Non-axis-aligned pipe {name}: {p0} -> {p1}")

    elem = b.create_product("IfcPipeSegment", name, predefined_type="RIGIDSEGMENT", tag=name)
    ifcopenshell.api.geometry.assign_representation(
        b.model, product=elem, representation=b.make_cyl_rep(CHW_R, length)
    )
    b.place_pipe_axis(elem, start_xyz, axis)
    b.add_pset(
        elem,
        "Pset_DCM_Pathway",
        {
            "Service": "ChilledWater",
            "PathwayTag": "CHW-1",
            "Zone": zone,
            "Axis": axis,
            "Length_mm": round(length, 3),
            "NominalDiameter_mm": 100.0,
            "BareOD_mm": CHW_BARE_OD,
            "InsulationThickness_mm": CHW_INSUL_THK,
            "OuterDiameter_mm": CHW_INSUL_OD,
            "BottomElevation_mm": round(z_mid_mm - CHW_R, 3),
            "CenterlineElevation_mm": round(z_mid_mm, 3),
            "TopElevation_mm": round(z_mid_mm + CHW_R, 3),
        },
        key=f"pset:{name}",
    )
    return elem


def build_mep_routes(b: ModelBuilder):
    # --- 4.1 Power Busway (BW-1) — OVERHEAD (Z = 2640 .. 2787 mm) ---
    # Flush face-to-face joints at X = X_SPINE ± BW_W/2 -> 0.0 mm overlap, 0.0 mm gap
    bw_hw = BW_W / 2.0
    bw_spine = add_rect_segment(
        b, "IfcCableSegment", "BUSBARSEGMENT", "BW-Spine",
        "Power", "BW-1", "OVERHEAD",
        (X_SPINE, Y_AB - bw_hw), (X_SPINE, Y_EF + bw_hw),
        BW_W, BW_H, Z_BW_BOT,
    )
    bw_entry = add_rect_segment(
        b, "IfcCableSegment", "BUSBARSEGMENT", "BW-Entry",
        "Power", "BW-1", "OVERHEAD",
        (SERVICE_ENTRY_X, SERVICE_ENTRY_Y), (X_SPINE - bw_hw, SERVICE_ENTRY_Y),
        BW_W, BW_H, Z_BW_BOT,
    )
    bw_ab = add_rect_segment(
        b, "IfcCableSegment", "BUSBARSEGMENT", "BW-Branch-AB",
        "Power", "BW-1", "OVERHEAD",
        (X_SPINE + bw_hw, Y_AB), (X_END_AB, Y_AB),
        BW_W, BW_H, Z_BW_BOT,
    )
    bw_cd = add_rect_segment(
        b, "IfcCableSegment", "BUSBARSEGMENT", "BW-Branch-CD",
        "Power", "BW-1", "OVERHEAD",
        (X_SPINE + bw_hw, Y_CD), (X_END_CD, Y_CD),
        BW_W, BW_H, Z_BW_BOT,
    )
    bw_ef = add_rect_segment(
        b, "IfcCableSegment", "BUSBARSEGMENT", "BW-Branch-EF",
        "Power", "BW-1", "OVERHEAD",
        (X_SPINE + bw_hw, Y_EF), (X_END_EF, Y_EF),
        BW_W, BW_H, Z_BW_BOT,
    )
    bw_elems = [bw_entry, bw_spine, bw_ab, bw_cd, bw_ef]
    for seg in [bw_entry, bw_ab, bw_cd, bw_ef]:
        b.connect_segments(bw_spine, seg, f"{bw_spine.Name}-{seg.Name}")

    # --- 4.2 Telecom Cable Tray (CT-1) — UNDER-FLOOR (Z = -250 .. -123 mm) ---
    # Flush face-to-face joints at X = X_SPINE ± CT_W/2 -> 0.0 mm overlap, 0.0 mm gap
    ct_hw = CT_W / 2.0
    ct_spine = add_rect_segment(
        b, "IfcCableCarrierSegment", "CABLETRAYSEGMENT", "CT-Spine",
        "Telecom", "CT-1", "UNDER_FLOOR",
        (X_SPINE, Y_AB - ct_hw), (X_SPINE, Y_EF + ct_hw),
        CT_W, CT_H, Z_CT_BOT,
    )
    ct_entry = add_rect_segment(
        b, "IfcCableCarrierSegment", "CABLETRAYSEGMENT", "CT-Entry",
        "Telecom", "CT-1", "UNDER_FLOOR",
        (SERVICE_ENTRY_X, SERVICE_ENTRY_Y), (X_SPINE - ct_hw, SERVICE_ENTRY_Y),
        CT_W, CT_H, Z_CT_BOT,
    )
    ct_ab = add_rect_segment(
        b, "IfcCableCarrierSegment", "CABLETRAYSEGMENT", "CT-Branch-AB",
        "Telecom", "CT-1", "UNDER_FLOOR",
        (X_SPINE + ct_hw, Y_AB), (X_END_AB, Y_AB),
        CT_W, CT_H, Z_CT_BOT,
    )
    ct_cd = add_rect_segment(
        b, "IfcCableCarrierSegment", "CABLETRAYSEGMENT", "CT-Branch-CD",
        "Telecom", "CT-1", "UNDER_FLOOR",
        (X_SPINE + ct_hw, Y_CD), (X_END_CD, Y_CD),
        CT_W, CT_H, Z_CT_BOT,
    )
    ct_ef = add_rect_segment(
        b, "IfcCableCarrierSegment", "CABLETRAYSEGMENT", "CT-Branch-EF",
        "Telecom", "CT-1", "UNDER_FLOOR",
        (X_SPINE + ct_hw, Y_EF), (X_END_EF, Y_EF),
        CT_W, CT_H, Z_CT_BOT,
    )
    ct_elems = [ct_entry, ct_spine, ct_ab, ct_cd, ct_ef]
    for seg in [ct_entry, ct_ab, ct_cd, ct_ef]:
        b.connect_segments(ct_spine, seg, f"{ct_spine.Name}-{seg.Name}")

    # --- 4.3 Chilled-Water Pipe (CHW-1) — UNDER-FLOOR (Z = -600 .. -431.7 mm) ---
    # Flush tangent joints at X = X_SPINE ± CHW_R -> 0.0 mm overlap, 0.0 mm gap
    chw_spine = add_pipe_segment(
        b, "CHW-Spine", "UNDER_FLOOR",
        (X_SPINE, Y_PERIM - CHW_R), (X_SPINE, Y_EF + CHW_R), Z_CHW_MID,
    )
    chw_entry = add_pipe_segment(
        b, "CHW-Entry", "UNDER_FLOOR",
        (SERVICE_ENTRY_X, SERVICE_ENTRY_Y), (X_SPINE - CHW_R, SERVICE_ENTRY_Y), Z_CHW_MID,
    )
    chw_perim = add_pipe_segment(
        b, "CHW-Branch-Perimeter", "UNDER_FLOOR",
        (X_SPINE + CHW_R, Y_PERIM), (X_END_PERIM, Y_PERIM), Z_CHW_MID,
    )
    chw_ab = add_pipe_segment(
        b, "CHW-Branch-AB", "UNDER_FLOOR",
        (X_SPINE + CHW_R, Y_AB), (X_END_AB, Y_AB), Z_CHW_MID,
    )
    chw_cd = add_pipe_segment(
        b, "CHW-Branch-CD", "UNDER_FLOOR",
        (X_SPINE + CHW_R, Y_CD), (X_END_CD, Y_CD), Z_CHW_MID,
    )
    chw_ef = add_pipe_segment(
        b, "CHW-Branch-EF", "UNDER_FLOOR",
        (X_SPINE + CHW_R, Y_EF), (X_END_EF, Y_EF), Z_CHW_MID,
    )
    chw_elems = [chw_entry, chw_spine, chw_perim, chw_ab, chw_cd, chw_ef]
    for seg in [chw_entry, chw_perim, chw_ab, chw_cd, chw_ef]:
        b.connect_segments(chw_spine, seg, f"{chw_spine.Name}-{seg.Name}")

    return ct_elems, bw_elems, chw_elems


# =============================================================================
# 5. DRAWING-NOTE RECONCILIATION LOG (OPTIONAL DIAGNOSTIC SIDE FILE)
# =============================================================================

def write_reconciliation_log(ifc_out_path: str):
    log = {
        "project": "Meridian Data Center - Phase 1 - Data Hall 1 (hall_seed000_d000)",
        "sheets_reconciled": ["A-101", "A-301", "A-601", "A-602", "M-101", "E-101", "F-101"],
        "notes": [
            {
                "sheet": "A-101",
                "item": "Room internal footprint & access-floor tile grid",
                "value_mm": {"width": 27000, "depth": 21000, "tile_pitch": 600},
                "application": "Origin (0,0,0) at SW internal corner at finished floor; 45 x 35 tiles.",
            },
            {
                "sheet": "A-101 / A-301",
                "item": "Structural column grid & dimensions",
                "value_mm": {"grid_x": [8400, 16800, 25200], "grid_y": [8400, 16800], "section": [600, 600], "height": 3600},
                "application": "6 columns from FF (0) to soffit (+3600); all MEP routes clear of column XY footprints.",
            },
            {
                "sheet": "A-101 / A-601",
                "item": "Cabinet rows, cross aisle & in-row CRAHs",
                "value_mm": {"row_west_x": 1800, "cross_aisle_east_x": 11400, "row_y": [3000, 6000, 8400, 11400, 13800, 16800], "C1": [600, 1200, 2000], "N1": [800, 1200, 2000], "CU": [600, 1200, 2000]},
                "application": "119 C1 + 9 N1 = 128 racks and 18 in-row CRAHs accumulated west-to-east with common cross-aisle east edge at X=11400.",
            },
            {
                "sheet": "A-101 / A-601 / E-101",
                "item": "PDUs & NEC 110.26 working/dedicated spaces",
                "value_mm": {"plan": [762, 813], "height": 1959, "working_space_front": 900, "dedicated_space_above": 1800, "east_clearance_row_f": 4238},
                "application": "6 PDUs placed flush with served row front at row_end_x + 1800; CHW routed under-floor and horizontally clear of all PDUs.",
            },
            {
                "sheet": "A-101 / A-601 / M-101",
                "item": "Perimeter CRAH gallery",
                "value_mm": {"plan": [1200, 900], "height": 2000, "x_sw": [600, 9000, 16800, 25200], "y_sw": 0},
                "application": "4 perimeter CRAHs facing NORTH served by under-floor CHW south header at Y=1200.",
            },
            {
                "sheet": "A-301 / A-602",
                "item": "Vertical datums & pathway budget",
                "value_mm": {"finished_floor": 0, "access_floor_thk": 35, "structural_slab": -900, "underfloor_panel_clear": 20, "min_clear_height": 2600, "ceiling_soffit": 3600, "sprinkler_deflector": 3574.6, "sprinkler_standoff": 460},
                "application": "BW-1 overhead at Z=2640..2787 (787.6 mm below ceiling deflectors); CT-1 under-floor at Z=-250..-123 (88 mm clear under panel); CHW-1 under-floor at Z=-600..-431.7.",
            },
            {
                "sheet": "A-101 / A-301 / A-602",
                "item": "Cold-aisle containment (CAC-BC, CAC-DE)",
                "value_mm": {"roof_width": 1400, "roof_thk": 55.5, "roof_underside": 2000, "door_thk": 60, "door_height": 2055.5},
                "application": "2 roof panels (8200 mm west, 8400 mm east) and 4 end doors per contained aisle with 0 mm solid overlap and 1280 mm (>= 1200 mm) clear cross aisle between doors.",
            },
            {
                "sheet": "F-101 / A-301",
                "item": "Sprinkler grid & in-aisle heads",
                "value_mm": {"ceiling_count": 63, "in_aisle_count": 16, "grid_start": 1500, "grid_pitch": 3000, "in_aisle_deflector": 1890, "relocated_heads": [[16425, 16500], [25500, 16425]]},
                "application": "63 ceiling heads (2 relocated 75 mm clear of Columns B2 and C2) + 16 in-aisle heads beneath containment roofs.",
            },
            {
                "sheet": "A-602 / E-101 / M-101",
                "item": "Pathway cross-sections & separation",
                "value_mm": {"CT-1": [683, 127], "BW-1": [128, 147], "CHW-1_bare_od": 114.3, "CHW-1_insul_thk": 25.4, "CHW-1_jacket_od": 168.3, "tray_busway_sep_min": 300, "entry_xy": [0, 9900]},
                "application": "Achieved CT-BW vertical separation = 2763 mm (>= 300 mm everywhere); CHW modeled at full ASTM C585 insulated OD 168.3 mm.",
            },
        ],
    }
    out_dir = os.path.dirname(os.path.abspath(ifc_out_path))
    recon_path = os.path.join(out_dir, "reconciliation.json")
    with open(recon_path, "w", encoding="utf-8") as f:
        json.dump(log, f, indent=2)


# =============================================================================
# 6. MAIN ENTRY POINT
# =============================================================================

def main():
    out_path = sys.argv[1] if len(sys.argv) > 1 else "output/model.ifc"
    out_dir = os.path.dirname(os.path.abspath(out_path))
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)

    b = ModelBuilder()
    sprinklers = build_background(b)
    ct_elems, bw_elems, chw_elems = build_mep_routes(b)

    b.finalize_spatial_and_systems(
        {
            "Telecom": ("DATA", ct_elems),
            "Power": ("ELECTRICAL", bw_elems),
            "ChilledWater": ("CHILLEDWATER", chw_elems),
            "FireProtection": ("FIREPROTECTION", sprinklers),
        }
    )

    # Stabilize header timestamp for deterministic output
    b.model.header.file_name.time_stamp = "2026-07-27T00:00:00"
    b.model.header.file_name.name = os.path.basename(out_path)
    b.model.write(out_path)
    write_reconciliation_log(out_path)


if __name__ == "__main__":
    main()
