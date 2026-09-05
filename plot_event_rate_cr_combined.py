#!/usr/bin/env python3
"""
Plot event rate vs compression ratio (CR) with one line per algorithm.

Reads one or more result CSVs from the event-rate experiment (same format as
event_rate_experiment_results.csv: rate_mev_s, CR, ok, etc.). Produces a single
figure with event rate (Mev/s) on the x-axis and CR on the y-axis, with a
vertical line at 2 Mev/s and shaded sub-2 Mev/s region to show which algorithm
is most effective at lower rates.

Usage:
  # Default: look for Main2, zlib, and LZMA result CSVs in script dir
  python plot_event_rate_cr_combined.py

  # Explicit files and labels (pairs of csv_path label)
  python plot_event_rate_cr_combined.py --results \\
    event_rate_experiment_results.csv Main2 \\
    event_rate_experiment_zlib_results.csv zlib

  # Custom output figure
  python plot_event_rate_cr_combined.py --out event_rate_cr_combined.png
"""

import argparse
import csv
from pathlib import Path
from typing import List, Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent

# Default result files and display names (only included if file exists)
DEFAULT_RESULTS = [
    (SCRIPT_DIR / "event_rate_experiment_results.csv", "Main2"),
    (SCRIPT_DIR / "event_rate_experiment_zlib_results.csv", "zlib"),
    (SCRIPT_DIR / "event_rate_experiment_lzma_results.csv", "LZMA (7zip)"),
]


def load_csv(path: Path) -> List[Tuple[float, float]]:
    """
    Load rate_mev_s and CR from experiment result CSV.
    Returns list of (rate_mev_s, CR) for rows where ok and CR is valid.
    """
    out = []
    with open(path, newline="") as f:
        reader = csv.DictReader(f)
        if "rate_mev_s" not in (reader.fieldnames or []):
            return out
        for row in reader:
            try:
                rate = float(row["rate_mev_s"])
                cr_s = row.get("CR", "").strip()
                ok = row.get("ok", "").strip().lower() in ("true", "1", "yes")
                if not ok or not cr_s:
                    continue
                cr = float(cr_s)
                if cr <= 0:
                    continue
                out.append((rate, cr))
            except (ValueError, KeyError):
                continue
    return sorted(out, key=lambda x: x[0])


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Plot event rate vs CR for multiple algorithms (combined figure)."
    )
    parser.add_argument(
        "--results",
        nargs="+",
        metavar="CSV LABEL",
        help="Pairs of: path_to_results.csv display_label (e.g. results_main2.csv Main2 results_zlib.csv zlib). If not set, uses default paths (Main2 and zlib) for files that exist.",
    )
    parser.add_argument(
        "--out",
        type=str,
        default=None,
        help="Output figure path (default: event_rate_cr_figure_combined.png)",
    )
    parser.add_argument(
        "--title",
        type=str,
        default=None,
        help="Figure title (default: auto from data source)",
    )
    args = parser.parse_args()

    if args.results:
        if len(args.results) % 2 != 0:
            print("Error: --results must be pairs of CSV LABEL", flush=True)
            return 1
        pairs = [(Path(args.results[i]), args.results[i + 1]) for i in range(0, len(args.results), 2)]
    else:
        pairs = [(p, label) for p, label in DEFAULT_RESULTS if p.exists()]
        if not pairs:
            print("No default result files found. Use --results csv1 label1 csv2 label2 ...", flush=True)
            return 1

    try:
        import matplotlib.pyplot as plt
    except ImportError:
        print("matplotlib is required to generate the figure.", flush=True)
        return 1

    fig, ax = plt.subplots(figsize=(8, 5))
    colors = ["C0", "C1", "C2", "C3", "C4", "C5"]
    markers = ["o", "s", "^-", "v-", "D-", "*-"]

    for idx, (csv_path, label) in enumerate(pairs):
        if not csv_path.exists():
            print(f"Skipping missing file: {csv_path}", flush=True)
            continue
        data = load_csv(csv_path)
        if not data:
            print(f"Skipping no valid data: {csv_path}", flush=True)
            continue
        rates = [x[0] for x in data]
        crs = [x[1] for x in data]
        color = colors[idx % len(colors)]
        marker = markers[idx % len(markers)]
        if isinstance(marker, str) and len(marker) == 1:
            ax.plot(rates, crs, marker=marker, linestyle="-", color=color, linewidth=2, markersize=8, label=label)
        else:
            m, ls = marker[0], marker[1] if len(marker) > 1 else "-"
            ax.plot(rates, crs, marker=m, linestyle=ls, color=color, linewidth=2, markersize=8, label=label)
        print(f"  {label}: {len(data)} points from {csv_path.name}")

    ax.axvline(x=2, color="gray", linestyle="--", alpha=0.8, label="2 Mev/s")
    ylim = ax.get_ylim()
    ax.fill_between([0, 2], ylim[0], ylim[1], alpha=0.08, color="green")
    ax.set_ylim(ylim)
    ax.set_xlabel("Event rate (Mev/s)", fontsize=12)
    ax.set_ylabel("Compression ratio (CR)", fontsize=12)
    ax.set_title(args.title or "Compression ratio vs event rate (reference stream resampled)")
    ax.legend(loc="best", fontsize=10)
    ax.grid(True, alpha=0.3)
    ax.set_xlim(left=0)
    fig.tight_layout()

    out_path = Path(args.out) if args.out else SCRIPT_DIR / "event_rate_cr_figure_combined.png"
    if not out_path.is_absolute():
        out_path = SCRIPT_DIR / out_path
    fig.savefig(out_path, dpi=150)
    plt.close(fig)
    print(f"Figure saved to {out_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
