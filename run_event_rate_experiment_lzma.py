#!/usr/bin/env python3
"""
Event-rate vs compression experiment for LZMA (7zip-style, Python lzma module).

Same design as run_event_rate_experiment_zlib.py but compresses with Python's
built-in lzma module (LZMA/LZMA2, same algorithm family as 7z). Same reference
stream, rate sweep, and CSV columns so plot_event_rate_cr_combined.py can plot
Main2, zlib, and LZMA together.

Usage:
  python run_event_rate_experiment_lzma.py
  python run_event_rate_experiment_lzma.py --level 9
  python run_event_rate_experiment_lzma.py --synthetic --rates 0.5 1 2 4
"""

import argparse
import lzma
import time
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
JPEG_XE_DIR = SCRIPT_DIR / "jpeg_xe"
DEFAULT_REFERENCE_CSV = JPEG_XE_DIR / "surveillance_startracking.csv"
BYTES_PER_EVENT = 8

# Same defaults as run_event_rate_experiment.py
DEFAULT_RATES_MEV_S = [0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0]
DEFAULT_DURATION_SEC = 1.0
DEFAULT_WIDTH = 640
DEFAULT_HEIGHT = 480
DEFAULT_NUM_STARS = 25
STAR_JITTER_SIGMA = 2.0
NOISE_JITTER_PIX = 3.0


def load_reference_csv(path: Path) -> Tuple[List[Tuple[int, int, int, int]], int, int, int, int, float]:
    """Load reference CSV (x,y,p,timestamp_us per line). Returns (events, width, height, t_first_us, t_last_us, T_s_sec)."""
    events = []
    max_x = max_y = 0
    t_first_us = t_last_us = None
    with open(path, "r") as f:
        for line in f:
            line = line.strip()
            if not line or line.count(",") != 3:
                continue
            parts = line.split(",")
            x, y, p = int(parts[0]), int(parts[1]), int(parts[2])
            t_us = int(parts[3])
            events.append((x, y, p, t_us))
            max_x = max(max_x, x)
            max_y = max(max_y, y)
            if t_first_us is None:
                t_first_us = t_us
            t_last_us = t_us
    if not events:
        raise ValueError(f"No events in {path}")
    width = max_x + 1
    height = max_y + 1
    T_s_sec = (t_last_us - t_first_us) / 1e6
    if T_s_sec <= 0:
        T_s_sec = 1e-9
    return events, width, height, t_first_us, t_last_us, T_s_sec


def resample_reference_to_target_rate(
    ref_events: List[Tuple[int, int, int, int]],
    width: int,
    height: int,
    t_first_us: int,
    t_last_us: int,
    T_s_sec: float,
    target_rate_ev_s: float,
    seed: int,
) -> List[Tuple[int, int, int, int]]:
    """Resample reference stream to target event rate (subsample or add noise). Returns events sorted by timestamp."""
    rng = np.random.default_rng(seed)
    n_ref = len(ref_events)
    n_target = int(target_rate_ev_s * T_s_sec)
    if n_target <= 0:
        return []

    if n_target <= n_ref:
        idx = rng.choice(n_ref, size=n_target, replace=False)
        out = [ref_events[i] for i in np.sort(idx)]
    else:
        out = list(ref_events)
        n_add = n_target - n_ref
        ref_arr = np.array(ref_events)
        for _ in range(n_add):
            i = rng.integers(0, n_ref)
            x = int(np.clip(ref_arr[i, 0] + rng.normal(0, NOISE_JITTER_PIX), 0, width - 1))
            y = int(np.clip(ref_arr[i, 1] + rng.normal(0, NOISE_JITTER_PIX), 0, height - 1))
            p = rng.integers(0, 2)
            t_us = rng.integers(t_first_us, t_last_us + 1)
            out.append((x, y, p, t_us))
        out.sort(key=lambda e: e[3])
    return out


def generate_synthetic_star_like_events(
    rate_ev_per_sec: float,
    duration_sec: float,
    width: int,
    height: int,
    num_stars: int,
    seed: int = 42,
) -> List[Tuple[int, int, int, int]]:
    """Generate synthetic star-like event list at given rate. Returns (x, y, polarity, timestamp_us)."""
    rng = np.random.default_rng(seed)
    n_events = int(rate_ev_per_sec * duration_sec)
    if n_events <= 0:
        return []

    ts_us_max = int(duration_sec * 1e6)
    margin = 20
    stars_x = rng.integers(margin, width - margin, size=num_stars)
    stars_y = rng.integers(margin, height - margin, size=num_stars)
    events = []
    for _ in range(n_events):
        if rng.random() < 0.85:
            i = rng.integers(0, num_stars)
            x = int(np.clip(stars_x[i] + rng.normal(0, STAR_JITTER_SIGMA), 0, width - 1))
            y = int(np.clip(stars_y[i] + rng.normal(0, STAR_JITTER_SIGMA), 0, height - 1))
        else:
            x = rng.integers(0, width)
            y = rng.integers(0, height)
        p = rng.integers(0, 2)
        t_us = rng.integers(0, ts_us_max + 1)
        events.append((x, y, p, t_us))
    events.sort(key=lambda e: e[3])
    return events


