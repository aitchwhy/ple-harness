### Deliverable & Verification Summary

- **Final Deliverable:** `/filesystem/Thelbridge_Verification_Memo_Item048_BlockB.docx` (10 pages, built directly from `/filesystem/Thelbridge_Verification_Memo_TEMPLATE_v2.docx`, keeping all five required sections: `1. PURPOSE`, `2. DOCUMENTS REVIEWED`, `3. BASIS OF REVIEW`, `4. FINDINGS`, and `5. CONCLUSION AND RECOMMENDATION`, addressed to **Rachel Marlbeck**, from **Adrian Vance**, dated **07/20/2026**).
- **Disposition & Register Status:** **`NOT VERIFIED`** | **Response by:** `A. Vance (Thelbridge)` | **Response date:** `07/20/2026` | **Status:** **`Open`** | **Verification date:** `—` | **08/10/2026 Excavation Hold-Point:** **`WITHHELD`**.

---

### Requirements Checklist & What the Code-Driven Self-Audit Found and Fixed

All prompt requirements were re-checked against the saved `.docx` and recomputed directly from the underlying project PDFs and spreadsheets (`KE-L-2026-0713`, `31-SH-B Rev.1`, `31-DW-A Rev.1`, `KGI-2024-0417 Rev.2`, `Appendix A B-01–B-09`, `KGI-FO-2026-0528`, `VMT-2024-0917-PkgA-INDEX`, `VMT-2025-0109-CON`, `CB-DBM-001 Rev.2`, `S-101 Rev.4`, `S-201 Rev.4`, `S-102 Rev.2`, `CB-GEO-004`, `CB-STR-011`, `Spec 31 20 00 Rev.3`, `MPR-014`, `Form TPM-PP-2026-07`, and `Thelbridge_Verification_Register_PkgA.xlsx`).

**Issues caught and fixed during the audit:**
1. **Arithmetic correction in Table 3 (`FS_toe` for 6.0 ft clay at $s_u = 1,400\text{ psf}$):** Recomputing $2,494 \times 6.0 \times 22.50 / 237,293 = 1.4189$ caught a rounding error (`1.43` → corrected to **`1.42`**). All remaining numerical checks (base heave $FS = 1.60$, $1.48$ at El. 727.0, $1.50$ limit El. 726.92, unpumped hold El. 735.60, $FS = 1.15$ at El. 732.0; toe $FS = 0.81/0.74$, $0.56/0.51$, $0.31/0.28$; tieback elevations El. 736.95–728.74, 8.74 ft above El. 720.0, 74.6 ft free length needed; bond $Q_{\text{ult}} = 108.6\text{ kips}$, $FS = 1.93 / 1.85$; PZ-35 $M_{\text{allow}} = 121.25\text{ kip-ft/ft}$; wale $M_{\text{allow}} = 223.5\text{ kip-ft}$; aquifer drawdown $\Delta u = -717.6\text{ psf}$, avg $+358.8\text{ psf}$) passed automated assertions.
2. **Exact source page counts & section page citations:**
   - `KGI-2024-0417 Rev.2`: corrected total page count `22 pp.` → **`21 pp.`** (confirmed printed p. 13 for §6.3 and p. 19 for §9.6).
   - `Submittal 31-SH-B Rev.1`: corrected total page count `20 pp.` → **`21 pp.`**, `§9.3` citation `p. 12` → **`p. 14`**, and `§8` citation `p. 11` → **`p. 13`**.
3. **Document dates, authors & permit basis:**
   - `MPR-014 June 2026`: corrected issue date `07/02/2026` → **`07/06/2026`**.
   - Piezometer monitoring window (19 rounds): corrected `01/15/2025–06/28/2026` → **`11/22/2024–06/28/2026`**.
   - `Submittal 31-DW-A Rev.1`: updated Table 1 and Finding 5 to reflect that it was sealed by the same PE (**Byron A. Halvard, PE, Kesterline Engineering, PC**) and that its 100-gpm permit is a **City of Columbus storm-sewer discharge permit** (Art. 3.4, p. 6), not an Ohio EPA NPDES permit required by GIR §9.6.
   - `Spec 31 20 00 Rev.3` author (`Calloway Braddock (G. Nash, PE)`) and `S-201 Rev.4` exact title (`Foundation Sections & Details`) updated in Table 1.
4. **Re-verification after fixes:** Re-ran the build script, LibreOffice PDF/PNG rendering (confirming a clean 10-page layout with zero orphan pages or table clipping), and the full 23-check structural/citation + numerical assertion suite — all checks passed 100%.