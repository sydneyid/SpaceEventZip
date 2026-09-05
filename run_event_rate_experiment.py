#!/usr/bin/env python3
"""
Event-rate vs compression experiment for the CV paper.

Uses a reference stream (default: jpeg_xe/surveillance_startracking.csv) and resamples it
to different event rates: subsample for lower rates (less noisy), add noise events for
higher rates (noisier). Runs Main2 and plots:
  - x-axis: event rate (Mev/s)
  - y-axis: compression ratio (CR)
  - one line per algorithm (Pareto-style to show algorithm is most effective sub-2 Mev/s).

Also records Lambda_c, Lambda_d, CS, DS. Use --synthetic to fall back to star-like synthetic.

Usage:
  python run_event_rate_experiment.py                     # reference stream, default rates
  python run_event_rate_experiment.py --synthetic        # star-like synthetic instead
  python run_event_rate_experiment.py --rates 0.5 1 2 4  # custom rate list
"""

import argparse
import os
import subprocess
import tempfile
import time
from pathlib import Path
from typing import List, Optional, Tuple

import numpy as np

SCRIPT_DIR = Path(__file__).resolve().parent
JPEG_XE_DIR = SCRIPT_DIR / "jpeg_xe"
DEFAULT_REFERENCE_CSV = JPEG_XE_DIR / "surveillance_startracking.csv"
BYTES_PER_EVENT = 8


def find_main2(script_dir: Path) -> Path:
    """Locate Main2 / Main2.exe. Override with DAVIS_BENCHMARK_EXE or MAIN2_EXE."""
    override = os.environ.get("DAVIS_BENCHMARK_EXE") or os.environ.get("MAIN2_EXE")
    if override:
        p = Path(override)
        return p if p.is_absolute() else script_dir / p
    names = ("Main2.exe", "Main2") if os.name == "nt" else ("Main2", "Main2.exe")
    for name in names:
        candidate = script_dir / name
        if candidate.is_file():
            return candidate
    return script_dir / names[0]

# Default: event rates in million ev/s (sweep 0.25 to 5)
DEFAULT_RATES_MEV_S = [0.25, 0.5, 0.75, 1.0, 1.25, 1.5, 1.75, 2.0, 2.5, 3.0, 3.5, 4.0, 4.5, 5.0]
DEFAULT_DURATION_SEC = 1.0
DEFAULT_WIDTH = 640
DEFAULT_HEIGHT = 480
DEFAULT_NUM_STARS = 25
STAR_JITTER_SIGMA = 2.0
NOISE_JITTER_PIX = 3.0  # jitter when adding noise events near reference distribution


def load_reference_csv(path: Path) -> Tuple[List[Tuple[int, int, int, int]], int, int, int, int, float]:
    """
    Load reference CSV (x,y,p,timestamp_us per line, comma-separated, no header).
    Returns (events, width, height, t_first_us, t_last_us, T_s_sec).
    """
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
    """
    Resample reference stream to target event rate.
    - Lower rate: subsample reference (less noisy).
    - Higher rate: keep all reference events and add noise events (noisier).
    Returns events sorted by timestamp.
    """
    rng = np.random.default_rng(seed)
    n_ref = len(ref_events)
    n_target = int(target_rate_ev_s * T_s_sec)
    if n_target <= 0:
        return []

    if n_target <= n_ref:
        # Subsample: random choice without replacement (less noisy)
        idx = rng.choice(n_ref, size=n_target, replace=False)
        out = [ref_events[i] for i in np.sort(idx)]
    else:
        # Add noise events: sample (x,y) from reference distribution + jitter, t uniform, p random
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
    """
    Generate synthetic event list resembling star data at given event rate.
    Returns list of (x, y, polarity, timestamp_us).
    """
    rng = np.random.default_rng(seed)
    n_events = int(rate_ev_per_sec * duration_sec)
    if n_events <= 0:
        return []

    ts_us_max = int(duration_sec * 1e6)
    margin = 20
    # Star centers (fixed per seed)
    stars_x = rng.integers(margin, width - margin, size=num_stars)
    stars_y = rng.integers(margin, height - margin, size=num_stars)

    events = []
    for _ in range(n_events):
        if rng.random() < 0.85:  # event at a star (with jitter)
            i = rng.integers(0, num_stars)
            x = int(np.clip(stars_x[i] + rng.normal(0, STAR_JITTER_SIGMA), 0, width - 1))
            y = int(np.clip(stars_y[i] + rng.normal(0, STAR_JITTER_SIGMA), 0, height - 1))
        else:  # background
            x = rng.integers(0, width)
            y = rng.integers(0, height)
        p = rng.integers(0, 2)
        t_us = rng.integers(0, ts_us_max + 1)
        events.append((x, y, p, t_us))

    # Sort by timestamp (chronological stream)
    events.sort(key=lambda e: e[3])
    return events


