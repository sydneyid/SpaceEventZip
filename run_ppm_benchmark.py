#!/usr/bin/env python3
"""
Benchmark PPM-C (Prediction by Partial Matching) compression on the JPEG XE dataset (.xe files).

Uses the same pipeline as run_jpeg_xe_benchmark and run_7zip_benchmark:
  1. ctc_tools xe_to_csv to convert .xe -> CSV (or --csv to use an existing CSV).
  2. Build converted file: %geometry:W,H + lines "x,y,p,timestamp".
  3. Compress: ppm -c <input.txt> <order>  -> writes <input>.ppmc
  4. Decompress: ppm -e <input.ppmc>  -> overwrites <input> with decoded content

PPM-C: https://github.com/gustavosobral/ppm-c
  - Build: clone repo, then make clean && make  (produces executable "ppm")
  - Compress: ppm -c input.txt <order>   (order is context length, e.g. 5)
  - Extract:  ppm -e input.txt.ppmc

Metrics (same as run_jpeg_xe_benchmark):
  - CR = (N_events * 8) / gamma
  - CS = (N_events * 8) / T_c,  DS = (N_events * 8) / T_d
  - Lambda_c = T_c / T_s,  Lambda_d = T_d / T_s

Requires:
  - CTC_TOOLS_BUILD with xe_to_csv (unless --csv is used).
  - PPM-C built: ppm on PATH, or set PPM_C_BIN to path to ppm, or PPM_C_BUILD to ppm-c repo dir.
  - --timeout: optional; default is longer when --only or --csv (for large files like structuredlight_fan).
"""

import os
import shutil
import sys
import subprocess
import tempfile
import time
from pathlib import Path
from typing import Optional, Tuple

SCRIPT_DIR = Path(__file__).resolve().parent
JPEG_XE_DIR = SCRIPT_DIR / "jpeg_xe"
CTC_TOOLS_BUILD = Path(os.environ.get("CTC_TOOLS_BUILD", "/Users/sydneydolan/Documents/ctc_tools-main/build"))
BYTES_PER_EVENT = 8
PPM_C_BIN = os.environ.get("PPM_C_BIN", "/Users/sydneydolan/Documents/ppm-c/ppm")
DEFAULT_ORDER = 5
DEFAULT_TIMEOUT_S = 3600
# When running a single file (--only), use longer timeout for large sequences (e.g. structuredlight_fan ~90M events)
SINGLE_FILE_TIMEOUT_S = 28800  # 8 hours


def resolve_ppm_bin(ppm_cmd: str, cwd: Path) -> Path:
    """
    Resolve path to ppm executable.
    Tries: PPM_C_BIN env / --ppm-bin, then cwd, then PATH via shutil.which,
    then PPM_C_BUILD env (path to ppm-c repo) with /ppm.
    """
    # Explicit path
    p = Path(ppm_cmd)
    if p.is_absolute() and p.exists():
        return p
    if not p.is_absolute():
        in_cwd = cwd / ppm_cmd
        if in_cwd.exists():
            return in_cwd
    # Bare "ppm" on PATH
    which = shutil.which(ppm_cmd)
    if which:
        return Path(which)
    # PPM_C_BUILD: e.g. /path/to/ppm-c (repo root) -> /path/to/ppm-c/ppm
    build = os.environ.get("PPM_C_BUILD")
    if build:
        for candidate in [Path(build) / "ppm", Path(build) / "ppm-c" / "ppm"]:
            if candidate.exists():
                return candidate
    return Path(ppm_cmd)  # leave as-is so run_cmd reports "executable not found: ppm"


def run_cmd(cmd, cwd, timeout_s=None):
    """Run command, return (success, elapsed_sec, stderr+stdout)."""
    if timeout_s is None:
        timeout_s = DEFAULT_TIMEOUT_S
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
        return False, time.perf_counter() - start, f"timeout ({timeout_s}s)"
    except FileNotFoundError:
        return False, time.perf_counter() - start, f"executable not found: {cmd[0]}"


def build_converted_from_csv(
    csv_path: Path,
    out_path: Path,
    limit_events: Optional[int] = None,
) -> Tuple[int, float, float, int, int]:
    """
    Build compressor input from an existing CSV (no xe_to_csv).
    Format: x,y,p,timestamp per line (no header).
    If limit_events is set, use only the first N event lines.
    Returns (n_events, t_first_sec, t_last_sec, max_x, max_y).
    """
    n_events = 0
    t_first_us = None
    t_last_us = None
    max_x = 0
    max_y = 0
    lines_to_write = []
    with open(csv_path, "r") as f:
        for line in f:
            if limit_events is not None and n_events >= limit_events:
                break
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
            lines_to_write.append(line)

    if n_events == 0:
        raise ValueError(f"No CD events in {csv_path}")

    t_first_sec = t_first_us / 1e6
    t_last_sec = t_last_us / 1e6

    with open(out_path, "w") as fout:
        fout.write(f"%geometry:{max_x + 1},{max_y + 1}\n")
        for ln in lines_to_write:
            fout.write(ln + "\n")

    return n_events, t_first_sec, t_last_sec, max_x, max_y


