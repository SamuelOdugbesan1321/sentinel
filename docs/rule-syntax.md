# Sentinel Rule Syntax (Status Update 2)

A rule tells the policy engine when a computed metric is a problem.
It is stored in the `policy_rules` table and checked against `metric_snapshots`.

## Fields

| Field | Type | Meaning |
|---|---|---|
| name | text | Human-readable rule name |
| model_id | text | Which monitored model the rule applies to |
| metric | psi, ks, dpd, eod | Drift (psi, ks) or fairness (dpd, eod) metric |
| target | text | Feature name (psi, ks) or protected attribute (dpd, eod) |
| comparator | gt, gte, lt, lte | How the metric value is compared with the threshold |
| threshold | number >= 0 | Limit value. ks, dpd and eod must also be <= 1 |
| persistence | integer >= 1 | Number of consecutive windows the breach must last before an alert is raised |
| severity | info, warning, critical | Importance of the alert |
| enabled | boolean | Defaults to true |
| created_by | text | User who created the rule |
| rationale | text | Required. Why this threshold was chosen for this model and window size |

## Semantics

A rule breaches in a window when `metric_value <comparator> threshold` is true.
An alert is raised only after `persistence` consecutive breaching windows.
This reduces false alarms caused by one noisy window.
Unknown fields are rejected.

## Examples

Drift: warn when the PSI of `age` is above 0.10 for 2 windows in a row.

    {"name": "Age drift warning", "model_id": "german_credit_v1", "metric": "psi",
     "target": "age", "comparator": "gt", "threshold": 0.10, "persistence": 2,
     "severity": "warning", "created_by": "compliance_officer",
     "rationale": "Example: state why this threshold fits this model and window size"}

Drift: critical when PSI of `credit_amount` is above 0.25 in a single window.

    {"name": "Credit amount drift critical", "model_id": "german_credit_v1", "metric": "psi",
     "target": "credit_amount", "comparator": "gt", "threshold": 0.25, "persistence": 1,
     "severity": "critical", "created_by": "compliance_officer",
     "rationale": "Example: state why this threshold fits this model and window size"}

Fairness: critical when demographic parity difference for `sex` is above 0.10 for 3 windows.

    {"name": "Sex parity critical", "model_id": "german_credit_v1", "metric": "dpd",
     "target": "sex", "comparator": "gt", "threshold": 0.10, "persistence": 3,
     "severity": "critical", "created_by": "compliance_officer",
     "rationale": "Example: state why this threshold fits this model and window size"}
