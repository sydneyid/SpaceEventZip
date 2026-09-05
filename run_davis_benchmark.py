#!/usr/bin/env python3
"""
Benchmark compression on DAVIS_dataset .txt files.

DAVIS format: one line per event "t x y p" (space-separated)
  - t = timestamp in seconds (float) -> converted to integer microseconds (t * 1e6)
  - x, y = pixel coordinates
  - p = polarity (0 or 1)

Converts to compressor format: first line "%geometry:W,H", then "x,y,p,t_us" (comma-separated)
so the existing C++ compressor can be used without code changes.

Computes:
  - Compression Ratio: CR = (N_events * 8) / gamma
  - Compression Speed: CS = (N_events * 8) / T_c  [bytes/s]
  - Decompression Speed: DS = (N_events * 8) / T_d  [bytes/s]
  - Compression delay factor: Lambda_c = T_c / T_s
  - Decompression delay factor: Lambda_d = T_d / T_s
where gamma = compressed size (bytes), T_s = sequence duration (s), T_c = compress time (s), T_d = decompress time (s).
"""

import os
import sys
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional

# Default paths (run from project root)
SCRIPT_DIR = Path(__file__).resolve().parent
DAVIS_DIR = SCRIPT_DIR / "DAVIS_dataset"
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


def convert_davis_to_compressor_format(
    davis_path: Path, out_path: Path, limit_lines: Optional[int] = None
):
    """
    Two passes: (1) stream read DAVIS "t_sec x y p" (space), write "x,y,p,t_us" lines to temp;
    (2) prepend "%geometry:W,H" and write to out_path.
    If limit_lines is set, only convert that many lines (for testing).
    Returns (N_events, t_first_sec, t_last_sec, max_x, max_y).
    """
    n_events = 0
    t_first = None
    t_last = None
    max_x = 0
    max_y = 0
    tmp_path = out_path.parent / (out_path.name + ".tmp")

    with open(davis_path, "r") as fin, open(tmp_path, "w") as fout:
        for line in fin:
            line = line.strip()
            if not line:
                continue
            parts = line.split()
            if len(parts) != 4:
                continue
            t_sec = float(parts[0])
            x = int(parts[1])
            y = int(parts[2])
            p = int(parts[3])
            t_us = int(round(t_sec * 1e6))
            if t_first is None:
                t_first = t_sec
            t_last = t_sec
            max_x = max(max_x, x)
            max_y = max(max_y, y)
            n_events += 1
            fout.write(f"{x},{y},{p},{t_us}\n")
            if limit_lines is not None and n_events >= limit_lines:
                break

    if n_events == 0:
        try:
            tmp_path.unlink()
        except FileNotFoundError:
            pass
        raise ValueError(f"No events in {davis_path}")

    with open(tmp_path, "r") as f:
        body = f.read()
    try:
        tmp_path.unlink()
    except FileNotFoundError:
        pass
    with open(out_path, "w") as f:
        f.write(f"%geometry:{max_x + 1},{max_y + 1}\n")
        f.write(body)

    return n_events, t_first, t_last, max_x, max_y


def run_cmd(cmd, cwd, timeout_s=3600):
    """Run command, return (success, elapsed_sec, stderr)."""
    start = time.perf_counter()
    try:
        r = subprocess.run(
            cmd,
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=timeout_s,
        )
        elapsed = time.perf_counter() - start
        return r.returncode == 0, elapsed, (r.stderr or "") + (r.stdout or "")
    except subprocess.TimeoutExpired:
        elapsed = time.perf_counter() - start
        return False, elapsed, "timeout"
    except FileNotFoundError:
        elapsed = time.perf_counter() - start
        return False, elapsed, f"executable not found: {cmd[0]}"


