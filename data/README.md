# Datasets

Raw datasets are not committed to the repository (see .gitignore).
Download them into the folders below and keep this table up to date.

| Purpose | Dataset | Source | Downloaded | Rows | Local path |
|---------|---------|--------|------------|------|------------|
| Credit scoring | Statlog (German Credit Data) | UCI Machine Learning Repository: https://archive.ics.uci.edu/dataset/144/statlog+german+credit+data | 2026-10-01 | 1,000 | data/credit/german.data |
| Fraud detection | Credit Card Fraud Detection (ULB) | Kaggle: https://www.kaggle.com/datasets/mlg-ulb/creditcardfraud | 2026-10-01 | 284,807 (492 fraud) | data/fraud/creditcard.csv |

## Notes

- German Credit has no header row. german.data is space-separated with 20
  attributes and a class column (1 = good, 2 = bad). Attributes include age and
  personal status and sex, usable as protected-attribute proxies for fairness tests.
- The fraud dataset has anonymized features V1 to V28 plus Time, Amount and
  Class. It has no protected attributes, so synthetic subgroup labels will be
  generated for bias-injection tests.

## Licenses (checked December 2026)

- German Credit: CC BY 4.0, UCI Machine Learning Repository, DOI 10.24432/C5NC77 (Hofmann, 1994).
- ULB Credit Card Fraud: ODbL v1.0 (database) and DbCL v1.0 (contents), as listed on the Kaggle page. Cite Dal Pozzolo et al. (2015).
