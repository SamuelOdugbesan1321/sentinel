"""Load a 10,000-row sample of the credit-card fraud dataset into Sentinel through the API.

The dataset has labels (Class) but no model scores, so a small logistic regression
plays the role of the monitored fraud model. Scores come from 5-fold cross-validation,
so every transaction is scored by a model that did not see it. Sentinel only receives
the decisions, exactly as it would from a real fraud system.

Conventions used in the records:
  prediction_score = probability that the transaction is fraud
  decision_outcome = 1 means the transaction is flagged as fraud (score >= 0.5)
  true_label       = 1 means the transaction really was fraud (Class)

The sample is ENRICHED: all 492 fraud transactions plus randomly chosen legitimate ones,
up to --rows, so fraud is about 4.9% of the sample instead of 0.17% in the full data.
Timestamps are simulated: 2025-01-01 (UTC) plus the dataset's Time column in seconds.

--via json   one POST /api/v1/decisions request (the timing test for 10,000 records)
--via csv    one POST /api/v1/decisions/upload request with a CSV file
--bad-rows   with --via csv, corrupt this many rows to show that they are rejected
Running the script twice stores the records twice (use a different --model-id).
"""
import argparse
import csv
import io
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import StratifiedKFold, cross_val_predict
from sklearn.pipeline import make_pipeline
from sklearn.preprocessing import StandardScaler

FEATURES = [f"V{i}" for i in range(1, 29)] + ["Amount"]
START = datetime(2025, 1, 1, tzinfo=timezone.utc)
TARGET_SECONDS = 60  # NFR-01: 10,000 records in 60 s


def build_records(df, model_id, rows, seed):
    """Take the fraud rows and a sample of legitimate rows and turn them into decision records."""
    fraud = df[df["Class"] == 1]
    legit = df[df["Class"] == 0]
    n_legit = max(rows - len(fraud), 0)
    sample = pd.concat([fraud, legit.sample(n=min(n_legit, len(legit)), random_state=seed)])
    sample = sample.sort_values("Time", kind="stable").reset_index(drop=True)
    print(f"sample: {len(sample)} rows, {int(sample['Class'].sum())} fraud "
          f"({sample['Class'].mean():.1%})")

    X, y = sample[FEATURES], sample["Class"].astype(int)
    model = make_pipeline(StandardScaler(), LogisticRegression(max_iter=1000, class_weight="balanced"))
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=seed)
    scores = cross_val_predict(model, X, y, cv=cv, method="predict_proba")[:, 1]
    flagged = (scores >= 0.5).astype(int)
    tp = int(((flagged == 1) & (y == 1)).sum())
    print(f"stand-in model: flagged {flagged.sum()}, caught {tp} of {int(y.sum())} frauds, "
          f"precision {tp / max(int(flagged.sum()), 1):.3f}")

    records = []
    for i in range(len(sample)):
        decided_at = START + timedelta(seconds=float(sample["Time"].iloc[i]))
        records.append({
            "model_id": model_id,
            "decided_at": decided_at.isoformat().replace("+00:00", "Z"),
            "features": {name: float(sample[name].iloc[i]) for name in FEATURES},
            "prediction_score": round(float(scores[i]), 6),
            "decision_outcome": int(flagged[i]),
            "true_label": int(y.iloc[i]),
        })
    return records


def to_csv_bytes(records, bad_rows=0):
    """Serialise the records as CSV bytes, optionally with bad_rows invalid rows added."""
    out = io.StringIO(newline="")
    writer = csv.writer(out, lineterminator="\n")
    writer.writerow(["decided_at", "prediction_score", "decision_outcome", "true_label"] + FEATURES)
    for i, r in enumerate(records):
        score = r["prediction_score"]
        if bad_rows and i % max(len(records) // bad_rows, 1) == 0 and i // max(len(records) // bad_rows, 1) < bad_rows:
            score = 1.7  # deliberately invalid
        writer.writerow([r["decided_at"], score, r["decision_outcome"], r["true_label"]]
                        + [r["features"][name] for name in FEATURES])
    return out.getvalue().encode("utf-8")


def main():
    """Command-line entry point: build the records and send them to the API."""
    parser = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    parser.add_argument("--api", default="http://localhost:8000")
    parser.add_argument("--data", default="data/fraud/creditcard.csv")
    parser.add_argument("--model-id", default="fraud_creditcard_v1")
    parser.add_argument("--rows", type=int, default=10000)
    parser.add_argument("--via", choices=["json", "csv"], default="json")
    parser.add_argument("--bad-rows", type=int, default=0)
    parser.add_argument("--seed", type=int, default=42)
    args = parser.parse_args()

    df = pd.read_csv(args.data)
    print(f"read {len(df)} rows from {args.data}")
    records = build_records(df, args.model_id, args.rows, args.seed)

    import httpx

    with httpx.Client(base_url=args.api, timeout=300) as client:
        r = client.post("/api/v1/models", json={
            "model_id": args.model_id,
            "display_name": "Credit card fraud stand-in model",
            "model_type": "fraud",
            "version": "1",
        })
        if r.status_code == 201:
            print(f"registered model {args.model_id}")
        elif r.status_code == 409:
            print(f"model {args.model_id} was already registered, continuing")
        else:
            raise SystemExit(f"model registration failed: {r.status_code} {r.text}")

        started = time.perf_counter()
        if args.via == "json":
            r = client.post("/api/v1/decisions", json=records)
        else:
            payload = to_csv_bytes(records, args.bad_rows)
            r = client.post(
                "/api/v1/decisions/upload",
                params={"model_id": args.model_id},
                files={"file": ("fraud_sample.csv", payload, "text/csv")},
            )
        elapsed = time.perf_counter() - started

    if r.status_code != 202:
        raise SystemExit(f"ingestion failed: {r.status_code} {r.text[:500]}")
    body = r.json()
    print(f"accepted {body['accepted']} records in batch {body['batch_id']}")
    if args.via == "csv":
        print(f"rejected {body['rejected']}; first errors: {body['errors'][:5]}")
    rate = body["accepted"] / elapsed if elapsed else float("inf")
    verdict = "PASS" if elapsed <= TARGET_SECONDS and body["accepted"] >= 10000 else "n/a"
    print(f"{args.via} request took {elapsed:.2f} s ({rate:,.0f} records/s); "
          f"NFR-01 target {TARGET_SECONDS} s for 10,000 records: {verdict}")


if __name__ == "__main__":
    main()