def benchmark_one(
    davis_path: Path,
    exe: Path,
    cwd: Path,
    keep_temp: bool = False,
    limit_lines: Optional[int] = None,
):
    """
    Convert one DAVIS .txt, run compress then decompress, return stats dict.
    If limit_lines is set, only convert that many lines (for testing).
    """
    name = davis_path.stem
    with tempfile.TemporaryDirectory(dir=cwd, delete=not keep_temp) as tmpdir:
        tmpdir = Path(tmpdir)
        converted = tmpdir / "converted.txt"
        bin_path = tmpdir / "out.bin"
        log_path = tmpdir / "log.txt"
        dec_path = tmpdir / "decompressed.txt"

        # Convert DAVIS -> compressor format
        n_events, t_first, t_last, max_x, max_y = convert_davis_to_compressor_format(
            davis_path, converted, limit_lines=limit_lines
        )
        t_s = t_last - t_first if t_last is not None and t_first is not None else 0.0
        if t_s <= 0:
            t_s = 1e-9  # avoid div by zero

        # Compress
        ok_c, t_c, err_c = run_cmd(
            [str(exe), "c", str(converted), str(bin_path), str(log_path)],
            cwd=cwd,
        )
        if not ok_c:
            return {
                "name": name,
                "error": f"compress failed: {err_c[:500]}",
                "n_events": n_events,
                "t_s": t_s,
            }

        gamma = bin_path.stat().st_size

        # Decompress
        ok_d, t_d, err_d = run_cmd(
            [str(exe), "d", str(bin_path), str(dec_path)],
            cwd=cwd,
        )
        if not ok_d:
            return {
                "name": name,
                "error": f"decompress failed: {err_d[:500]}",
                "n_events": n_events,
                "t_s": t_s,
                "gamma": gamma,
                "t_c": t_c,
                "CR": (n_events * BYTES_PER_EVENT) / gamma if gamma else None,
            }

        # Statistics
        cr = (n_events * BYTES_PER_EVENT) / gamma
        cs = (n_events * BYTES_PER_EVENT) / t_c if t_c > 0 else None
        ds = (n_events * BYTES_PER_EVENT) / t_d if t_d > 0 else None
        lambda_c = t_c / t_s
        lambda_d = t_d / t_s

        return {
            "name": name,
            "n_events": n_events,
            "t_s": t_s,
            "gamma": gamma,
            "t_c": t_c,
            "t_d": t_d,
            "CR": cr,
            "CS": cs,
            "DS": ds,
            "Lambda_c": lambda_c,
            "Lambda_d": lambda_d,
            "error": None,
        }


