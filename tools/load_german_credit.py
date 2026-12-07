"""Load the German Credit dataset into Sentinel through the public API.

German Credit has labels but no model scores, so a small logistic regression is
trained here to play the role of the monitored credit model. Scores come from
5-fold cross-validation, so every applicant is scored by a model that did not see
that applicant. Sentinel never sees this model: it only receives the decisions,
exactly as it would from a real lender.

Conventions used in the records:
  prediction_score = probability of good credit
  decision_outcome = 1 means the loan is approved (score >= 0.5)
  true_label       = 1 means the applicant really was a good credit risk
Timestamps are simulated: one decision per hour, starting 2025-01-01 (UTC),
because the dataset has no dates.

Running the script twice stores the records twice.
"""
import argparse
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import httpx
import numpy as np
import pandas as pd
from sklearn.compose import ColumnTransformer
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

COLUMNS = [
    "checking_status", "duration_months", "credit_history", "purpose", "credit_amount",
    "savings", "employment", "installment_rate", "personal_status", "other_debtors",
    "residence_since", "property", "age", "other_installment_plans", "housing",
    "existing_credits", "job", "num_dependents", "telephone", "foreign_worker", "class",
]
NUMERIC = [
    "duration_months", "credit_amount", "installment_rate", "residence_since",
    "age", "existing_credits", "num_dependents",
]
CATEGORICAL = [
    "checking_status", "credit_history", "purpose", "savings", "employment",
    "other_debtors", "property", "other_installment_plans", "housing", "job",
    "telephone", "foreign_worker",
]
FEMALE_CODES = {"A92", "A95"}  # personal_status codes that mean female


def build_records(data_path, model_id, start):
    """Read german.data and turn each row into a decision record, starting at time `start`."""
    df = pd.read_csv(data_path, sep=r"\s+", header=None, names=COLUMNS)
    print(f"read {len(df)} rows from {data_path}")

    X = df[NUMERIC + CATEGORICAL]
    y = (df["class"] == 1).astype(int)  # 1 = good credit, 0 = bad credit

    model = make_pipeline(
        ColumnTransformer([
            ("num", StandardScaler(), NUMERIC),
            ("cat", OneHotEncoder(handle_unknown="ignore"), CATEGORICAL),
        ]),
        LogisticRegression(max_iter=1000),
    )
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=42)
    scores = cross_val_predict(model, X, y, cv=cv, method="predict_proba")[:, 1]
    approved = (scores >= 0.5).astype(int)
    print(f"stand-in model: accuracy {(approved == y).mean():.3f}, approval rate {approved.mean():.3f}")

    order = np.random.default_rng(42).permutation(len(df))
    records = []
    for position, i in enumerate(order):
        row = df.iloc[i]
        decided_at = (start + timedelta(hours=position)).isoformat().replace("+00:00", "Z")
        features = {name: int(row[name]) for name in NUMERIC}
        features.update({name: str(row[name]) for name in CATEGORICAL})
        records.append({
            "model_id": model_id,
            "decided_at": decided_at,
            "features": features,
            "prediction_score": round(float(scores[i]), 6),
            "decision_outcome": int(approved[i]),
            "true_label": int(y.iloc[i]),
            "protected_attrs": {
                "sex": "F" if row["personal_status"] in FEMALE_CODES else "M",
                "age_group": "under_25" if int(row["age"]) < 25 else "25_plus",
            },
        })
    return records


def main():
    """Command-line entry point: build the records and send them to the API."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--data", default="data/credit/german.data")
    parser.add_argument("--model-id", default="german_credit_v1")
    args = parser.parse_args()

    records = build_records(
        Path(args.data), args.model_id, datetime(2025, 1, 1, tzinfo=timezone.utc)
    )

    with httpx.Client(base_url=args.api, timeout=120) as client:
        r = client.post("/api/v1/models", json={
            "model_id": args.model_id,
            "display_name": "German Credit stand-in model",
            "model_type": "credit",
            "version": "1",
        })
        if r.status_code == 201:
            print(f"registered model {args.model_id}")
        elif r.status_code == 409:
            print(f"model {args.model_id} was already registered, continuing")
        else:
            raise SystemExit(f"model registration failed: {r.status_code} {r.text}")

        started = time.perf_counter()
        r = client.post("/api/v1/decisions", json=records)
        elapsed = time.perf_counter() - started
        if r.status_code != 202:
            raise SystemExit(f"ingestion failed: {r.status_code} {r.text[:500]}")

    body = r.json()
    print(f"accepted {body['accepted']} records in batch {body['batch_id']} ({elapsed:.2f} s)")


if __name__ == "__main__":
    main()
