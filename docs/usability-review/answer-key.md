# Answer key (do not send to reviewers)

Source screenshots are the ones in docs/usability-review/screenshots. Dates are UTC.

## Compliance officer

Task 1a: latest 0.077, highest 0.140, reading "Stable". (S1, table row PSI / age.)
Task 1b: 0 of 7. (Sentence above the table.)
Task 1c: 200 decisions. The caption under the chart says "one point per rolling window of
         200 decisions". The values in the Computation panel (baseline 2000, window 500,
         step 100) are the starting values of the form for a new computation, not the
         window of the stored values. Expected confusion: reviewers may answer 500.
Task 2a: 5 alerts, 2 open (2 acknowledged, 1 resolved).
Task 2b: Yes. The card says "Breach ended: the first window back within the limit ended
         2025-02-07 11:00 UTC". The alert stays open until a person acknowledges or
         resolves it.
Task 3a: "Demo parity rule", Critical, Acknowledged.
Task 3b: The card does not show who acknowledged it or when. The banner says the change is
         recorded in the audit log. In S6b: Demo Reviewer, 2026-11-24 06:36 UTC.
         Expected finding: the card should show it.
Task 4a: 3 rules in S4. "Demo parity rule" and "Demo drift rule" have no rationale: "not
         recorded (rule created before rationales were required)".
Task 4b: Deleting hides the rule; rules are never deleted from the record; the change is
         written to the audit log.
Task 5a: Yes. ok = true, 3681 entries checked, no bad entry.
Task 5b: Created the rule "Age drift above 0.25" (entry 3703, Demo Reviewer, 2026-11-24
         06:41 UTC) and acknowledged an alert (entry 3702, Demo Reviewer, 06:36 UTC).

Scoring: a task is correct if all parts are right. Record separately where a reviewer's
answer shows a misreading (1c, 3b) because those point to a defect of the screen.
## Data scientist

Task D1a: latest 0.126, highest 0.243, "No guide level" (S1b).
Task D1b: a window has no DPD when a group in the window has fewer than 30 records (minimum
          group size 30), so the value is undefined. Check that the guide says this; if it
          does not, record it as a gap in the guide.
Task D2a: PSI 0.10 lies inside the noise floor at 200-row windows: about 75% of runs without
          any change (age) and 78% (credit_amount) raise a false alert. The guide's table
          says so.
Task D2b: PSI 0.25 at 200 rows or more (no false alerts in 100 runs, recall 100%), or a
          larger window of 400 rows (false alerts in 15% and 11% of runs for PSI 0.10, still
          above the 5% limit).
Task D3a: No. With a baseline of 100 rows, 22% (age) and 18% (credit_amount) of runs without
          change raise a false alert with PSI above 0.25 at window 200.
Task D3b: 200 rows (1% and 0% false alerts).
Task D4a: A warning alert is raised when the PSI of age is above 0.25 in 2 consecutive
          windows.
Task D4b: The rationale says why the rule and the limit exist (at least 10 characters). It
          is stored with the rule and written to the audit log.
Task D5a: Entry 3703, type rule_change, action created, by Demo Reviewer. Recorded: name,
          metric psi, target age, comparator gt, threshold 0.25, persistence 2, severity
          warning, rationale, enabled, rule id, model id, created by.
Task D5b: Every entry holds the hash of the previous entry (prev_hash) and its own hash
          (entry_hash). The prev_hash of entry 3703 equals the entry_hash of entry 3702. The
          verify function checks the whole chain. Known limit: an attacker who rewrites the
          whole chain is not detected without an external checkpoint.
