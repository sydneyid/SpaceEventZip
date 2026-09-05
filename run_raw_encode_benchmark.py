#!/usr/bin/env python3
"""
Benchmark RAW encoding speed on the JPEG XE dataset (.xe files).

Uses:
  1. ctc_tools xe_to_csv to convert .xe -> CSV (same as run_jpeg_xe_benchmark).
  2. openeb metavision_evt2_raw_file_encoder to encode CSV (with %geometry) to Prophesee RAW (EVT2).

Input to encoder: CD CSV with optional %geometry:W,H header, lines "x,y,polarity,timestamp".
Output: Prophesee RAW file (EVT2 format). See https://docs.prophesee.ai/stable/data/file_formats/raw.html

Metrics (same as run_jpeg_xe_benchmark):
  - CR: compression ratio = (N_events * 8) / gamma  [input bytes / compressed bytes]
  - CS: compression speed (bytes/s) = (N_events * 8) / T_c
  - DS: decompression speed (bytes/s) = (N_events * 8) / T_d
  - Lambda_c: T_c / T_s,  Lambda_d: T_d / T_s
  where gamma = RAW file size (bytes), T_c = encode time, T_d = decode time, T_s = sequence duration.

Requires:
  - CTC_TOOLS_BUILD with xe_to_csv (same as run_jpeg_xe_benchmark)
  - OPENEB_BUILD with metavision_evt2_raw_file_encoder and metavision_evt2_raw_file_decoder (openeb-main)
"""

import os
import sys
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
JPEG_XE_DIR = SCRIPT_DIR / "jpeg_xe"
CTC_TOOLS_BUILD = Path(os.environ.get("CTC_TOOLS_BUILD", "/Users/sydneydolan/Documents/ctc_tools-main/build"))
OPENEB_BUILD = Path(os.environ.get("OPENEB_BUILD", "/Users/sydneydolan/Documents/openeb-main/build"))
BYTES_PER_EVENT = 8


def run_cmd(cmd, cwd, timeout_s=3600):
    """Run command, return (success, elapsed_sec, stderr+stdout)."""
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
        return False, time.perf_counter() - start, "timeout"
    except FileNotFoundError:
        return False, time.perf_counter() - start, f"executable not found: {cmd[0]}"


def convert_xe_to_csv_with_geometry(
    xe_path: Path,
    csv_path: Path,
    out_path: Path,
    xe_to_csv_bin: Path,
    cwd: Path,
) -> Tuple[int, float, float, int, int]:
    """
    Run xe_to_csv on .xe -> CSV, then write file with %geometry + CSV lines (encoder input).
    Returns (n_events, t_first_sec, t_last_sec, max_x, max_y).
    """
    ok, _, err = run_cmd(
        [str(xe_to_csv_bin), str(xe_path), str(csv_path)],
        cwd=cwd,
    )
    if not ok:
        raise RuntimeError(f"xe_to_csv failed: {err[:500]}")

    n_events = 0
    t_first_us = None
    t_last_us = None
    max_x = 0
    max_y = 0
    with open(csv_path, "r") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            parts = line.split(",")
            if len(parts) != 4:
                continue
            x, y, p = int(parts[0]), int(parts[1]), int(parts[2])
            ts_us = int(parts[3])
            if t_first_us is None:
                t_first_us = ts_us
            t_last_us = ts_us
            max_x = max(max_x, x)
            max_y = max(max_y, y)
            n_events += 1

    if n_events == 0:
        raise ValueError(f"No CD events in {xe_path}")

    t_first_sec = t_first_us / 1e6
    t_last_sec = t_last_us / 1e6

    with open(out_path, "w") as fout:
        fout.write(f"%geometry:{max_x + 1},{max_y + 1}\n")
        with open(csv_path, "r") as fin:
            for line in fin:
                line = line.strip()
                if not line or line.count(",") != 3:
                    continue
                fout.write(line + "\n")

    return n_events, t_first_sec, t_last_sec, max_x, max_y


