"""Status Update 8: injection experiments for drift and fairness detection.

Real German Credit decisions are bootstrapped into synthetic streams of 1,000 rows
(300 baseline, then a stream). From row ONSET on, a known drift or a known bias is
injected. The real rolling-window code (runner.compute_snapshots) and the real
policy-rule episode logic (evaluator.find_episodes) then decide whether and when
an alert would be raised. Magnitude 0 is the null control (nothing injected).

Run from the repository root with the backend virtual environment:
    python tools/evaluate_detection.py --seeds 30
"""
import argparse
import csv
import json
import math
import platform
import random
import statistics
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))

from app.db import get_conn  # noqa: E402
from app.evaluator import find_episodes  # noqa: E402
from app.fairness import dpd_from_records  # noqa: E402
from app.runner import compute_snapshots, load_rows  # noqa: E402

BASELINE, WINDOW, STEP, N_ROWS = 300, 200, 50, 1000
ONSET = 600  # row index of the first injected row (stream position 300)
T0 = datetime(2025, 1, 1, tzinfo=timezone.utc)
DRIFT_MAGS = [0.0, 0.25, 0.5, 1.0, 2.0]  # mean shift in standard deviations
BIAS_MAGS = [0.0, 0.1, 0.2, 0.3, 0.5]  # share of the group's positives flipped to 0
DRIFT_RULES = [(0.10, 2), (0.25, 2)]  # (PSI threshold, persistence)
BIAS_RULES = [(0.10, 3), (0.20, 3)]  # (DPD threshold, persistence)


def wilson(k, n, z=1.96):
    """95% Wilson score interval for k successes in n trials ((nan, nan) if n is 0)."""
    if n == 0:
        return float("nan"), float("nan")
    p = k / n
    d = 1 + z * z / n
    c = p + z * z / (2 * n)
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n))
    return max(0.0, (c - h) / d), min(1.0, (c + h) / d)


def bootstrap_rows(rows, seed):
    """Build a resampled row sequence from the stored decisions for one seed."""
    rng = random.Random(seed)
    out = []
    for i in range(N_ROWS):
        r = rng.choice(rows)
        out.append({
            "decided_at": T0 + timedelta(hours=i),
            "features": dict(r["features"]),
            "prediction_score": r["prediction_score"],
            "decision_outcome": r["decision_outcome"],
            "protected_attrs": dict(r["protected_attrs"]),
        })
    return out


def inject_drift(rows, feature, k, sd):
    """Shift a feature by k standard deviations (sd) in the rows after ONSET."""
    for r in rows[ONSET:]:
        v = r["features"].get(feature)
        if v is not None:
            r["features"][feature] = v + k * sd


def inject_bias(rows, group, p, seed):
    """After ONSET, change favourable outcomes of one group with probability p to create a parity gap."""
    rng = random.Random(seed * 7919 + 13)
    for r in rows[ONSET:]:
        if r["protected_attrs"].get("sex") == group and r["decision_outcome"] == 1 \
                and rng.random() < p:
            r["decision_outcome"] = 0