def main():
    import argparse
    parser = argparse.ArgumentParser(
        description="Benchmark compression on DAVIS_dataset .txt files"
    )
    parser.add_argument(
        "--limit",
        type=int,
        default=None,
        metavar="N",
        help="Use only first N lines per file (for testing)",
    )
    parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="Keep temporary converted/compressed files for debugging",
    )
    args = parser.parse_args()

    cwd = SCRIPT_DIR
    exe = find_main2(cwd)

    if not exe.exists():
        print(f"Compressor executable not found: {exe}", file=sys.stderr)
        print("Build with `make` (or `build.bat` on Windows), or set DAVIS_BENCHMARK_EXE.", file=sys.stderr)
        sys.exit(1)

    if not DAVIS_DIR.is_dir():
        print(f"DAVIS_dataset folder not found: {DAVIS_DIR}", file=sys.stderr)
        sys.exit(1)

    txt_files = sorted(DAVIS_DIR.glob("*.txt"))
    if not txt_files:
        print(f"No .txt files in {DAVIS_DIR}", file=sys.stderr)
        sys.exit(1)

    print(f"Found {len(txt_files)} .txt files in {DAVIS_DIR}")
    print(f"Using executable: {exe}")
    print("Tip: If you see 'stoi: no conversion', rebuild the C++ binary: make clean && make")
    if args.limit:
        print(f"Limit: first {args.limit} lines per file (testing mode)\n")
    else:
        print()

    results = []
    for path in txt_files:
        print(f"Benchmarking {path.name} ...", flush=True)
        r = benchmark_one(
            path, exe, cwd, keep_temp=args.keep_temp, limit_lines=args.limit
        )
        results.append(r)
        if r.get("error"):
            err = r["error"]
            print(f"  ERROR: {err[:300]}" + ("..." if len(err) > 300 else ""))
        else:
            print(
                f"  N={r['n_events']}, T_s={r['t_s']:.3f}s, gamma={r['gamma']} B, "
                f"CR={r['CR']:.2f}, Lambda_c={r['Lambda_c']:.4f}, Lambda_d={r['Lambda_d']:.4f}"
            )

    # Summary table
    print("\n" + "=" * 100)
    print("RESULTS (per sequence)")
    print("=" * 100)
    header = (
        "File",
        "N_events",
        "T_s(s)",
        "gamma(B)",
        "CR",
        "T_c(s)",
        "T_d(s)",
        "CS(MB/s)",
        "DS(MB/s)",
        "Lambda_c",
        "Lambda_d",
    )
    col_widths = [14, 12, 10, 14, 8, 10, 10, 10, 10, 10, 10]
    fmt = "  ".join("{{:>{}}}".format(w) for w in col_widths)
    print(fmt.format(*header))
    print("-" * 100)

    valid = [r for r in results if r.get("error") is None]
    for r in results:
        if r.get("error"):
            print(f"{r['name']:12}  (failed: {r['error'][:60]}...)")
            continue
        cs_mb = (r["CS"] / 1e6) if r.get("CS") else 0
        ds_mb = (r["DS"] / 1e6) if r.get("DS") else 0
        print(
            fmt.format(
                r["name"][:12],
                r["n_events"],
                f"{r['t_s']:.3f}",
                r["gamma"],
                f"{r['CR']:.2f}",
                f"{r['t_c']:.3f}",
                f"{r['t_d']:.3f}",
                f"{cs_mb:.2f}",
                f"{ds_mb:.2f}",
                f"{r['Lambda_c']:.4f}",
                f"{r['Lambda_d']:.4f}",
            )
        )

    if valid:
        print("-" * 100)
        n_tot = sum(r["n_events"] for r in valid)
        t_s_tot = sum(r["t_s"] for r in valid)
        gamma_tot = sum(r["gamma"] for r in valid)
        t_c_tot = sum(r["t_c"] for r in valid)
        t_d_tot = sum(r["t_d"] for r in valid)
        cr_avg = sum(r["CR"] for r in valid) / len(valid)
        lambda_c_avg = sum(r["Lambda_c"] for r in valid) / len(valid)
        lambda_d_avg = sum(r["Lambda_d"] for r in valid) / len(valid)
        cs_avg = (n_tot * BYTES_PER_EVENT) / t_c_tot if t_c_tot > 0 else 0
        ds_avg = (n_tot * BYTES_PER_EVENT) / t_d_tot if t_d_tot > 0 else 0
        print("Averages / totals (over valid sequences):")
        print(
            f"  Mean CR = {cr_avg:.2f}, Mean Lambda_c = {lambda_c_avg:.4f}, Mean Lambda_d = {lambda_d_avg:.4f}"
        )
        print(
            f"  Overall CS = {cs_avg/1e6:.2f} MB/s, Overall DS = {ds_avg/1e6:.2f} MB/s"
        )
        print(
            f"  Total events = {n_tot}, Total T_s = {t_s_tot:.2f} s, Total gamma = {gamma_tot} B"
        )

    # Write CSV for paper
    out_csv = SCRIPT_DIR / "davis_benchmark_results.csv"
    with open(out_csv, "w") as f:
        f.write(
            "file,n_events,T_s,gamma,t_c,t_d,CR,CS,DS,Lambda_c,Lambda_d\n"
        )
        for r in valid:
            cs = r.get("CS") or 0
            ds = r.get("DS") or 0
            f.write(
                f"{r['name']},{r['n_events']},{r['t_s']},{r['gamma']},"
                f"{r['t_c']},{r['t_d']},{r['CR']},{cs},{ds},"
                f"{r['Lambda_c']},{r['Lambda_d']}\n"
            )
    print(f"\nResults written to {out_csv}")

    return 0 if all(r.get("error") is None for r in results) else 1


if __name__ == "__main__":
    sys.exit(main())
