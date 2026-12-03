### Deliverable
- **`submission/model.ifc`**: valid IFC4 STEP text (`166` sequential entities, `10,896` bytes, pure ASCII/LF, SI `METRE` length unit, unique 22-character IFC GlobalIds). Contains `IfcProject` → `IfcSite` (`DCD_Networks`) → all 7 program `IfcBuilding` solids (`DH_P1`, `DH_P2`, `SUB`, `GEN`, `CTP`, `BRM`, `RET`) with `Body`/`SweptSolid` `IfcExtrudedAreaSolid` geometry, `IfcBuildingStorey` aggregations, and `DCD_Layout` property sets.

### Requirements Audited (Re-verified Directly by Parsing `submission/model.ifc`)
1. **IFC4 / Extraction / Semantic Gates**: STEP syntax, `FILE_SCHEMA(('IFC4'))`, single `IfcProject`, `METRE` units, scene extent `272 m × 239 m` (within parcel, `<< 5×`), simple CCW non-self-intersecting polygons with positive solid volumes, no `BoundingBox` representations, `RET` extruded over `z ∈ [-0.3, 0.0]` (`max Z = 0.0`), distinct storey elevations inside each solid with ground storey at `0.0`, exact `HeightM` and `GrossFloorAreaM2` (`0.00%` error vs `1%` tolerance), and valid `DCD_Networks` JSON.
2. **Program & Geometry**: All 7 required IDs/types/phases present, strictly inside `[0,320] × [0,280]`, pairwise disjoint (min clearance `4.0 m`), all `area ≥ min_area_m2`, `DH_P1`/`DH_P2` aspect ratios `1.27` / `1.17` (`≤ 2.5`), segments `≥ 36.0 m` (`≥ 0.5 m`).
3. **All 17 Binding Requirements (verified independently for Phase 1 standalone and Full Build-out)**:
   - Setbacks `≥ 20.0 m` (`≥ 18 m`, even for exempt `BRM`/`RET`); lot coverage `7.83%` P1 / `13.03%` Full (`≤ 15.1%`).
   - Single continuous roadway (`RD_P1`, `width_m = 6.0`, `338.1 m`) from single south frontage entrance `(180.0, 0.0)` (`0.0 m ≤ 2 m`), serving all 5 occupied/hazardous structures within `14.0 m` (`≤ 18 m`) with `≥ 4.0 m` road-edge clearance to every building.
   - Hazard separation `GEN` to occupied structures `≥ 30.0 m` (`≥ 28 m`).
   - `WET1`/`WET2` buffers: buildings `≥ 10.0 m`, road edge `≥ 14.9 m` (`≥ 8 m`).
   - Stormwater retention `RET`: `2,400 m²` vs `1,617 m²` required (`11.8%` of impervious area; also exceeds `1,747 m²` if `BRM` is included).
   - Noise (`R1`, `R2`): `36.66 / 38.44 dB(A)` in Phase 1 and `37.13 / 38.46 dB(A)` at full build-out (`≤ 42.35 dB(A)`); also `≤ 38.5 dB(A)` under both 2D and 3D distances with `BRM`-only barrier credit.
   - Visual screening of `GEN` (`eye = 1.7 m`): all 261 sampled 3D surface points on all 4 vertical faces and roof blocked from both `R1` and `R2` by `BRM` alone with `≥ +6.63 m` vertical margin.
   - MV network & graph: `MV_POI_SUB` (P1, `88.9 m`), `MV_SUB_DHP1` (P1, `107.1 m`), `MV_SUB_DHP2` (P2, `72.8 m`), sharing exact junction `(235.0, 169.0)` (`0.0 m ≤ 2 m`), every individual length `≥` edge-to-edge distance, total MV `≥` max straight-line centroid distance (`158.8 m`), and `≥ 1.0 m` clear of all building footprints (Clause 7.5).
   - Cost caps: **Phase 1 = `297.39`** (`≤ 314`, margin `16.6`), **Full Build-out = `370.16`** (`≤ 473`, margin `102.8`, vs reference `454.7`).
   - 3D massing: `DH_P1` GFA `9,120 m²`, `DH_P2` GFA `9,324 m²` (`≥ 7,200 m²`); heights `≤ 9.0 m` (`≤ 13.8 m`, `BRM = 10.0 m`); multi-storey floor-to-floor `4.5 m` (`∈ [3.2, 5.5] m`).

### What the Final Audit Found and Tightened
- No constraint failures were found; during the adversarial check we tightened the MV connection junction/endpoints (`(235.5, 168.5) → (235.0, 169.0)`, `(174.5, 81.0) → (174.0, 81.0)`, `(173.5, 195.0) → (173.0, 195.0)`) so every MV termination lies within `1.00–1.41 m` of its served building boundary (satisfying both the `5 m` connection tolerance and even a strict `2 m` tolerance while keeping `≥ 1.0 m` clearance outside all building footprints), regenerated `submission/model.ifc`, and re-passed all round-trip IFC and adversarial geometry/constraint checks.