def series(snaps, metric, target):
    """Pick out the points of one metric and target from the snapshots."""
    pts = []
    for s in snaps:
        if s["metric"] == metric and s["target"] == target:
            idx = int((s["window_end"] - T0).total_seconds() // 3600)
            pts.append({"snapshot_id": idx, "window_end": idx, "value": s["value"]})
    pts.sort(key=lambda p: p["window_end"])
    return pts


def trial_record(experiment, target, mag, seed, thr, per, points, realized=None):
    """Run the episode logic for one rule setting and build the result row for one trial."""
    eps = find_episodes(points, "gt", thr, per)
    ends = [e.alert.window_end for e in eps]
    injected = mag > 0
    tp = [x for x in ends if injected and x >= ONSET]
    fp = [x for x in ends if not (injected and x >= ONSET)]
    post = [p["value"] for p in points if p["window_end"] >= ONSET]
    first_post = min((p["window_end"] for p in points if p["window_end"] >= ONSET), default=None)
    masked = 0  # an alert fired before the onset and its breach continued into the injection
    if injected and not tp and first_post is not None:
        for e in eps:
            if e.alert.window_end < ONSET and (e.recovery is None or e.recovery["window_end"] > first_post):
                masked = 1
    return {
        "experiment": experiment, "target": target, "magnitude": mag, "seed": seed,
        "threshold": thr, "persistence": per, "windows": len(points),
        "episodes": len(ends), "tp_episodes": len(tp), "fp_episodes": len(fp),
        "detected": 1 if tp else 0, "masked": masked,
        "detected_or_masked": 1 if (tp or masked) else 0,
        "delay_rows": (min(tp) - ONSET) if tp else "",
        "false_alert_run": 1 if fp else 0,
        "peak_value_after_onset": round(max(post), 4) if post else "",
        "realized_dpd_after_onset": round(realized, 4) if realized is not None else "",
    }


def run_drift(rows, sds, features, seeds):
    """Run the drift-injection trials for every feature, magnitude and seed."""
    out = []
    for f in features:
        for k in DRIFT_MAGS:
            for s in range(seeds):
                sample = bootstrap_rows(rows, s)
                if k:
                    inject_drift(sample, f, k, sds[f])
                pts = series(compute_snapshots(sample, BASELINE, WINDOW, STEP), "psi", f)
                for thr, per in DRIFT_RULES:
                    out.append(trial_record("drift", f, k, s, thr, per, pts))
    return out


def run_bias(rows, group, seeds):
    """Run the bias-injection trials for every magnitude and seed."""
    out = []
    for p in BIAS_MAGS:
        for s in range(seeds):
            sample = bootstrap_rows(rows, s)
            if p:
                inject_bias(sample, group, p, s)
            realized = dpd_from_records(sample[ONSET:], "sex").dpd
            pts = series(compute_snapshots(sample, BASELINE, WINDOW, STEP), "dpd", "sex")
            for thr, per in BIAS_RULES:
                out.append(trial_record("bias", "sex", p, s, thr, per, pts, realized))
    return out


def summarize(trials):
    """Group the trial results by rule setting and magnitude and compute detection rates."""
    groups = {}
    for t in trials:
        key = (t["experiment"], t["target"], t["threshold"], t["persistence"], t["magnitude"])
        groups.setdefault(key, []).append(t)
    rows = []
    for key in sorted(groups):
        g = groups[key]
        n = len(g)
        ex, target, thr, per, mag = key
        det = sum(t["detected"] for t in g)
        mk = sum(t["masked"] for t in g)
        dm = sum(t["detected_or_masked"] for t in g)
        far = sum(t["false_alert_run"] for t in g)
        tp = sum(t["tp_episodes"] for t in g)
        fp = sum(t["fp_episodes"] for t in g)
        delays = [t["delay_rows"] for t in g if t["delay_rows"] != ""]
        dlo, dhi = wilson(det, n)
        mlo, mhi = wilson(dm, n)
        flo, fhi = wilson(far, n)
        peaks = [t["peak_value_after_onset"] for t in g if t["peak_value_after_onset"] != ""]
        real = [t["realized_dpd_after_onset"] for t in g if t["realized_dpd_after_onset"] != ""]
        rows.append({
            "experiment": ex, "target": target, "threshold": thr, "persistence": per,
            "magnitude": mag, "runs": n,
            "detection_rate": round(det / n, 3) if mag > 0 else "",
            "det_ci_low": round(dlo, 3) if mag > 0 else "",
            "det_ci_high": round(dhi, 3) if mag > 0 else "",
            "masked_runs": mk if mag > 0 else "",
            "detect_incl_masked_rate": round(dm / n, 3) if mag > 0 else "",
            "dm_ci_low": round(mlo, 3) if mag > 0 else "",
            "dm_ci_high": round(mhi, 3) if mag > 0 else "",
            "median_delay_rows": (lambda m: int(m) if m == int(m) else m)(statistics.median(delays)) if delays else "",
            "false_alert_run_rate": round(far / n, 3),
            "fa_ci_low": round(flo, 3), "fa_ci_high": round(fhi, 3),
            "tp_episodes": tp, "fp_episodes": fp,
            "precision": round(tp / (tp + fp), 3) if mag > 0 and (tp + fp) else "",
            "mean_peak_value": round(statistics.mean(peaks), 3) if peaks else "",
            "mean_realized_dpd": round(statistics.mean(real), 3) if real else "",
        })
    return rows


def pooled_precision(trials):
    """Alert precision pooled over all magnitudes for each rule setting."""
    acc = {}
    for t in trials:
        k = (t["experiment"], t["target"], t["threshold"], t["persistence"])
        a = acc.setdefault(k, [0, 0])
        a[0] += t["tp_episodes"]
        a[1] += t["fp_episodes"]
    return {k: (a[0], a[1], (a[0] / (a[0] + a[1]) if a[0] + a[1] else None))
            for k, a in acc.items()}


def write_csv(path, rows):
    """Write a list of dict rows to a CSV file."""
    with open(path, "w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)


def fmt(x, pct=False):
    """Format a value for the Markdown tables ('-' when empty)."""
    if x == "" or x is None:
        return "-"
    return f"{x * 100:.0f}%" if pct else f"{x}"


def write_markdown(path, summary, pooled, cfg):
    """Write the results summary as a Markdown file."""
    L = ["# Update 8: injection experiment results", "",
         f"Generated by tools/evaluate_detection.py. Settings: {json.dumps(cfg)}.", "",
         "Detection counts only alerts from windows that contain at least one injected row. "
         "Alerts earlier than that (and every alert in the magnitude-0 null runs) are false alerts. "
         "Delay is in rows after the injection onset (windows advance 50 rows at a time). "
         "Intervals are 95% Wilson intervals. "
         "Because one alert is raised per breach episode, a false alert that fires before the onset and keeps "
         "breaching into the injection hides the real detection (the run is counted as masked, not as a new alert). "
         "'Detection incl. masked' counts those runs as already alerting when the shift began.", ""]
    keys = sorted({(r["experiment"], r["target"], r["threshold"], r["persistence"]) for r in summary})
    for ex, target, thr, per in keys:
        label = "PSI" if ex == "drift" else "DPD"
        L += [f"## {ex}: {label} of {target} > {thr}, {per} consecutive windows", ""]
        extra = "mean peak PSI" if ex == "drift" else "mean realized DPD after onset"
        L += [f"| magnitude | runs | new alert after onset [95% CI] | masked by earlier alert | detection incl. masked [95% CI] | median delay (rows) | "
              f"runs with a false alert [95% CI] | true / false episodes | precision | {extra} |",
              "|---|---|---|---|---|---|---|---|---|---|"]
        for r in summary:
            if (r["experiment"], r["target"], r["threshold"], r["persistence"]) != (ex, target, thr, per):
                continue
            det = "n/a (null run)" if r["magnitude"] == 0 else \
                f"{fmt(r['detection_rate'], True)} [{fmt(r['det_ci_low'], True)}, {fmt(r['det_ci_high'], True)}]"
            far = f"{fmt(r['false_alert_run_rate'], True)} [{fmt(r['fa_ci_low'], True)}, {fmt(r['fa_ci_high'], True)}]"
            val = r["mean_peak_value"] if ex == "drift" else r["mean_realized_dpd"]
            det2 = "n/a (null run)" if r["magnitude"] == 0 else \
                f"{fmt(r['detect_incl_masked_rate'], True)} [{fmt(r['dm_ci_low'], True)}, {fmt(r['dm_ci_high'], True)}]"
            L.append(f"| {r['magnitude']} | {r['runs']} | {det} | {fmt(r['masked_runs'])} | {det2} | {fmt(r['median_delay_rows'])} | {far} | "
                     f"{r['tp_episodes']} / {r['fp_episodes']} | {fmt(r['precision'], True)} | {fmt(val)} |")
        tp, fp, prec = pooled[(ex, target, thr, per)]
        L += ["", f"Pooled over all magnitudes including the null runs: {tp} true and {fp} false "
                  f"alert episodes, precision {fmt(prec, True)}. This depends on the mix of "
                  f"magnitudes chosen, so the per-magnitude rows are the primary result.", ""]
    path.write_text("\n".join(L) + "\n", encoding="utf-8")


def charts(summary, out):
    """Draw the detection charts with matplotlib (skipped if matplotlib is not installed)."""
    try:
        import matplotlib
        matplotlib.use("Agg")
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib is not installed: charts skipped (pip install matplotlib)")
        return
    markers = ["o", "s", "^", "D", "v", "P"]
    for ex, fname, xl in [("drift", "drift_detection.png", "Injected mean shift (standard deviations)"),
                          ("bias", "bias_detection.png", "Share of the group's positive outcomes flipped")]:
        fig, ax = plt.subplots(figsize=(7, 4.2))
        combos = sorted({(r["target"], r["threshold"], r["persistence"])
                         for r in summary if r["experiment"] == ex})
        for i, (target, thr, per) in enumerate(combos):
            rr = [r for r in summary if r["experiment"] == ex and r["target"] == target
                  and r["threshold"] == thr and r["persistence"] == per and r["magnitude"] > 0]
            xs = [r["magnitude"] for r in rr]
            ys = [r["detect_incl_masked_rate"] for r in rr]
            lo = [r["detect_incl_masked_rate"] - r["dm_ci_low"] for r in rr]
            hi = [r["dm_ci_high"] - r["detect_incl_masked_rate"] for r in rr]
            ax.errorbar(xs, ys, yerr=[lo, hi], marker=markers[i % len(markers)], capsize=3,
                        label=f"{target} > {thr}, {per} windows")
        ax.set_ylim(0, 1.05)
        ax.set_xlabel(xl)
        ax.set_ylabel("Detection rate incl. runs already alerting (95% CI)")
        ax.set_title(f"{ex.capitalize()} detection vs injected magnitude")
        ax.grid(alpha=0.3)
        ax.legend(fontsize=8)
        fig.savefig(out / fname, dpi=160, bbox_inches="tight")
        plt.close(fig)
    nulls = [r for r in summary if r["magnitude"] == 0]
    fig, ax = plt.subplots(figsize=(7, 4.2))
    names = [f"{r['experiment']}: {r['target']}\n> {r['threshold']}, {r['persistence']} win." for r in nulls]
    vals = [r["false_alert_run_rate"] for r in nulls]
    lo = [r["false_alert_run_rate"] - r["fa_ci_low"] for r in nulls]
    hi = [r["fa_ci_high"] - r["false_alert_run_rate"] for r in nulls]
    ax.bar(range(len(nulls)), vals, yerr=[lo, hi], capsize=3, color="#6f7a8e")
    ax.set_xticks(range(len(nulls)))
    ax.set_xticklabels(names, fontsize=7)
    ax.set_ylim(0, 1.05)
    ax.set_ylabel("Null runs with a false alert (95% CI)")
    ax.set_title("False alerts when nothing is injected")
    ax.grid(axis="y", alpha=0.3)
    fig.savefig(out / "false_alerts.png", dpi=160, bbox_inches="tight")
    plt.close(fig)


def main():
    """Command-line entry point: run the injection experiments and write tables and charts."""
    ap = argparse.ArgumentParser()
    ap.add_argument("--model-id", default="german_credit_v1")
    ap.add_argument("--seeds", type=int, default=30)
    ap.add_argument("--features", default="age,credit_amount")
    ap.add_argument("--group", default="F", help="group whose positive outcomes are reduced")
    ap.add_argument("--out", default=str(ROOT / "docs" / "evaluation"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)
    features = [f.strip() for f in a.features.split(",") if f.strip()]

    with contextmanager(get_conn)() as conn:
        rows = load_rows(conn, a.model_id)
    groups = sorted({r["protected_attrs"].get("sex") for r in rows if r["protected_attrs"]})
    if a.group not in groups:
        sys.exit(f"group {a.group!r} not found; sex values are {groups}")
    sds = {}
    for f in features:
        vals = [r["features"][f] for r in rows if isinstance(r["features"].get(f), (int, float))]
        if not vals:
            sys.exit(f"feature {f!r} is not numeric in this model")
        sds[f] = statistics.pstdev(vals)
    print(f"{len(rows)} real rows; sex groups {groups}; feature SDs "
          f"{ {k: round(v, 2) for k, v in sds.items()} }")

    t0 = time.time()
    trials = run_drift(rows, sds, features, a.seeds)
    print(f"drift experiment done ({time.time() - t0:.0f} s)")
    trials += run_bias(rows, a.group, a.seeds)
    print(f"bias experiment done ({time.time() - t0:.0f} s)")

    summary = summarize(trials)
    pooled = pooled_precision(trials)
    cfg = {"model": a.model_id, "seeds": a.seeds, "baseline": BASELINE, "window": WINDOW,
           "step": STEP, "rows_per_trial": N_ROWS, "onset_row": ONSET,
           "drift_magnitudes_sd": DRIFT_MAGS, "bias_flip_shares": BIAS_MAGS,
           "drift_rules": DRIFT_RULES, "bias_rules": BIAS_RULES, "features": features,
           "feature_sd": {k: round(v, 3) for k, v in sds.items()}, "bias_group": a.group,
           "python": platform.python_version(), "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
    write_csv(out / "raw_trials.csv", trials)
    write_csv(out / "summary.csv", summary)
    (out / "config.json").write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    write_markdown(out / "results.md", summary, pooled, {k: cfg[k] for k in ("seeds", "baseline", "window", "step", "onset_row")})
    charts(summary, out)
    print(f"wrote {len(trials)} trial rows and the summary to {out}")
    for k, (tp, fp, prec) in sorted(pooled.items()):
        print(k, f"true {tp} false {fp} precision {fmt(prec, True)}")


if __name__ == "__main__":
    main()