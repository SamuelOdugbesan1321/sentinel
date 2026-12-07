"""Time the rolling-window engine against recomputing PSI from the full history.

Synthetic data (clearly labelled): a standard-normal baseline and a live stream
that drifts upward half way through. After every new record the PSI is refreshed
two ways:

  full         psi_numeric(baseline, every record seen so far)   -> cost grows with history
  incremental  RollingPsi over the last --window records         -> constant cost per update

The two are not the same number once the history is longer than the window (one
looks at everything, the other at the most recent --window records), so the final
check compares the incremental PSI with psi_numeric on exactly the same window.
"""
import argparse
import random
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "backend"))

from app.drift import interpret, psi_numeric  # noqa: E402
from app.window import RollingPsi  # noqa: E402


def main():
    """Command-line entry point: time rolling-window PSI updates."""
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--updates", type=int, default=5000, help="live records to process")
    ap.add_argument("--window", type=int, default=500)
    ap.add_argument("--baseline-size", type=int, default=2000)
    ap.add_argument("--seed", type=int, default=42)
    args = ap.parse_args()

    rng = random.Random(args.seed)
    baseline = [rng.gauss(0, 1) for _ in range(args.baseline_size)]
    half = args.updates // 2
    live = [rng.gauss(0 if i < half else 1.5, 1) for i in range(args.updates)]
    print(f"synthetic data: baseline {args.baseline_size}, {args.updates} live records "
          f"(mean shifts from 0 to 1.5 at record {half}), window {args.window}")

    start = time.perf_counter()
    for i in range(30, len(live) + 1):  # 30 = minimum window, so PSI is defined
        psi_numeric(baseline, live[:i])
    full_s = time.perf_counter() - start

    rolling = RollingPsi(baseline, args.window)
    start = time.perf_counter()
    for i, value in enumerate(live, start=1):
        rolling.add(value)
        if i >= 30:
            rolling.result()
    inc_s = time.perf_counter() - start

    updates = args.updates - 29
    print(f"full recomputation: {full_s:8.3f} s  ({full_s / updates * 1000:7.3f} ms per update)")
    print(f"incremental window: {inc_s:8.3f} s  ({inc_s / updates * 1000:7.3f} ms per update)")
    print(f"speed-up: {full_s / inc_s:.0f}x")

    final = rolling.result()
    same_window = psi_numeric(baseline, rolling.values())
    print(f"final PSI, incremental window: {final.psi:.6f} ({interpret(final.psi)})")
    print(f"final PSI, full recompute on the same window: {same_window.psi:.6f}")
    print(f"difference: {abs(final.psi - same_window.psi):.2e}")


if __name__ == "__main__":
    main()
