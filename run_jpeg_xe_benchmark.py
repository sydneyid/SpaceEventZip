#!/usr/bin/env python3
"""
Benchmark compression on JPEG XE dataset (.xe files).

Uses ctc_tools (https://gitlab.com/wg1/jpegxe/ctc_tools) to convert .xe to CSV, then
produces compressor input: first line "%geometry:W,H", then lines "x,y,p,timestamp"
(comma-separated). XE CSV format from xe_to_csv is x,y,polarity,timestamp (timestamp in
microseconds). Sequence duration T_s = (t_last - t_first) / 1e6 seconds.

Same metrics as run_davis_benchmark:
  - CR = (N_events * 8) / gamma
  - CS = (N_events * 8) / T_c,  DS = (N_events * 8) / T_d
  - Lambda_c = T_c / T_s,  Lambda_d = T_d / T_s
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


def run_cmd(cmd, cwd, timeout_s=3600):
    """Run command, return (success, elapsed_sec, stderr+stdout, returncode|None)."""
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
        return r.returncode == 0, elapsed, (r.stderr or "") + (r.stdout or ""), r.returncode
    except subprocess.TimeoutExpired:
        return False, time.perf_counter() - start, "timeout", None
    except FileNotFoundError:
        return False, time.perf_counter() - start, f"executable not found: {cmd[0]}", None


def _compress_error_summary(full_output: str, max_len: int = 400) -> str:
    """Extract a short error summary from compressor stderr+stdout (exit != 0)."""
    if not full_output or len(full_output.strip()) == 0:
        return "compressor exited with error (no output)"
    lines = [ln.strip() for ln in full_output.strip().splitlines() if ln.strip()]
    # Prefer lines that look like errors (not success messages).
    # Do not include "Expected" - Main2 prints "Expected separator: ','" as info, not the failure.
    error_keywords = (
        "error", "fail", "Error", "Failed", "exception", "invalid",
        "cannot", "could not", "Error:",
    )
    error_lines = [
        ln for ln in lines
        if any(kw in ln for kw in error_keywords) and "Successfully" not in ln
    ]
    if error_lines:
        summary = " ".join(error_lines)
    else:
        # Use last line only if it doesn't look like success; else generic message
        last = lines[-1] if lines else full_output.strip()
        if "Successfully" not in last:
            summary = last
        else:
            summary = (
                "compressor failed after conversion (no error line captured; "
                "possible crash or resource limit—try --limit-events)"
            )
    if len(summary) > max_len:
        summary = summary[: max_len - 3] + "..."
    return summary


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
    If limit_events is set, only the first limit_events lines are written (for testing).
    Returns (n_events, t_first_sec, t_last_sec, max_x, max_y).
    Timestamp in XE CSV is microseconds; T_s = (t_last - t_first) / 1e6.
    """
    ok, _, err, _ = run_cmd(
        [str(xe_to_csv_bin), str(xe_path), str(csv_path)],
        cwd=cwd,
    )
    if not ok:
        raise RuntimeError(f"xe_to_csv failed: {err[:500]}")

    # Pass 1: get stats (no full file in memory); stop at limit_events if set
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

    # Pass 2: write compressor file (geometry + CSV lines), up to n_events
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
    xe_path: Path,
    compressor_exe: Path,
    xe_to_csv_bin: Path,
    cwd: Path,
    keep_temp: bool = False,
    limit_events: Optional[int] = None,
) -> dict:
    """Convert one .xe to compressor format, run compress/decompress, return stats."""
    name = xe_path.stem
    with tempfile.TemporaryDirectory(dir=cwd, delete=not keep_temp) as tmpdir:
        tmpdir = Path(tmpdir)
        csv_path = tmpdir / "events.csv"
        converted = tmpdir / "converted.txt"
        bin_path = tmpdir / "out.bin"
        log_path = tmpdir / "log.txt"
        dec_path = tmpdir / "decompressed.txt"

        try:
            n_events, t_first, t_last, _, _ = convert_xe_to_compressor_format(
                xe_path, csv_path, converted, xe_to_csv_bin, cwd,
                limit_events=limit_events,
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

        ok_c, t_c, err_c, ret_c = run_cmd(
            [str(compressor_exe), "c", str(converted), str(bin_path), str(log_path)],
            cwd=cwd,
        )
        if not ok_c:
            summary = _compress_error_summary(err_c)
            # Exit 139 (Linux) or -11 (macOS) = SIGSEGV
            if ret_c in (139, -11):
                summary = "compressor crashed (segfault). " + summary
            # Write full compressor output and copy converted input for debugging
            debug_path = cwd / "jpeg_xe_benchmark_last_compress_error.txt"
            copy_path = cwd / "jpeg_xe_benchmark_last_converted.txt"
            try:
                with open(debug_path, "w") as f:
                    f.write(f"# Compressor: {compressor_exe}\n")
                    f.write(f"# Input: {converted} (n_events={n_events})\n")
                    f.write("# --- stdout+stderr ---\n")
                    f.write(err_c)
                shutil.copy2(converted, copy_path)
            except OSError:
                pass
            return {
                "name": name,
                "error": f"compress failed (conversion OK, {n_events} events): {summary}",
                "n_events": n_events,
                "t_s": t_s,
                "debug_path": str(debug_path),
                "copy_path": str(copy_path),
            }

        gamma = bin_path.stat().st_size

        ok_d, t_d, err_d, ret_d = run_cmd(
            [str(compressor_exe), "d", str(bin_path), str(dec_path)],
            cwd=cwd,
        )
        if not ok_d:
            summary = _compress_error_summary(err_d)
            if ret_d in (139, -11):
                summary = "compressor crashed (segfault). " + summary
            return {
                "name": name,
                "error": f"decompress failed: {summary}",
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
        description="Benchmark compression on JPEG XE .xe files (using ctc_tools xe_to_csv)"
    )
    parser.add_argument(
        "--ctc-build",
        type=str,
        default=None,
        help=f"Path to ctc_tools build dir (default: CTC_TOOLS_BUILD or {CTC_TOOLS_BUILD})",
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
        help="Run only the .xe file whose name (stem) matches, e.g. surveillance_startracking",
    )
    parser.add_argument(
        "--limit-events",
        type=int,
        default=None,
        metavar="N",
        help="Use only the first N events per file (avoids OOM/segfault on very large sequences, e.g. 50M+)",
    )
    args = parser.parse_args()

    cwd = SCRIPT_DIR
    ctc_build = Path(args.ctc_build or os.environ.get("CTC_TOOLS_BUILD", str(CTC_TOOLS_BUILD)))
    xe_to_csv_bin = ctc_build / "xe_to_csv"
    compressor_exe = find_main2(cwd)
    if not compressor_exe.is_absolute():
        compressor_exe = cwd / compressor_exe

    if not xe_to_csv_bin.exists():
        print(f"xe_to_csv not found: {xe_to_csv_bin}", file=sys.stderr)
        print("Build ctc_tools (see https://gitlab.com/wg1/jpegxe/ctc_tools) and set CTC_TOOLS_BUILD.", file=sys.stderr)
        sys.exit(1)
    if not compressor_exe.exists():
        print(f"Compressor not found: {compressor_exe}", file=sys.stderr)
        print("Build Main2 (`make` or `build.bat`) and/or set DAVIS_BENCHMARK_EXE.", file=sys.stderr)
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
    print(f"Compressor: {compressor_exe}\n")

    if args.limit_events is not None:
        print(f"Limit: first {args.limit_events} events per file\n")

    results = []
    for path in xe_files:
        print(f"Benchmarking {path.name} ...", flush=True)
        r = benchmark_one(
            path, compressor_exe, xe_to_csv_bin, cwd,
            keep_temp=args.keep_temp,
            limit_events=args.limit_events,
        )
        results.append(r)
        if r.get("error"):
            err = r["error"]
            print(f"  ERROR: {err[:300]}" + ("..." if len(err) > 300 else ""))
            if r.get("debug_path"):
                print(f"  Full compressor output: {r['debug_path']}")
            if r.get("copy_path"):
                inp = Path(r["copy_path"]).name
                print(f"  To reproduce: {compressor_exe.name} c {inp} out.bin log.txt")
        else:
            cs_mb = (r["CS"] / 1e6) if r.get("CS") else 0
            ds_mb = (r["DS"] / 1e6) if r.get("DS") else 0
            print(
                f"  N={r['n_events']}, T_s={r['t_s']:.3f}s, gamma={r['gamma']} B, "
                f"CR={r['CR']:.2f}, Lambda_c={r['Lambda_c']:.4f}, Lambda_d={r['Lambda_d']:.4f}"
            )

    # Table
    print("\n" + "=" * 100)
    print("RESULTS (per sequence)")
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
            print(f"{r['name']:14}  (failed: {r['error'][:55]}...)")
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

    out_csv = SCRIPT_DIR / "jpeg_xe_benchmark_results.csv"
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
