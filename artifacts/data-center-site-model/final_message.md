Delivered the complete IFC4 BIM model at `submission/model.ifc` (166 STEP entities, 10,988 bytes).

### Design Summary (`submission/model.ifc`)

- **IFC4 Structure & Conventions**:
  - `IfcProject` (`#1`) with SI `METRE` / `SQUARE_METRE` / `CUBIC_METRE` units, `Model` geometric representation context (`#10`) and `'Body'` subcontext (`#11`), aggregating `IfcSite` (`#12`).
  - Seven `IfcBuilding` entities aggregated under `#12`, each modeled as an `IfcExtrudedAreaSolid` (`'Body'`, `'SweptSolid'`) from a closed simple `IfcArbitraryClosedProfileDef` + `IfcIndexedPolyCurve`, with `IfcBuildingStorey` entities aggregated under each building and `DCD_Layout` property sets (`LayoutId`, `LayoutType`, `Phase`, `HeightM`, `GrossFloorAreaM2`).
  - `DCD_Networks` property set on `IfcSite` (`#12`) containing the `json` (`IFCTEXT`) payload for `networks` and `graph`.

- **Building Massing & Placement** (parcel `[0, 320] × [0, 280]` m):
  - `DH_P1` (`data_hall`, Phase 1): `[132, 207] × [190, 250]`, footprint 4,500 m² (aspect 1.25), height 10.0 m, 2 storeys (`0.`, `5.`), GFA 9,000 m².
  - `DH_P2` (`data_hall`, Phase 2): `[38, 128] × [196, 246]`, footprint 4,500 m² (aspect 1.80), height 10.0 m, 2 storeys (`0.`, `5.`), GFA 9,000 m².
  - `SUB` (`substation`, Phase 1): `[225, 275] × [170, 190]`, footprint 1,000 m², height 6.0 m, 1 storey (`0.`), positioned south of `CTP` to block `CTP` noise toward `R2`.
  - `CTP` (`cooling_plant`, Phase 1): `[217, 257] × [200, 220]`, footprint 800 m², height 5.0 m, 1 storey (`0.`).
  - `GEN` (`generator_yard`, Phase 1): `[277, 302] × [242, 262]`, footprint 500 m², height 4.0 m, 1 storey (`0.`), ≥ 29.73 m from all occupied structures (`≥ 28 m` required).
  - `BRM` (`berm`, Phase 1): L-shaped polygon `[[265, 230], [306, 230], [306, 238], [272, 238], [272, 266], [265, 266]]`, footprint 524 m², height 12.0 m, 1 storey (`0.`), screening `GEN` in 3D from both `R1` and `R2`.
  - `RET` (`stormwater_retention`, Phase 1): `[20, 100] × [10, 35]`, footprint 2,000 m², extruded `z ∈ [-0.3, 0.0]` (`HeightM = 0.`), 1 storey (`0.`), exceeding the 11.8% impervious area requirement (1,601.0 m² required).

- **Road, MV Networks & Phased Compliance** (checked via custom pure-Python STEP parser & geometric verifier):
  - Single south frontage entrance at `(180, 0)` routed through the central upland corridor (`x = 180`), `R_P1` (`phase: 1`, `width_m: 6.0`, 326.00 m) and connected branch `R_P2` (`phase: 2`, `width_m: 6.0`, 52.01 m), clearing both wetlands (`WET1`, `WET2`) by > 12 m (centerline ≥ 15.3 m) and reaching all occupied/hazardous structures within 18 m.
  - Phased MV lines (`MV_SUB` = 77.00 m, `MV_DH1` = 91.00 m in Phase 1; `MV_DH2` = 174.00 m in Phase 2) terminating on building boundaries without passing beneath any building footprint, with graph nodes/edges connecting `POI → SUB → DH_P1, DH_P2` and `GATE` vehicle access.
  - Phase 1 standalone checks: DTC = `265.80` (cap `314`), noise at `R1` = `36.35 dB(A)` and `R2` = `36.83 dB(A)` (limit `42.35 dB(A)`).
  - Full build-out checks: lot coverage = `12.61%` (cap `15.1%`), DTC = `455.40` (cap `473`), noise at `R1` = `36.93 dB(A)` and `R2` = `37.06 dB(A)` (limit `42.35 dB(A)`).