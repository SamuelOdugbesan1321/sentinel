# Update 9 notes: analysis, defect corrections and documentation

Scope (project timeline): analyse the evaluation results, correct defects the testing
revealed, and prepare technical documentation (architecture write-up, API reference) and
user documentation (a compliance-officer quick-start guide and a data-scientist
configuration guide).

## Delivered

| Item | File | Commit |
|---|---|---|
| Window-size sensitivity (windows 100, 200, 400; 100 seeds) | tools/evaluate_window_sensitivity.py, docs/evaluation/sensitivity/ | f9be502 |
| Requirements with revisions R-1 to R-3; generated API reference | docs/requirements.md, tools/export_api_reference.py, tools/api_response_notes.py, docs/api-reference.md | 0d73129 |
| Architecture write-up, compliance-officer guide, data-scientist guide, rule-syntax fix | docs/architecture.md, docs/user-guide-compliance-officer.md, docs/user-guide-data-scientist.md, docs/rule-syntax.md | 6a97503 |
| SC-1 and SC-2 verdicts from the raw trials; revision R-4 | tools/analyze_success_criteria.py, docs/evaluation/success-criteria.md | 744d055 |
| Results analysis, README status, these notes | docs/results-analysis.md, README.md, docs/update9-notes.md | tag v0.5 |

## Main results

- Noise floor: PSI and DPD of unchanged data are not zero; the PSI noise roughly halves as
  the window doubles, the DPD noise falls more slowly (docs/results-analysis.md, finding 1).
- SC-1 is met for PSI > 0.25 at windows of 200 and 400 rows; it is not met for PSI > 0.10
  at any tested window size.
- SC-2 is not met at a disparity of 0.10; both limits are met from a realized DPD of about
  0.27 at window 200. A restated criterion is proposed in docs/requirements.md (R-4).
- One alert per episode can hide a later detection; both counts are reported.

## Defects and corrections

See docs/results-analysis.md section 7. Corrected in this update: the missing rationale in
docs/rule-syntax.md, the FR-10 label for the PSI window requirement (FR-10 is equalized
odds in Report 1), an unsourced figure and a noise statement that held for PSI only.

## Tests

backend: 244 passed (about 63 s) at this tag. Update 9 adds tools and documentation only;
no application code changed.

## Open items

- Dashboard warning for small windows (requirements R-1, point 5) is not implemented.
- The cause of the PSI jump in the fraud model is unexplained; the fraud model is not
  formally evaluated.
- Baseline size and number of bins were not varied.
- Optional: an external checkpoint for the audit chain; an accessibility run with axe.
- Instructor agreement on the restated SC-2.

## Reproduce

    backend\.venv\Scripts\python.exe tools\evaluate_detection.py
    backend\.venv\Scripts\python.exe tools\evaluate_window_sensitivity.py
    backend\.venv\Scripts\python.exe tools\analyze_success_criteria.py
    backend\.venv\Scripts\python.exe tools\export_api_reference.py
    cd backend; pytest