def write_main2_format(events: List[Tuple[int, int, int, int]], path: Path, width: int, height: int) -> None:
    """Write events to file in Main2 input format: %geometry:W,H then x,y,p,timestamp per line (comma)."""
    with open(path, "w") as f:
        f.write(f"%geometry:{width},{height}\n")
        for x, y, p, t_us in events:
            f.write(f"{x},{y},{p},{t_us}\n")


def run_main2(converted_txt: Path, cwd: Path, timeout_s: int = 600) -> Tuple[bool, Optional[int], Optional[float], Optional[float]]:
    """
    Run Main2 c then d on converted_txt. Returns (ok, gamma, t_c, t_d).
    """
    converted_txt = Path(converted_txt)
    cwd = Path(cwd)
    bin_path = cwd / "out_event_rate_experiment.bin"
    log_path = cwd / "log_event_rate_experiment.txt"
    dec_path = cwd / "dec_event_rate_experiment.txt"

    exe = find_main2(cwd)
    if not exe.exists():
        return False, None, None, None

    # Compress
    start = time.perf_counter()
    try:
        r = subprocess.run(
            [str(exe), "c", str(converted_txt), str(bin_path), str(log_path)],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        t_c = time.perf_counter() - start
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False, None, None, None

    if r.returncode != 0:
        return False, None, None, None
    if not bin_path.exists():
        return False, None, None, None
    gamma = bin_path.stat().st_size

    # Decompress
    start = time.perf_counter()
    try:
        r2 = subprocess.run(
            [str(exe), "d", str(bin_path), str(dec_path)],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        t_d = time.perf_counter() - start
    except (subprocess.TimeoutExpired, FileNotFoundError):
        return False, gamma, t_c, None

    # Cleanup temp outputs
    for p in (bin_path, log_path, dec_path):
        if p.exists():
            try:
                p.unlink()
            except OSError:
                pass

    return (r2.returncode == 0, gamma, t_c, t_d)


def run_one_rate(
    rate_mev_s: float,
    cwd: Path,
    seed: int,
    duration_sec: Optional[float] = None,
    width: Optional[int] = None,
    height: Optional[int] = None,
    num_stars: Optional[int] = None,
    reference_data: Optional[Tuple[List[Tuple[int, int, int, int]], int, int, int, int, float]] = None,
) -> dict:
    """
    Generate stream at target rate, run Main2, return metrics dict.
    If reference_data is set: resample reference to target rate (subsample or add noise).
    Else: use synthetic star-like stream with duration_sec, width, height, num_stars.
    """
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

    with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", delete=False) as f:
        tmp_path = Path(f.name)
    try:
        write_main2_format(events, tmp_path, width, height)
        ok, gamma, t_c, t_d = run_main2(tmp_path, cwd)
    finally:
        tmp_path.unlink(missing_ok=True)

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

    raw_bytes = n_events * BYTES_PER_EVENT
    cr = raw_bytes / gamma
    lambda_c = t_c / t_s if t_s > 0 else None
    lambda_d = t_d / t_s if t_s > 0 else None
    cs = raw_bytes / t_c if t_c > 0 else None
    ds = raw_bytes / t_d if t_d > 0 else None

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


def main():
    parser = argparse.ArgumentParser(
        description="Event-rate vs CR experiment: reference stream resampled by rate, or synthetic, Main2, plot CR vs rate."
    )
    parser.add_argument(
        "--reference-csv",
        type=str,
        default=None,
        metavar="PATH",
        help=f"Reference CSV (x,y,p,timestamp per line). Default: {DEFAULT_REFERENCE_CSV}. Resampled to each rate (subsample=less noisy, add noise=noisier).",
    )
    parser.add_argument(
        "--synthetic",
        action="store_true",
        help="Ignore reference; use star-like synthetic stream (--duration, --width, --height, --num-stars).",
    )
    parser.add_argument(
        "--rates",
        type=float,
        nargs="+",
        default=DEFAULT_RATES_MEV_S,
        metavar="R",
        help="Event rates in million ev/s (default: 0.25 to 5)",
    )
    parser.add_argument(
        "--duration",
        type=float,
        default=DEFAULT_DURATION_SEC,
        metavar="T",
        help="Stream duration in seconds for synthetic mode (default: 1.0)",
    )
    parser.add_argument(
        "--width",
        type=int,
        default=DEFAULT_WIDTH,
        help="Synthetic image width (synthetic mode only)",
    )
    parser.add_argument(
        "--height",
        type=int,
        default=DEFAULT_HEIGHT,
        help="Synthetic image height (synthetic mode only)",
    )
    parser.add_argument(
        "--num-stars",
        type=int,
        default=DEFAULT_NUM_STARS,
        help="Number of star-like clusters (synthetic mode only)",
    )
    parser.add_argument(
        "--seed",
        type=int,
        default=42,
        help="RNG seed for resampling/synthetic",
    )
    parser.add_argument(
        "--out-csv",
        type=str,
        default=None,
        help="Output CSV path (default: event_rate_experiment_results.csv)",
    )
    parser.add_argument(
        "--out-fig",
        type=str,
        default=None,
        help="Output figure path (default: event_rate_cr_figure.png)",
    )
    parser.add_argument(
        "--no-plot",
        action="store_true",
        help="Skip plotting, only write CSV",
    )
    args = parser.parse_args()

    cwd = SCRIPT_DIR
    main2_exe = find_main2(cwd)
    if not main2_exe.exists():
        print(f"Main2 not found: {main2_exe} (build with `make` or `build.bat`)", flush=True)
        return 1

    reference_data = None
    if not args.synthetic:
        ref_path = Path(args.reference_csv) if args.reference_csv else DEFAULT_REFERENCE_CSV
        if not ref_path.is_absolute():
            ref_path = cwd / ref_path
        if not ref_path.exists():
            print(f"Reference CSV not found: {ref_path}", flush=True)
            print("Use --synthetic for star-like synthetic stream, or set --reference-csv.", flush=True)
            return 1
        print(f"Loading reference: {ref_path}", flush=True)
        reference_data = load_reference_csv(ref_path)
        _ev, _w, _h, _t0, _t1, T_s_ref = reference_data
        rate_ref_mev_s = len(_ev) / T_s_ref / 1e6
        print(f"  Reference: N={len(_ev)}, T_s={T_s_ref:.3f}s, rate={rate_ref_mev_s:.2f} Mev/s, geometry {_w}x{_h}\n")
    else:
        print(f"Synthetic mode: duration={args.duration}s, {args.width}x{args.height}, {args.num_stars} stars\n")

    rates = sorted(args.rates)
    print(f"Event rate experiment: {len(rates)} rates from {rates[0]} to {rates[-1]} Mev/s")
    print(f"Main2: {main2_exe}\n")

    results = []
    for rate_mev_s in rates:
        print(f"  Rate {rate_mev_s} Mev/s ...", flush=True)
        if reference_data is not None:
            row = run_one_rate(
                rate_mev_s,
                cwd,
                args.seed,
                reference_data=reference_data,
            )
        else:
            row = run_one_rate(
                rate_mev_s,
                cwd,
                args.seed,
                duration_sec=args.duration,
                width=args.width,
                height=args.height,
                num_stars=args.num_stars,
            )
        results.append(row)
        if row["ok"]:
            print(f"    N={row['n_events']}, CR={row['CR']:.2f}, Lambda_c={row['Lambda_c']:.4f}, Lambda_d={row['Lambda_d']:.4f}")
        else:
            print(f"    failed")

    # CSV
    out_csv = Path(args.out_csv or str(cwd / "event_rate_experiment_results.csv"))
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

    # Figure: x = event rate (Mev/s), y = CR; vertical line at 2 Mev/s
    if not args.no_plot:
        try:
            import matplotlib.pyplot as plt
        except ImportError:
            print("matplotlib not found; install to generate figure (--no-plot to skip)")
        else:
            valid = [r for r in results if r["ok"] and r["CR"] is not None]
            if not valid:
                print("No valid results to plot.")
                return 0

            fig, ax = plt.subplots(figsize=(7, 5))
            rates_plot = [r["rate_mev_s"] for r in valid]
            cr_plot = [r["CR"] for r in valid]
            ax.plot(rates_plot, cr_plot, "o-", linewidth=2, markersize=8, label="Main2")

            ax.axvline(x=2, color="gray", linestyle="--", alpha=0.8, label="2 Mev/s")
            ax.fill_between([0, 2], ax.get_ylim()[0], ax.get_ylim()[1], alpha=0.08, color="green")
            ax.set_xlabel("Event rate (Mev/s)", fontsize=12)
            ax.set_ylabel("Compression ratio (CR)", fontsize=12)
            title = "Compression ratio vs event rate (reference stream resampled)"
            if args.synthetic:
                title = "Compression ratio vs event rate (synthetic star-like stream)"
            ax.set_title(title)
            ax.legend(loc="best", fontsize=10)
            ax.grid(True, alpha=0.3)
            ax.set_xlim(left=0)
            fig.tight_layout()
            out_fig = Path(args.out_fig or str(cwd / "event_rate_cr_figure.png"))
            fig.savefig(out_fig, dpi=150)
            plt.close(fig)
            print(f"Figure saved to {out_fig}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