def benchmark_one(
    xe_path: Path,
    raw_encoder_bin: Path,
    raw_decoder_bin: Path,
    xe_to_csv_bin: Path,
    cwd: Path,
    keep_temp: bool = False,
) -> dict:
    """Convert one .xe to encoder input, run EVT2 RAW encode then decode, return stats (CR, CS, DS as run_jpeg_xe_benchmark)."""
    name = xe_path.stem
    with tempfile.TemporaryDirectory(dir=cwd, delete=not keep_temp) as tmpdir:
        tmpdir = Path(tmpdir)
        csv_path = tmpdir / "events.csv"
        converted = tmpdir / "converted.csv"
        raw_path = tmpdir / "output.raw"
        decoded_csv = tmpdir / "decoded.csv"

        try:
            n_events, t_first, t_last, _, _ = convert_xe_to_csv_with_geometry(
                xe_path, csv_path, converted, xe_to_csv_bin, cwd
            )
        except Exception as e:
            return {
                "name": name,
                "error": f"convert failed: {e!s}",
                "n_events": 0,
                "t_s": 0.0,
            }

        t_s = t_last - t_first if t_last is not None and t_first is not None else 0.0
        if t_s <= 0:
            t_s = 1e-9

        # Encode: metavision_evt2_raw_file_encoder OUTPUT_RAW CD_CSV
        ok_c, t_c, err_c = run_cmd(
            [str(raw_encoder_bin), str(raw_path), str(converted)],
            cwd=cwd,
        )
        if not ok_c:
            return {
                "name": name,
                "error": f"RAW encode failed: {err_c[:500]}",
                "n_events": n_events,
                "t_s": t_s,
            }

        gamma = raw_path.stat().st_size

        # Decode: metavision_evt2_raw_file_decoder INPUT_RAW CD_OUTPUTFILE
        ok_d, t_d, err_d = run_cmd(
            [str(raw_decoder_bin), str(raw_path), str(decoded_csv)],
            cwd=cwd,
        )
        if not ok_d:
            return {
                "name": name,
                "error": f"RAW decode failed: {err_d[:500]}",
                "n_events": n_events,
                "t_s": t_s,
                "gamma": gamma,
                "t_c": t_c,
                "CR": (n_events * BYTES_PER_EVENT) / gamma if gamma else None,
            }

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
        description="Benchmark EVT2 RAW encoding speed on JPEG XE .xe files (using openeb encoder)"
    )
    parser.add_argument(
        "--ctc-build",
        type=str,
        default=None,
        help=f"Path to ctc_tools build dir (default: CTC_TOOLS_BUILD or {CTC_TOOLS_BUILD})",
    )
    parser.add_argument(
        "--openeb-build",
        type=str,
        default=None,
        help=f"Path to openeb build dir with metavision_evt2_raw_file_encoder (default: OPENEB_BUILD or {OPENEB_BUILD})",
    )
    parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="Keep temporary converted/RAW files",
    )
    parser.add_argument(
        "--first-only",
        action="store_true",
        help="Run only the first .xe file (for quick testing)",
    )
    parser.add_argument(
        "--only",
        type=str,
        default=None,
        metavar="NAME",
        help="Run only the .xe file whose name (stem) matches",
    )
    args = parser.parse_args()

    cwd = SCRIPT_DIR
    ctc_build = Path(args.ctc_build or os.environ.get("CTC_TOOLS_BUILD", str(CTC_TOOLS_BUILD)))
    openeb_build = Path(args.openeb_build or os.environ.get("OPENEB_BUILD", str(OPENEB_BUILD)))
    xe_to_csv_bin = ctc_build / "xe_to_csv"
    raw_encoder_bin = openeb_build / "bin" / "metavision_evt2_raw_file_encoder"
    if not raw_encoder_bin.exists():
        raw_encoder_bin = openeb_build / "standalone_samples" / "metavision_evt2_raw_file_encoder"
    if not raw_encoder_bin.exists():
        raw_encoder_bin = openeb_build / "metavision_evt2_raw_file_encoder"

    raw_decoder_bin = openeb_build / "bin" / "metavision_evt2_raw_file_decoder"
    if not raw_decoder_bin.exists():
        raw_decoder_bin = openeb_build / "standalone_samples" / "metavision_evt2_raw_file_decoder"
    if not raw_decoder_bin.exists():
        raw_decoder_bin = openeb_build / "metavision_evt2_raw_file_decoder"

    if not xe_to_csv_bin.exists():
        print(f"xe_to_csv not found: {xe_to_csv_bin}", file=sys.stderr)
        print("Build ctc_tools and set CTC_TOOLS_BUILD.", file=sys.stderr)
        sys.exit(1)
    if not raw_encoder_bin.exists():
        print(f"metavision_evt2_raw_file_encoder not found: {raw_encoder_bin}", file=sys.stderr)
        print("Build openeb (openeb-main): cd openeb-main/build && cmake .. && make", file=sys.stderr)
        print("Then set OPENEB_BUILD to the build directory.", file=sys.stderr)
        sys.exit(1)
    if not raw_decoder_bin.exists():
        print(f"metavision_evt2_raw_file_decoder not found: {raw_decoder_bin}", file=sys.stderr)
        print("Build openeb (openeb-main) to get the decoder.", file=sys.stderr)
        sys.exit(1)
    if not JPEG_XE_DIR.is_dir():
        print(f"jpeg_xe folder not found: {JPEG_XE_DIR}", file=sys.stderr)
        sys.exit(1)

    xe_files = sorted(JPEG_XE_DIR.glob("*.xe"))
    if args.only:
        name = args.only.strip().lower().removesuffix(".xe")
        xe_files = [p for p in xe_files if p.stem.lower() == name]
        if not xe_files:
            print(f"No .xe file matching '{args.only}' in {JPEG_XE_DIR}", file=sys.stderr)
            sys.exit(1)
    elif args.first_only and xe_files:
        xe_files = xe_files[:1]
    if not xe_files:
        print(f"No .xe files in {JPEG_XE_DIR}", file=sys.stderr)
        sys.exit(1)

    print(f"Found {len(xe_files)} .xe files in {JPEG_XE_DIR}")
    print(f"xe_to_csv: {xe_to_csv_bin}")
    print(f"RAW encoder: {raw_encoder_bin}")
    print(f"RAW decoder: {raw_decoder_bin}\n")

    results = []
    for path in xe_files:
        print(f"Benchmarking {path.name} ...", flush=True)
        r = benchmark_one(path, raw_encoder_bin, raw_decoder_bin, xe_to_csv_bin, cwd, keep_temp=args.keep_temp)
        results.append(r)
        if r.get("error"):
            print(f"  ERROR: {r['error'][:300]}" + ("..." if len(r.get('error', '')) > 300 else ""))
        else:
            cs_mb = (r["CS"] / 1e6) if r.get("CS") else 0
            ds_mb = (r["DS"] / 1e6) if r.get("DS") else 0
            print(
                f"  N={r['n_events']}, T_s={r['t_s']:.3f}s, gamma={r['gamma']} B, "
                f"CR={r['CR']:.2f}, T_c={r['t_c']:.3f}s, T_d={r['t_d']:.3f}s, "
                f"CS={cs_mb:.2f} MB/s, DS={ds_mb:.2f} MB/s, Lambda_c={r['Lambda_c']:.4f}, Lambda_d={r['Lambda_d']:.4f}"
            )

    print("\n" + "=" * 100)
    print("RESULTS (RAW encode/decode — same metrics as run_jpeg_xe_benchmark)")
    print("=" * 100)
    header = (
        "File", "N_events", "T_s(s)", "gamma(B)", "CR",
        "T_c(s)", "T_d(s)", "CS(MB/s)", "DS(MB/s)", "Lambda_c", "Lambda_d",
    )
    col_widths = [14, 12, 10, 14, 8, 10, 10, 10, 10, 10, 10]
    fmt = "  ".join("{{:>{}}}".format(w) for w in col_widths)
    print(fmt.format(*header))
    print("-" * 100)

    valid = [r for r in results if r.get("error") is None]
    for r in results:
        if r.get("error"):
            print(f"{r['name'][:14]:14}  (failed: {r['error'][:55]}...)")
            continue
        cs_mb = (r["CS"] / 1e6) if r.get("CS") else 0
        ds_mb = (r["DS"] / 1e6) if r.get("DS") else 0
        print(
            fmt.format(
                r["name"][:14], r["n_events"], f"{r['t_s']:.3f}", r["gamma"],
                f"{r['CR']:.2f}", f"{r['t_c']:.3f}", f"{r['t_d']:.3f}",
                f"{cs_mb:.2f}", f"{ds_mb:.2f}", f"{r['Lambda_c']:.4f}", f"{r['Lambda_d']:.4f}",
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
        print(f"  Mean CR = {cr_avg:.2f}, Mean Lambda_c = {lambda_c_avg:.4f}, Mean Lambda_d = {lambda_d_avg:.4f}")
        print(f"  Overall CS = {cs_avg/1e6:.2f} MB/s, Overall DS = {ds_avg/1e6:.2f} MB/s")
        print(f"  Total events = {n_tot}, Total T_s = {t_s_tot:.2f} s, Total gamma = {gamma_tot} B")

    out_csv = SCRIPT_DIR / "raw_encode_benchmark_results.csv"
    with open(out_csv, "w") as f:
        f.write("file,n_events,T_s,gamma,t_c,t_d,CR,CS,DS,Lambda_c,Lambda_d\n")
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
