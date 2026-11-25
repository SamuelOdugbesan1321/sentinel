# Sentinel quick-start for compliance officers

This guide is for a person who reviews alerts about a credit-scoring or fraud model.
You do not need to write code. Sentinel is a research prototype on stand-in models and
public data. A high metric value or an alert is a signal for human review, not a
conclusion about the model.

## 1. What Sentinel shows you

Sentinel watches the decisions a model has made and measures, window by window:

| Metric | What it tells you |
|---|---|
| PSI (feature drift) | How much the values of one input feature have changed compared with the baseline |
| KS (score drift) | How much the distribution of the model's score has changed |
| DPD (fairness) | The difference in the rate of favourable decisions between groups, for example by sex |

Reading levels for PSI: below 0.10 stable, 0.10 to 0.25 moderate change, above 0.25
significant change. These are reading aids. Short windows make every metric noisier:
a PSI of 0.10 can appear on unchanged data when the window is small. Ask the data
scientist which window size a rule uses (see docs/requirements.md, R-1 and R-2).

## 2. Opening the dashboard

1. Open the dashboard address given by your team (on the demo machine it is
   http://localhost:5173).
2. In the header, pick the **Model** you review.
3. Type your name in **Your name (unverified)**. It is stored with the actions you take
   (acknowledge, resolve) but it is not a login; the prototype does not verify it.
4. Use the side navigation to switch between the views described below.

## 3. Reviewing alerts

Open the **Alerts** view.

1. Use **Show** to filter by All, Open, Acknowledged or Resolved. The number in
   brackets is how many alerts are in each group. **Refresh** reloads the list.
2. Each alert shows the rule name, the metric and target, the threshold, a message
   that states the value found, and the window in which the breach started.
3. Read the message. It names the metric, the value and the number of consecutive
   windows that were above (or below) the threshold.
4. Decide:
   - **Acknowledge** (open alerts only): you have seen it and someone is looking.
   - **Resolve**: the matter is closed. Only resolve after the review is done.
5. If the alert shows a recovery window, the metric went back inside the threshold.
   One alert is raised per breach episode, so a recovery followed by a new breach
   appears as a new alert.

Every action you take is written to the audit log with your name and the time. You can read these entries in the **Audit** view (section 6).

## 4. Checking the numbers behind an alert

Open the **Metrics** view (the view with the **Computation**, **Latest values** and
**Trend** panels).

1. In **Latest values**, use **Show** to pick all metrics, PSI, KS or DPD. The table
   lists Metric, Target, Latest, Highest, Snapshots, Reading and Plot.
2. Select a row to see its **Trend**: window end, window size and value for each
   window (KS also shows a p-value).
3. A single high window is weaker evidence than a value that stays high over several
   windows. Check the window size before you draw any conclusion.

**Recompute metrics** replays the stored decisions with the Baseline, Window and Step
shown under **Computation**. It replaces the previous metric values for that model, so
ask the data scientist before you change these numbers on a shared system.

## 5. Policy rules

Open the **Policy rules** view.

- The list shows each rule of the selected model. **Evaluate rules now** checks all
  enabled rules against the stored metrics. **Disable** stops a rule from being
  checked; **Enable** switches it back on. **Delete** asks you to confirm first and
  keeps the rule's history, so earlier alerts still show which rule raised them.
- Under **New rule**, give a name, choose the Metric and Target, the comparison
  (greater than, at least, less than, at most), the threshold, how many consecutive
  windows must breach (persistence), the Severity (Info, Warning or Critical) and a
  rationale. Select **Create rule**.
- Always write the rationale: why this threshold, for this model, at this window size.
  It is shown with the alerts and is part of the audit trail.

## 6. Checking that the audit trail is intact

Open the **Audit** view.

1. The table lists the audit entries of the selected model, newest first: the entry
   number, the time, the type (decision batch, metric run, alert or rule change), what
   happened, who did it (the typed name, or the author of a rule) and the first characters
   of the entry's hash. Use **Show** above the table to filter by type. Select **Show** in
   the Details column of a row to see the previous hash, the entry hash and the values that
   were recorded.
2. Select **Verify chain**. A healthy result reads "Intact" with the number of entries
   checked. The check covers the whole log, all models, not only the selected one. If the
   chain is broken, the screen names the first entry that no longer matches; report it to
   the data scientist.

The audit log records decisions, metric runs, alerts and rule changes as a chain of
hashes: each entry holds the hash of the entry before it. The chain detects modified and
deleted entries. It is stored in the same database it protects, so it is not protection
against someone who controls the database (docs/update7-notes.md). An entry number can be
skipped when a database transaction is rolled back; the verification, not the numbering,
shows whether the log was changed.

Without the dashboard, the address http://localhost:8000/api/v1/audit/verify returns the
same check, for example {"ok": true, "entries": 3681, "first_bad_entry_id": null}.
## 7. What Sentinel does not do

- It does not certify compliance with any regulation (SR 11-7, EU AI Act or others).
- It was evaluated on one credit model (German Credit). The fraud model is not
  formally evaluated.
- It does not explain why a metric moved. An alert starts a review; it does not end it.
- Acknowledge and resolve actions carry a typed name, not a verified identity.
