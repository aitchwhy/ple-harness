### Deliverable Verified

- **`/filesystem/Thelbridge_Verification_Memo_Item051_BlockC.docx`** (8 pages, visually inspected across all rendered pages after final edits)

---

### Requirements, Constraints & Acceptance Criteria Checked

Every requirement from the task instruction and the project record conventions (`Thelbridge_Verification_Register_PkgA.xlsx` COVER Row 28 and REGISTER Row 53) was programmatically verified against the generated `.docx` and recomputed directly from the raw source files (`CB-GEO-007_Settlement_BlockC.xlsx`, `Consolidation_Test_Data_D2435.xlsx`, `Settlement_Monitoring_BlockC.xlsx`, `Boring_Logs_and_GW_Monitoring_B01-B09.pdf`, `Project_Directory_Distribution_List.xlsx`, and `Thelbridge_Verification_Memo_TEMPLATE_v1.docx`):

| Requirement / Criterion | Verification Result |
|---|---|
| File name and path (`Thelbridge_Verification_Memo_Item051_BlockC.docx`) | **PASS** — saved in `/filesystem/Thelbridge_Verification_Memo_Item051_BlockC.docx` |
| Template fidelity (margins 0.75" T/B, 0.88" L/R; 8.5" × 11"; letterhead, memo block, signature block, and all 5 numbered sections preserved verbatim: `1.  PURPOSE`, `2.  DOCUMENTS REVIEWED`, `3.  BASIS OF REVIEW`, `4.  FINDINGS`, `5.  CONCLUSION AND RECOMMENDATION`) | **PASS** — exact match to `Thelbridge_Verification_Memo_TEMPLATE_v1.docx` |
| Addressees & sender (`From: Rahul Nimkar, Geotechnical Reviewer`; `To: Adrian Vance, Project Engineer`; `Cc: Rachel Marlbeck`) | **PASS** — verified against `Project_Directory_Distribution_List.xlsx` |
| Scope & schedule context (Item 051 due `07/20/2026`, two days before `07/22/2026` Level-3 placement; Block C spread footings over 18.0-ft CL clay) | **PASS** |
| Independent quantitative recomputation (`Cc = 0.28`, `Cr = 0.045`, `e₀ = 0.92`, `σ'₀ = 1,850 psf`, `σ'p = 1,900 psf`, `H = 216 in`, `Δσ = 900 psf`) | **PASS** — `Sc = 5.4231 in` (NC) / `5.1169 in` (two-branch: `0.0586 + 5.0582 in`), total `Si + Sc = 6.02 to 6.32 in` vs. `1.00 in` limit; `cv = 4.4 × 10⁻⁴ cm²/s` (`0.04092 ft²/day`, `Hdr = 9.0 ft`) → `t₅₀ = 390.0 d (1.07 yr)`, `t₉₀ = 1,678.6 d (4.60 yr)`; monitoring `-0.61 in` on `06/26/2026`, latest rate `-0.07 in / 14 d` (`-0.0050 in/d`), projected `1.00 in` breach at `+78 d` (`09/12/2026`) |
| Thelbridge disposition & terminology conventions (`NOT VERIFIED` / `Open`; zero uses of `"approved"`) | **PASS** — 0 occurrences of `approv*` anywhere in body or tables |
| Elevation convention (`El. XXX.X ft`, one decimal foot) & `MM/DD/YYYY` date convention | **PASS** — all 10 unique elevation references formatted to one decimal foot |
| Closure deliverables and responsible parties explicitly assigned | **PASS** — itemized 6-party closure matrix (Calloway Braddock / G. Nash, PE; Kelbrook / A. Roscombe, PE; Rowan Bay / S. Kendrow, M. Whitfield, D. Halloran, PLS; Vantree / T. Brennard, PE; Thornbury State University / R. Marlbeck; Thelbridge / R. Nimkar & A. Vance) |

---

### What the Independent Audit Found and Fixed

1. **Exact Boussinesq Stress Superposition (`Finding 2`, `Finding 3`, and `Finding 5a`)**: Full 2-D Gauss–Legendre Boussinesq integration across all 12 Block C footings on the `24 ft × 26 ft` grid (`CB-GEO-007` Sheet 2 Row 37) refined the F-C6 superposed mid-clay stress at `El. 740.5 ft` (`z = 11.5 ft`) from `~1,180 psf` to **`~1,188 psf`** (`1,187.5 psf`), and refined the `El. 746.0 ft` (`z = 17.0 ft`) sensitivity check from a single-value approximation (`~757 psf`) to the exact single-to-superposed range **`~586 psf (single) to ~763 psf (superposed)`**, yielding **`Sc = 3.46–4.73 in`** (confirming the tolerance breach remains decisive).
2. **Monitoring Rate Progression Accuracy (`Finding 4`)**: Cross-checking `Settlement_Monitoring_BlockC.xlsx` (`Readings` Rows 24–37) showed Round 6 (`02/06/2026 → 02/20/2026`) dipped briefly from `-0.04 in` back to `-0.03 in` before resuming `-0.04` to `-0.07 in`. Replaced `"increased monotonically"` and month-year ranges with the exact interval wording and `MM/DD/YYYY` dates (`-0.03 in/14 d` on `12/12/2025–01/23/2026`, `-0.03 to -0.04 in/14 d` on `01/23/2026–04/17/2026`, `-0.05 in/14 d` on `04/17/2026–05/15/2026`, `-0.06 in/14 d` on `05/15/2026–06/12/2026`, and `-0.07 in/14 d` on `06/12/2026–06/26/2026`), and specified the exact linear-projection breach date **`~09/12/2026`** (`06/26/2026 + 78 days`).
3. **Register Formatting Conventions (`Finding 5a` & Table 1 Row 5)**: Updated `El. 748 ± 2 ft` to **`El. 748.0 ± 2.0 ft`** (one-decimal-foot elevation rule) and updated Appendix A Boring Logs date from `11/2024; GW 06/28/2026` to its exact compilation issue date **`06/30/2026 (GW 06/28/2026)`**.
4. **Post-Fix Re-Verification**: Re-ran the full automated audit suite (all 6 check groups **PASS**) and re-rendered/inspected the final 8-page PDF to confirm zero layout or pagination regressions.