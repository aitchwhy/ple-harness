### Deliverable

- **`/filesystem/Thelbridge_Materials_Acceptance_Fill_Compaction_2026-0708.docx`** — Completed Thelbridge Materials Acceptance Record closing **Verification Register Item 054** (Birchwood Village Expansion, Package A; dated `07/16/2026`, ahead of the `07/20/2026` deadline), dispositioning Vantree Field Density Report **SF-26-0708** (`07/08/2026` testing, `07/09/2026` issue; Tests FD-14 through FD-17) as **REJECTED** against Specification Section 31 20 00 (Rev.3), with full audit of testing/record sufficiency and an 8-item pre-construction prerequisites checklist (Table 5-1).

---

### Requirements & Verification Audit Summary

A code-driven audit parsed `/filesystem/Thelbridge_Materials_Acceptance_Fill_Compaction_2026-0708.docx` and independently recomputed and cross-checked every requirement against the raw source files (`Spec_312000_Earth_Moving_Rev3.pdf`, `Field_Density_Report_SF-26-0708.pdf`, `Proctor_D1557_PackageA_Structural_Fill.pdf`, `Proctor_D698_Phase1_Borrow.pdf`, `Fill_Placement_Records_BlockA_SlabOnGrade.xlsx`, `Fill_Placement_Records_BlockB.xlsx`, `RFI_Log_PackageA.xlsx`, `Submittal_Register_PackageA.xlsx`, `Geotechnical_Investigation_Report_PkgA_Rev2.pdf`, `Daily_Field_Reports_Basement_20260628-0702.pdf`, and `Thelbridge_Materials_Acceptance_Record_TEMPLATE.docx`):

1. **File, Template & House Format:** Confirmed exact output path, all template letterhead/header/section elements (`1. PURPOSE` through `5. CONCLUSION AND RECOMMENDATION`, signature block), zero residual placeholder text, exact `REJECTED` disposition, zero use of `"approved"` as a Thelbridge verb (only two verbatim quoted strings from Rowan Bay's log and RFI 079), `MM/DD/YYYY` dates throughout, and exact 6.90 in usable-width alignment across all 5 tables.
2. **Independent Recomputations:** Verified every number in Tables 3-1 and 4-1 against raw PDF/Excel values:
   - `VMT-25-0918-P04` (ASTM D1557 Method C): γd,max = 128.4 pcf → 95% = 121.98 pcf (122.0 pcf); wopt = 9.2% → −1% to +2% = 8.2%–11.2%.
   - `VMT-2024-0403-P1B` (ASTM D698 Method A, invalid): γd,max = 118.6 pcf → 95% = 112.7 pcf; wopt = 12.1% (window 11.1%–14.1%).
   - `FD-14` (124.8 pcf / 6.1%): 105.2% D698 → **97.2% D1557 (PASS)**, **−3.1% wopt (−2.1 dry, FAIL)** → **FAIL**.
   - `FD-15` (123.5 pcf / 9.8%): 104.1% D698 → **96.2% D1557 (PASS)**, **+0.6% wopt (PASS)** → **PASS\*** (provisional).
   - `FD-16` (122.9 pcf / 10.4%): 103.6% D698 → **95.7% D1557 (PASS)**, **+1.2% wopt (PASS)** → **PASS\*** (provisional).
   - `FD-17` (126.1 pcf / 5.8%): 106.3% D698 → **98.2% D1557 (PASS)**, **−3.4% wopt (−2.4 dry, FAIL)** → **FAIL**.
   - Frequency, lift, volume, and probe math: 11,400 sf ÷ 5,000 = 2.28 → min 3 tests/lift (4 taken = 1/2,850 sf; RFI 065 at 1/500 sf = 23); 23 loads × 14 CY = 322 CY loose; 6 × 7.2 in = 3.6 ft; 7.2 in − 6.0 in probe = 1.2 in unmeasured.
3. **Citation Verification:** Confirmed all 27 cited Spec 31 20 00 articles and page numbers, all PDF section/page numbers (`SF-26-0708`, `VMT-25-0918-P04`, `VMT-2024-0403-P1B`, `KGI-2024-0417` Rev.2 printed p. 19, DFRs 143–145 pp. 3–5), and every cited Excel sheet and row number (`RB-FPR-BA-2026`, `RB-FPR-BB-2025`, `RFI_Log_PackageA.xlsx`, `Submittal_Register_PackageA.xlsx`).

### Issues Found by the Check and Fixed

1. **Missing elevation unit in Table 4-1 header:** `El. 748.6` lacked `ft` — updated to `El. 748.6 ft` so all 14 elevation citations uniformly carry one-decimal-foot `El. XXX.X ft` formatting.
2. **Inconsistent date-range dashes in Table 2-1 (Documents Reviewed):** Rows 11–12 used spaced en-dashes (`06/28/2026 – 07/02/2026`) while Rows 5–6 used unspaced en-dashes (`06/22/2026–07/08/2026`) — standardized all date ranges to unspaced en-dashes.
3. **Re-verification:** Rebuilt `/filesystem/Thelbridge_Materials_Acceptance_Fill_Compaction_2026-0708.docx`, re-ran the full automated verification suite (100% pass), and re-rendered and visually inspected the updated pages (`Page 2` and `Page 4`) to confirm clean layout with zero pagination regressions.