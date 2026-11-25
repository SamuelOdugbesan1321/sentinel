# Answer key (do not send to reviewers)

Source screenshots are the ones in docs/usability-review/screenshots. Dates are UTC.
"Guide" below means what the guide itself says, so that an answer is marked correct only
if it can be found in the material the reviewer has.

## Compliance officer

Task C1a: latest 0.077, highest 0.140, reading "Stable" (S1, table row PSI / age).
Task C1b: 0 of 7 (sentence above the table).
Task C1c: 200 decisions. The Trend table has a "Window size" column (200) and the caption
          says "one point per rolling window of 200 decisions". The Computation panel
          (baseline 2000, window 500, step 100) holds the starting values of the form for a
          new computation (guide section 4), not the window of the stored values. Expected
          misreading: 500.
Task C2a: 5 alerts, 2 open (2 acknowledged, 1 resolved).
Task C2b: Yes. The card says "Breach ended: the first window back within the limit ended
          2025-02-07 11:00 UTC" (guide section 3, step 5). The alert stays open until a
          person acknowledges or resolves it.
Task C3a: "Demo parity rule", Critical, Acknowledged.
Task C3b: The card does not show who acknowledged it or when. Guide section 3: every action is
          written to the audit log with the name and the time, and the Audit view (guide
          section 6) shows it. In S6: entry 3702, Alert open to acknowledged, Demo Reviewer,
          2026-11-24 06:36 UTC. Expected finding: the card should show it.
Task C4a: 3 rules in S4. "Demo parity rule" and "Demo drift rule" have no rationale: "not
          recorded (rule created before rationales were required)".
Task C4b: Deleting hides the rule; the rule is never deleted from the record (guide section
          5: Delete asks for confirmation and keeps the history); the change is written to
          the audit log.
Task C5a: Yes. S6 shows "Intact" and "3681 entries checked, no bad entry" after Verify chain
          (guide section 6).
Task C5b: Entry 3703: Rule change, rule created "Age drift above 0.25", Demo Reviewer,
          2026-11-24 06:41 UTC. Entry 3702: Alert, open to acknowledged, Demo Reviewer,
          2026-11-24 06:36 UTC.

## Data scientist

Task D1a: latest 0.126, highest 0.243, "No guide level" (S1b).
Task D1b: a window has no DPD when a group in the window has fewer than 30 rows (guide
          section 4 table and section 5, "Small groups").
Task D2a: The guide's table: PSI 0.10 is inside the noise floor below about 400 rows, so on
          unchanged data alerts are raised (false alerts); even at 400 rows about 11 to 15%
          of no-drift runs raise one. The guide gives no percentage for 200 rows (the
          evaluation does: 75% for age and 78% for credit_amount, docs/results-analysis.md).
Task D2b: PSI 0.25, the recommended alert level from 200 rows per window; keep PSI 0.10 as a
          watch level only. A larger window lowers false alerts but delays detection.
Task D3a: No. The guide says that at window 200 PSI 0.25 needs a baseline of at least 200
          rows; at 100 rows 22% (age) and 18% (credit_amount) of no-change runs raise a
          false alert.
Task D3b: 200 rows (1% and 0% false alerts).
Task D4a: A warning alert is raised when the PSI of age is above 0.25 in 2 consecutive
          windows.
Task D4b: The rationale says why this threshold is used for this model and window size
          (required, at least 10 characters). It is stored with the rule and written to the
          audit log.
Task D5a: Entry 3703, type rule change, "Rule created: Age drift above 0.25", by Demo
          Reviewer. Recorded (S6b, Details): name, metric psi, target age, comparator gt,
          threshold 0.25, persistence 2, severity warning, rationale, enabled, rule id, model
          id, created by.
Task D5b: Not explained in the data-scientist guide (the compliance guide, section 6, does).
          From S6b: every entry shows the hash of the previous entry ("previous hash") and its
          own hash ("entry hash"), so changing an entry afterwards would break the link to the
          next one. If a reviewer cannot answer, record a gap in the guide. Known limit: an
          attacker who rewrites the whole chain is not detected without an external
          checkpoint.

Scoring: a task is correct if all parts are right. Record separately where an answer shows a
misreading (C1c, C3b) or a gap in the guide (D5b), because those point to a defect of the
screen or the guide.