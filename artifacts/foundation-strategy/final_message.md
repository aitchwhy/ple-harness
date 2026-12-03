### Final Deliverable
- **`/filesystem/dc_structural__foundation_strategy__blind/output/submission.zip`** (`41.2 KB`, `< 25 MB`, exactly 6 files at archive root):
  1. `foundation_geometry.json`
  2. `ground_improvement_plan.json`
  3. `foundation_schedule.xlsx`
  4. `foundation_feasibility_matrix.md`
  5. `constraint_register.xlsx`
  6. `design_basis.md`

### Requirements & Acceptance Criteria Verified by Code
All deliverables inside `output/submission.zip` were parsed and independently recomputed from the raw project files (`0` failures across all checks):
- **Archive & Formats**: Exact 6 root files; `design_basis.md` opens with valid fenced ```` ```json ```` matching `foundation_geometry.json` and `ground_improvement_plan.json`; zero `null` values; all 36 rows of `foundation_schedule.xlsx` match `foundation_geometry.json` field-for-field; `constraint_register.xlsx` uses the owner template with 62 rows (`<= 96` cap) and zero live-cited cancelled/superseded documents; `foundation_feasibility_matrix.md` includes all 6 pad headers (`## CR-P1`…`## CR-P6`) and both spread-only and improved costs.
- **Frost, Geometry & Units**: `1981–2010` 100-yr AFI at `USC00444909` (`LINCOLN, VA`) = `556 °F-days > 500` (`42 in` frost depth, rejecting superseded `1951–1980` `416 °F-days`); all `B_in`, `L_in`, `thickness_in`, `bearing_depth_in` integer multiples of `3 in`; `thickness_in >= 12 in`; `42 <= bearing_depth_in <= 180 in` (`42 in` on `CR-P1/P2/P4/P6`, `45 in` on `CR-P3/P5`, uniform per pad, `0` dewatering days); `B_in >= 24 in` (columns) and `>= 20 in` (wall); integer `bar_size >= 4`, `6 <= bar_spacing_in <= 12`, and `Ab/(sp·h) >= reinforcement_ratio` on all 36 footings.
- **Bearing, Settlement, Stability & RC Checks**:
  - Bearing capacity (`q_net <= q_allow_net`) via Brinch Hansen (`UFC 3-220-20` Tables 5-2/5-8, Eq. 5-14) with `Figure 5-6` groundwater correction and `UFC 3-220-01` Table 2-3 factors of safety (`3.5 / 3.0 / 2.5`), cross-checked against Meyerhof & Vesic; no presumptive values used.
  - Max total settlement across all 36 footings = `0.9929 in` (`<= 1.000 in`, `RFI-019` `0.25 ft` layers + `FHWA GEC 13` Eq. 5-11–5-14, verified under both exact and `P/A` net pressures); max adjacent angular distortion across all 30 bays = `0.001944` (`<= 0.002000 = 1/500`).
  - Shear-wall `W1` stability on all 6 pads: `sliding_fs = 2.54–2.79 >= 2.0`, `eccentricity_in = 6.93–7.52 in <= B/6, L/6`, `uplift_fs = 2.94–3.14 >= 1.5`.
  - RC two-way/one-way shear (`phi_v = 0.75`), flexure (`phi_f = 0.90`), `rho >= 0.0018` (`0.0033–0.0037` for the three `h > 36 in` footings), and pad durability limits (`CR-P1/P3/P4: 4000 psi / 0.50`, `CR-P2/P6: 4500 psi / 0.45`, `CR-P5: 5000 psi / 0.40`).
- **Ground Improvement & Campus Programme**: `ns = 10.0`, `D = 30 in`, `Ra = 0.335–0.459 >= 0.33`, explicit verified pier layouts with min clear spacing = `1.0000 ft` (`>= 1.0 ft`) inside footing footprints, `8 <= pier_depth_ft <= 11 ft` (`8–25 ft` bounds, penetrating 100% of Stratum I into Stratum II), max `q_g = 17,906.7 psf` (`<= 18,000 psf`), `2` rigs (`$80,000`) serving `4` improved pads (`RIG-1: CR-P1, CR-P2`; `RIG-2: CR-P4, CR-P6`), `1` modulus test per improved pad, independently repriced total campus cost = **`$353,453.80`**.
- **Pad Governing Constraints**: Verified all 6 pads pass the `>= 80%` reported utilization / 3-in shrink selection criteria (`CR-P1, CR-P3, CR-P4, CR-P5: BEARING`; `CR-P2, CR-P6: SETTLEMENT`).

### What the Final Check Found and Fixed
1. **PDF-Verified Clause & Section Citations**: Cross-checking every reference manual PDF caught imprecise section numbers in `constraint_register.xlsx` and `design_basis.md`, which were corrected to exact verified clauses:
   - `UFC 3-220-20` (DM 7.2, 2025): updated bearing/GW/uplift clauses to **`Sections 5-2.2, 5-2.3, 5-2.4, 5-3.1, 5-3.2 (Fig. 5-6), 5-3.3 (Tables 5-2 & 5-8)`** and **`Section 5-5.2.5 (Fig. 5-41)`**.
   - `EM 1110-2-2502`: updated sliding/overturning/passive citations to **`Chapter 3 (§3-11/§3-15)`** and **`Chapter 4 (§4-8 to §4-17)`**.
   - `EM 1110-1-1905`: updated citations to **`Section 4-1`** and **`Section 4-2 (Eq. 4-1, Tables 4-3, 4-5 & 4-6)`**.
   - `EM 1110-2-2104`: updated citations to **`Chapter 4 (§4.1)`** (flexure) and **`Chapter 5 (§5.1)`** (shear).
   - `UFGS 31 00 00`: updated earthwork clauses from `3.3 & 3.10` to **`Sections 3.1.2.2, 3.4.5, 3.5.2, 3.6.2 & 3.6.6`**.
2. **Additional Single-Document Register Rows**: Added dedicated single-document rows in `constraint_register.xlsx` for `UFC 3-301-01 Paragraph 2-6.1 (1808.8.2.1)` (thick-footing reinforcement), `AV-CR-2604_laboratory_test_summary.xlsx` (pad sulfate maxima), and `AV-CR-2604_bid_schedule_Rev1.xlsx` (unit prices & plant strengths), bringing the register to 62 clean rows (`<= 96`), rebuilt `output/submission.zip`, and re-verified `0` failures.