def convert_xe_to_compressor_format(
    xe_path: Path,
    csv_path: Path,
    out_path: Path,
    xe_to_csv_bin: Path,
    cwd: Path,
    limit_events: Optional[int] = None,
) -> Tuple[int, float, float, int, int]:
    """
    Run xe_to_csv on .xe -> CSV, then write compressor input (geometry + CSV lines).
    If limit_events is set, only the first limit_events lines are written.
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
            if limit_events is not None and n_events >= limit_events:
                break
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

    written = 0
    with open(out_path, "w") as fout:
        fout.write(f"%geometry:{max_x + 1},{max_y + 1}\n")
        with open(csv_path, "r") as fin:
            for line in fin:
                if written >= n_events:
                    break
                line = line.strip()
                if not line or line.count(",") != 3:
                    continue
                fout.write(line + "\n")
                written += 1

    return n_events, t_first_sec, t_last_sec, max_x, max_y


def benchmark_one(
    xe_path: Optional[Path],
    xe_to_csv_bin: Path,
    ppm_bin: Path,
    cwd: Path,
    order: int = DEFAULT_ORDER,
    keep_temp: bool = False,
    limit_events: Optional[int] = None,
    csv_path: Optional[Path] = None,
    timeout_s: Optional[int] = None,
) -> dict:
    """Convert one .xe (or use existing CSV) to compressor format, run PPM-C compress + decompress, return stats. One of xe_path or csv_path must be set."""
    if timeout_s is None:
        timeout_s = DEFAULT_TIMEOUT_S
    if (xe_path is None) == (csv_path is None):
        raise ValueError("exactly one of xe_path or csv_path must be set")
    name = (csv_path or xe_path).stem
    with tempfile.TemporaryDirectory(dir=cwd, delete=not keep_temp) as tmpdir:
        tmpdir = Path(tmpdir)
        tmp_csv = tmpdir / "events.csv"
        converted = tmpdir / "converted.txt"
        # PPM-C writes <input>.ppmc and extract overwrites <input>; use a copy so we don't lose original
        ppm_in = tmpdir / "ppm_in.txt"

        try:
            if csv_path is not None:
                n_events, t_first, t_last, _, _ = build_converted_from_csv(
                    csv_path, converted, limit_events=limit_events
                )
            else:
                n_events, t_first, t_last, _, _ = convert_xe_to_compressor_format(
                    xe_path, tmp_csv, converted, xe_to_csv_bin, cwd, limit_events=limit_events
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

        shutil.copy2(converted, ppm_in)

        # Compress: ppm -c ppm_in.txt <order>  -> ppm_in.txt.ppmc
        ok_c, t_c, err_c = run_cmd(
            [str(ppm_bin), "-c", str(ppm_in), str(order)],
            cwd=cwd,
            timeout_s=timeout_s,
        )
        if not ok_c:
            return {
                "name": name,
                "error": f"ppm compress failed: {err_c[:500]}",
                "n_events": n_events,
                "t_s": t_s,
            }

        ppm_archive = tmpdir / "ppm_in.txt.ppmc"
        if not ppm_archive.exists():
            return {
                "name": name,
                "error": "ppm did not produce .ppmc file",
                "n_events": n_events,
                "t_s": t_s,
            }
        gamma = ppm_archive.stat().st_size

        # Decompress: ppm -e ppm_in.txt.ppmc  -> overwrites ppm_in.txt
        ok_d, t_d, err_d = run_cmd(
            [str(ppm_bin), "-e", str(ppm_archive)],
            cwd=cwd,
            timeout_s=timeout_s,
        )
        if not ok_d:
            return {
                "name": name,
                "error": f"ppm extract failed: {err_d[:500]}",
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
        description="Benchmark PPM-C (Prediction by Partial Matching) on JPEG XE .xe files (same metrics as run_jpeg_xe_benchmark)"
    )
    parser.add_argument(
        "--ctc-build",
        type=str,
        default=None,
        help=f"Path to ctc_tools build dir (default: CTC_TOOLS_BUILD or {CTC_TOOLS_BUILD})",
    )
    parser.add_argument(
        "--ppm-bin",
        type=str,
        default=None,
        dest="ppm",
        metavar="PATH",
        help="Path to ppm executable (default: PPM_C_BIN env or 'ppm')",
    )
    parser.add_argument(
        "--order",
        type=int,
        default=DEFAULT_ORDER,
        metavar="K",
        help=f"PPM context order for compression (default: {DEFAULT_ORDER})",
    )
    parser.add_argument(
        "--keep-temp",
        action="store_true",
        help="Keep temporary converted/compressed files",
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
    parser.add_argument(
        "--limit-events",
        type=int,
        default=None,
        metavar="N",
        help="Use only the first N events per file (avoids OOM on very large sequences; PPM-C loads full file into memory)",
    )
    parser.add_argument(
        "--csv",
        type=str,
        default=None,
        metavar="PATH",
        help="Use an existing CSV instead of xe_to_csv (e.g. pre-cut subset for large files like structuredlight_fan)",
    )
    parser.add_argument(
        "--timeout",
        type=int,
        default=None,
        metavar="SEC",
        help=f"Timeout in seconds for ppm compress/extract (default: {SINGLE_FILE_TIMEOUT_S} when --only, else {DEFAULT_TIMEOUT_S})",
    )
    args = parser.parse_args()

    cwd = SCRIPT_DIR
    ctc_build = Path(args.ctc_build or os.environ.get("CTC_TOOLS_BUILD", str(CTC_TOOLS_BUILD)))
    xe_to_csv_bin = ctc_build / "xe_to_csv"
    ppm_cmd = args.ppm or os.environ.get("PPM_C_BIN", PPM_C_BIN)
    ppm_bin = resolve_ppm_bin(ppm_cmd, cwd)

    if args.csv is not None:
        csv_path = Path(args.csv)
        if not csv_path.is_absolute():
            csv_path = cwd / csv_path
        if not csv_path.exists():
            print(f"CSV not found: {csv_path}", file=sys.stderr)
            sys.exit(1)
        xe_files = []  # will run one "virtual" file from CSV
        csv_for_run = [csv_path]
    else:
        csv_for_run = None
        if not xe_to_csv_bin.exists():
            print(f"xe_to_csv not found: {xe_to_csv_bin}", file=sys.stderr)
            print("Build ctc_tools and set CTC_TOOLS_BUILD.", file=sys.stderr)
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

    # Probe ppm: success if returncode 0 or if -h printed help (some builds exit non-zero for -h)
    ok_ppm, _, err_ppm = run_cmd([str(ppm_bin), "-h"], cwd=cwd)
    ppm_ok = ok_ppm or ("Usage" in err_ppm and "PPM" in err_ppm)
    if not ppm_ok:
        print(f"ppm not found or failed: {err_ppm[:300]}", file=sys.stderr)
        print("Build PPM-C: git clone https://github.com/gustavosobral/ppm-c && cd ppm-c && make clean && make", file=sys.stderr)
        print("Then set PPM_C_BIN (or PPM_C_BUILD) to path to ppm, or put ppm on PATH.", file=sys.stderr)
        sys.exit(1)

    timeout_s = args.timeout
    if timeout_s is None:
        timeout_s = SINGLE_FILE_TIMEOUT_S if (args.only or args.csv) else DEFAULT_TIMEOUT_S

    if args.limit_events is not None:
        print(f"Limit: first {args.limit_events} events per file\n")
    if args.csv:
        print(f"Using CSV: {csv_for_run[0]}")
    else:
        print(f"Found {len(xe_files)} .xe files in {JPEG_XE_DIR}")
    print(f"xe_to_csv: {xe_to_csv_bin}")
    print(f"PPM-C: {ppm_bin} (order={args.order}), timeout={timeout_s}s\n")

    results = []
    if csv_for_run is not None:
        for path in csv_for_run:
            print(f"Benchmarking {path.name} ...", flush=True)
            r = benchmark_one(
                None, xe_to_csv_bin, ppm_bin, cwd,
                order=args.order,
                keep_temp=args.keep_temp,
                limit_events=args.limit_events,
                csv_path=path,
                timeout_s=timeout_s,
            )
            results.append(r)
    else:
        for path in xe_files:
            print(f"Benchmarking {path.name} ...", flush=True)
            r = benchmark_one(
                path, xe_to_csv_bin, ppm_bin, cwd,
                order=args.order,
                keep_temp=args.keep_temp,
                limit_events=args.limit_events,
                timeout_s=timeout_s,
            )
            results.append(r)
        if r.get("error"):
            print(f"  ERROR: {r['error'][:300]}" + ("..." if len(r.get("error", "")) > 300 else ""))
        else:
            cs_mb = (r["CS"] / 1e6) if r.get("CS") else 0
            ds_mb = (r["DS"] / 1e6) if r.get("DS") else 0
            print(
                f"  N={r['n_events']}, T_s={r['t_s']:.3f}s, gamma={r['gamma']} B, "
                f"CR={r['CR']:.2f}, T_c={r['t_c']:.3f}s, T_d={r['t_d']:.3f}s, "
                f"CS={cs_mb:.2f} MB/s, DS={ds_mb:.2f} MB/s, Lambda_c={r['Lambda_c']:.4f}, Lambda_d={r['Lambda_d']:.4f}"
            )

    print("\n" + "=" * 100)
    print("RESULTS (PPM-C — same metrics as run_jpeg_xe_benchmark)")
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

    out_csv = SCRIPT_DIR / "ppm_benchmark_results.csv"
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
