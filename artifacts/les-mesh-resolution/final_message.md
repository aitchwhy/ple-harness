I re-audited **`/filesystem/CFDME-2025-041_resolution_note_revA.docx`** in Python against every instruction requirement, firm standard (`QA Verification Standard rev 3`, `Modeling Standards — Fire & Buoyant Flows rev 4`, `Units & Conversions SOP rev 2`), and archived source file, and re-verified the rendered pages visually.

### Verification Checklist & Results

| Requirement / Constraint | Verification Method | Status |
|---|---|---|
| Exact deliverable path & format: `/filesystem/CFDME-2025-041_resolution_note_revA.docx` | File existence, size (`54,650 bytes`), `python-docx` parse, LibreOffice PDF/PNG render (5 pages) | **PASS** |
| Relies strictly on existing file-server artifacts (no new CFD runs) | Cross-checked against `three_grid_study_outputs.txt`, `log.snappyHexMesh_20251009.txt`, `log.solve_20251009_attempt3.txt`, `site_met_avra_valley_2015-2024.csv`, scoping memo, wind-load basis memo | **PASS** |
| Plume resolution index ($D^*/dx$), underlying $dx$ & $D^*$, and 5–10 band verdict | Recomputed directly from `checkMesh` ($V_{\min}^{1/3} = 0.1246\text{ m}$, $A_{\min}^{1/2} = 0.1244\text{ m}$, $V_{\max}^{1/3} = 0.5008\text{ m}$) and $\dot{Q} = 30.1\text{ MW}$: $dx_{\text{fire}} = 0.125\text{ m}$ vs. $0.5\text{ m}$ background; $D^* = 3.742\text{ m}$ exact ($3.76\text{ m}$ reported, $3.87\text{--}3.88\text{ m}$ site); $D^*/dx = 29.9\text{--}31.0$ (band **NOT met** on over-resolved side) | **PASS** |
| Acceptance basis & decisions required from Marguerite Falk, PE | Verified §5.2 Pope resolved-TKE ($84\% \ge 80\%$, $t = 8\text{--}40\text{ s} \approx 27.8$ puffing cycles) and explicit Decisions A, B, and C + sign-off disposition table | **PASS** |
| Spatial alignment of resolved-energy probe vs. $D^*/dx$ region | Verified probe at $z = 0.75\,D^* = 2.82\text{ m}$ ($2.81\text{ m}$ exact) inside `fireRefinementZone` ($dx = 0.125\text{ m}$, nominal volume $\approx 2{,}454\text{ m}^3$), not $0.5\text{ m}$ background; recomputed Kolmogorov scaling ($\sim 75\%$ at $0.25\text{ m}$, $\sim 60\%$ at $0.50\text{ m}$) | **PASS** |
| Site-representativeness of ambient values & effect on $D^*$ | Recomputed all 7 Table 2 cases directly from `site_met_avra_valley_2015-2024.csv` (75 hours $\ge 35\,^\circ\text{C}$, $35.1\text{--}41.8\,^\circ\text{C}$, mean $39.01\,^\circ\text{C}$, RH $10\text{--}24\%$) and $\sim 750\text{ m}$ pressure ($92.63\text{--}93.22\text{ kPa}$): every $D^*$ verified within $< 0.001\text{ m}$ ($+3.3\%$ to $+3.6\%$ shift to $3.87\text{--}3.88\text{ m}$; temperature-only cancels within $< 0.1\%$) | **PASS** |
| Closure verdict & settlement paths | Confirmed Checklist Item 4 **cannot close** on rev B as filed; Table 3 maps all 6 blockers and separates Path A (no-rerun interim settlement for rev C) from Path B (Sprint 2 production LES) | **PASS** |
| Units formatting (`Units & Conversions SOP rev 2`) & visual layout | Automated unit/bare-number scan across all 38 paragraphs and 160 table cells + LibreOffice visual page check | **PASS (after 3 fixes below)** |

### Issues Found & Fixed During the Audit
1. **Time unit ambiguity (`Units SOP rev 2`):** Changed `5 h 45 m` (where `m` is metres in SI) to **`5 h 45 min`** in Section 1.
2. **Table 2 column header unit consistency:** Updated the specific-heat header from `c_p (J/kg·K)` to **`c_p (J/(kg·K))`** so it matches the parenthesized SI form used throughout the cells and `Units SOP rev 2`.
3. **Table 1 column wrapping:** Widened Column 3 (`checkMesh Verification`) from `1.16 in` to `1.28 in` (with explicit `<w:tblGrid>` widths) so `V_min^(1/3) = 0.1246 m` and `V_max^(1/3) = 0.501 m` stay cleanly on single lines without stranding the `m` unit on a wrapped line.

After applying those fixes, the audit script and rendered page checks all passed cleanly on `/filesystem/CFDME-2025-041_resolution_note_revA.docx`.