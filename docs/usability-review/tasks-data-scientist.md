# Task sheet: data scientist

Guide to read first: user-guide-data-scientist.md. Screenshots: S1b (DPD of sex), S5 (new rule
form, filled in, not saved), S6b (audit log entries). All screenshots show the model
german_credit_v1.

For every task write: your answer, the time in minutes, and whether you used the guide.

## Task 1. Read a fairness metric (S1b and the guide)

S1b shows the demographic parity difference (DPD) of the group "sex".

a) What are the latest and the highest DPD value, and does the screen give a reading label?
b) In the same table the metric "DPD age_group" has fewer snapshots (7) than the other
   metrics (11). Using the guide, why can a window have no value?

## Task 2. Choose a threshold (guide)

A colleague wants an alert for PSI above 0.10 on a feature, with windows of 200 rows and a
baseline of 300 rows.

a) According to the guide, what do you expect to happen on data where nothing has changed?
b) What threshold or window size would you recommend instead, and why?

## Task 3. Choose a baseline (guide)

You can only use a baseline of 100 rows and windows of 200 rows with the rule PSI above
0.25.

a) Does the guide say this is a good set-up? What is the problem?
b) What is the smallest baseline for which the guide says PSI above 0.25 is acceptable at a
   window of 200 rows?

## Task 4. Understand a rule (S5)

S5 shows the form for a new rule, filled in but not saved.

a) Describe in one sentence when this rule will raise an alert, including how many windows
   must breach.
b) Why does the form ask for a rationale, and where will it be stored?

## Task 5. Trace a rule change (S6b)

a) Which entry in S6b records the creation of the rule, who created it, and which settings
   of the rule are recorded?
b) How does the audit log show that an entry was not changed afterwards?