def events_to_bytes(events: List[Tuple[int, int, int, int]], width: int, height: int) -> bytes:
    """Encode events in same format as Main2 input: %geometry:W,H then x,y,p,timestamp per line."""
    lines = [f"%geometry:{width},{height}"]
    for x, y, p, t_us in events:
        lines.append(f"{x},{y},{p},{t_us}")
    return "\n".join(lines).encode("utf-8")


def run_lzma_compress(
    raw_bytes: bytes,
    preset: int = 6,
) -> Tuple[bool, int, float, float]:
    """
    Compress raw_bytes with LZMA (XZ format, LZMA2) and decompress. Returns (ok, gamma, t_c, t_d).
    Uses Python's lzma module (same algorithm family as 7zip).
    """
    # Compress (default format is FORMAT_XZ = LZMA2)
    start = time.perf_counter()
    compressed = lzma.compress(raw_bytes, preset=preset)
    t_c = time.perf_counter() - start
    gamma = len(compressed)

    # Decompress
    start = time.perf_counter()
    try:
        decompressed = lzma.decompress(compressed)
        t_d = time.perf_counter() - start
        ok = decompressed == raw_bytes
    except Exception:
        ok = False
        t_d = time.perf_counter() - start

    return ok, gamma, t_c, t_d


def run_one_rate(
    rate_mev_s: float,
    seed: int,
    preset: int,
    duration_sec: Optional[float] = None,
    width: Optional[int] = None,
    height: Optional[int] = None,
    num_stars: Optional[int] = None,
    reference_data: Optional[Tuple[List[Tuple[int, int, int, int]], int, int, int, int, float]] = None,
) -> dict:
    """Generate stream at target rate, run LZMA, return metrics dict (same shape as Main2 experiment)."""
    rate_ev_s = rate_mev_s * 1e6
    if reference_data is not None:
        ref_events, w, h, t_first_us, t_last_us, T_s_sec = reference_data
        events = resample_reference_to_target_rate(
            ref_events, w, h, t_first_us, t_last_us, T_s_sec, rate_ev_s, seed
        )
        width, height, t_s = w, h, T_s_sec
    else:
        events = generate_synthetic_star_like_events(
            rate_ev_s, duration_sec, width, height, num_stars, seed=seed
        )
        t_s = duration_sec
    n_events = len(events)
    if n_events == 0:
        return {
            "rate_mev_s": rate_mev_s,
            "n_events": 0,
            "t_s": t_s or 0.0,
            "CR": None,
            "Lambda_c": None,
            "Lambda_d": None,
            "CS": None,
            "DS": None,
            "gamma": None,
            "t_c": None,
            "t_d": None,
            "ok": False,
        }

    raw_bytes = events_to_bytes(events, width, height)
    raw_size = n_events * BYTES_PER_EVENT  # reference "raw" size for CR
    ok, gamma, t_c, t_d = run_lzma_compress(raw_bytes, preset=preset)

    if not ok or gamma is None or t_c is None or t_d is None:
        return {
            "rate_mev_s": rate_mev_s,
            "n_events": n_events,
            "t_s": t_s,
            "CR": None,
            "Lambda_c": None,
            "Lambda_d": None,
            "CS": None,
            "DS": None,
            "gamma": gamma,
            "t_c": t_c,
            "t_d": t_d,
            "ok": False,
        }

    cr = raw_size / gamma
    lambda_c = t_c / t_s if t_s > 0 else None
    lambda_d = t_d / t_s if t_s > 0 else None
    cs = raw_size / t_c if t_c > 0 else None
    ds = raw_size / t_d if t_d > 0 else None

    return {
        "rate_mev_s": rate_mev_s,
        "n_events": n_events,
        "t_s": t_s,
        "CR": cr,
        "Lambda_c": lambda_c,
        "Lambda_d": lambda_d,
        "CS": cs,
        "DS": ds,
        "gamma": gamma,
        "t_c": t_c,
        "t_d": t_d,
        "ok": True,
    }


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Event-rate vs CR experiment with LZMA/7zip (same design as zlib experiment)."
    )
    parser.add_argument("--reference-csv", type=str, default=None, metavar="PATH", help="Reference CSV (default: jpeg_xe/surveillance_startracking.csv)")
    parser.add_argument("--synthetic", action="store_true", help="Use star-like synthetic stream instead of reference.")
    parser.add_argument("--rates", type=float, nargs="+", default=DEFAULT_RATES_MEV_S, metavar="R", help="Event rates in Mev/s")
    parser.add_argument("--duration", type=float, default=DEFAULT_DURATION_SEC, metavar="T")
    parser.add_argument("--width", type=int, default=DEFAULT_WIDTH)
    parser.add_argument("--height", type=int, default=DEFAULT_HEIGHT)
    parser.add_argument("--num-stars", type=int, default=DEFAULT_NUM_STARS)
    parser.add_argument("--seed", type=int, default=42)
    parser.add_argument("--level", type=int, default=6, choices=range(0, 10), metavar="0-9", help="LZMA preset level (default 6, 0=fast 9=best)")
    parser.add_argument("--out-csv", type=str, default=None, help="Output CSV (default: event_rate_experiment_lzma_results.csv)")
    parser.add_argument("--out-fig", type=str, default=None, help="Output figure (default: event_rate_cr_figure_lzma.png)")
    parser.add_argument("--no-plot", action="store_true", help="Skip single-algorithm figure")
    args = parser.parse_args()

    cwd = SCRIPT_DIR
    reference_data = None
    if not args.synthetic:
        ref_path = Path(args.reference_csv) if args.reference_csv else DEFAULT_REFERENCE_CSV
        if not ref_path.is_absolute():
            ref_path = cwd / ref_path
        if not ref_path.exists():
            print(f"Reference CSV not found: {ref_path}. Use --synthetic or set --reference-csv.", flush=True)
            return 1
        print(f"Loading reference: {ref_path}", flush=True)
        reference_data = load_reference_csv(ref_path)
        _ev, _w, _h, _t0, _t1, T_s_ref = reference_data
        print(f"  Reference: N={len(_ev)}, T_s={T_s_ref:.3f}s, rate={len(_ev)/T_s_ref/1e6:.2f} Mev/s\n")
    else:
        print(f"Synthetic mode: duration={args.duration}s, {args.width}x{args.height}, {args.num_stars} stars\n")

    rates = sorted(args.rates)
    print(f"Event rate experiment (LZMA/7zip preset={args.level}): {len(rates)} rates from {rates[0]} to {rates[-1]} Mev/s\n")

    results = []
    for rate_mev_s in rates:
        print(f"  Rate {rate_mev_s} Mev/s ...", flush=True)
        if reference_data is not None:
            row = run_one_rate(rate_mev_s, args.seed, args.level, reference_data=reference_data)
        else:
            row = run_one_rate(
                rate_mev_s, args.seed, args.level,
                duration_sec=args.duration, width=args.width, height=args.height, num_stars=args.num_stars,
            )
        results.append(row)
        if row["ok"]:
            print(f"    N={row['n_events']}, CR={row['CR']:.2f}, Lambda_c={row['Lambda_c']:.4f}, Lambda_d={row['Lambda_d']:.4f}")
        else:
            print("    failed")

    # CSV (same columns as event_rate_experiment_results.csv)
    out_csv = Path(args.out_csv or str(cwd / "event_rate_experiment_lzma_results.csv"))
    with open(out_csv, "w") as f:
        f.write("rate_mev_s,n_events,t_s,gamma,t_c,t_d,CR,Lambda_c,Lambda_d,CS,DS,ok\n")
        for r in results:
            cs = r.get("CS") if r.get("CS") is not None else ""
            ds = r.get("DS") if r.get("DS") is not None else ""
            f.write(
                f"{r['rate_mev_s']},{r['n_events']},{r['t_s']},{r['gamma'] or ''},{r['t_c'] or ''},{r['t_d'] or ''},"
                f"{r['CR'] or ''},{r['Lambda_c'] or ''},{r['Lambda_d'] or ''},{cs},{ds},{r['ok']}\n"
            )
    print(f"\nResults written to {out_csv}")

    # Optional single-algorithm figure
    if not args.no_plot:
        try:
            import matplotlib.pyplot as plt
        except ImportError:
            print("matplotlib not found; use plot_event_rate_cr_combined.py after generating CSVs (--no-plot to skip)")
        else:
            valid = [r for r in results if r["ok"] and r["CR"] is not None]
            if valid:
                fig, ax = plt.subplots(figsize=(7, 5))
                ax.plot([r["rate_mev_s"] for r in valid], [r["CR"] for r in valid], "o-", linewidth=2, markersize=8, label="LZMA (7zip)")
                ax.axvline(x=2, color="gray", linestyle="--", alpha=0.8, label="2 Mev/s")
                ax.fill_between([0, 2], ax.get_ylim()[0], ax.get_ylim()[1], alpha=0.08, color="green")
                ax.set_xlabel("Event rate (Mev/s)", fontsize=12)
                ax.set_ylabel("Compression ratio (CR)", fontsize=12)
                ax.set_title("Compression ratio vs event rate (LZMA/7zip, reference stream resampled)")
                ax.legend(loc="best", fontsize=10)
                ax.grid(True, alpha=0.3)
                ax.set_xlim(left=0)
                fig.tight_layout()
                out_fig = Path(args.out_fig or str(cwd / "event_rate_cr_figure_lzma.png"))
                fig.savefig(out_fig, dpi=150)
                plt.close(fig)
                print(f"Figure saved to {out_fig}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
