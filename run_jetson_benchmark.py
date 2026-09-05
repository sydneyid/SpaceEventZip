#!/usr/bin/env python3
"""
Embedded / NVIDIA Jetson timing for SpaceEventZip (Main2).

Measures the same metrics as the JPEG-XE paper tables:
  CR = (N * 8) / gamma
  Lambda_c = T_c / T_s
  Lambda_d = T_d / T_s
plus peak RSS and optional tegrastats power.

Does not require ctc_tools. Feed compressor-format files:
  line 1: %geometry:W,H
  then:   x,y,p,timestamp_us

Or a bare JPEG-XE CSV (x,y,p,t) via --geometry.

Example on Jetson Orin Nano:
  sudo nvpmodel -m 0
  sudo jetson_clocks
  make jetson
  python3 run_jetson_benchmark.py \\
      --inputs jetson_inputs/activemarkers_handheld.txt \\
               jetson_inputs/industrial_counting.txt \\
               jetson_inputs/surveillance_startracking.txt \\
      --tegrastats --repeats 3
"""

from __future__ import annotations

import argparse
import csv
import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from typing import List, Optional, Tuple

BYTES_PER_EVENT = 8
SCRIPT_DIR = Path(__file__).resolve().parent


def find_main2() -> Path:
    override = os.environ.get("MAIN2_EXE")
    if override:
        p = Path(override)
        return p if p.is_absolute() else SCRIPT_DIR / p
    for name in ("Main2", "Main2.exe"):
        candidate = SCRIPT_DIR / name
        if candidate.is_file():
            return candidate
    return SCRIPT_DIR / "Main2"


def platform_info() -> dict:
    info = {
        "system": platform.system(),
        "machine": platform.machine(),
        "processor": platform.processor(),
        "python": platform.python_version(),
        "hostname": platform.node(),
    }
    try:
        info["cpu_model"] = Path("/proc/cpuinfo").read_text().split("model name")[-1].split("\n")[0].split(":")[-1].strip()
    except OSError:
        info["cpu_model"] = platform.processor()
    try:
        mem = Path("/proc/meminfo").read_text().split("MemTotal:")[1].split("kB")[0].strip()
        info["mem_total_kb"] = int(mem)
    except (OSError, ValueError, IndexError):
        info["mem_total_kb"] = None
    model = Path("/proc/device-tree/model")
    if model.exists():
        info["device_tree_model"] = model.read_bytes().decode("utf-8", "ignore").strip("\x00").strip()
    return info


def count_events_and_duration(path: Path, geometry_hdr: Optional[str]) -> Tuple[int, float]:
    n = 0
    t_first = None
    t_last = None
    with path.open("r") as f:
        for line in f:
            line = line.strip()
            if not line or line.startswith("%"):
                continue
            if "," in line:
                parts = line.split(",")
            else:
                parts = line.split()
            if len(parts) < 4:
                continue
            t = float(parts[3])
            if t_first is None:
                t_first = t
            t_last = t
            n += 1
    if n == 0:
        raise RuntimeError(f"no events in {path}")
    # JPEG-XE timestamps are microseconds
    t_s = (t_last - t_first) / 1e6 if t_last >= t_first else 0.0
    if t_s <= 0:
        t_s = 1e-9
    _ = geometry_hdr
    return n, t_s


def materialize_input(src: Path, dst: Path, geometry: str, limit_events: Optional[int]) -> Tuple[int, float]:
    """Write compressor input with %geometry header. Returns (N, T_s)."""
    n = 0
    t_first = None
    t_last = None
    with src.open("r") as fin, dst.open("w") as fout:
        first = True
        for raw in fin:
            line = raw.strip()
            if not line:
                continue
            if first:
                first = False
                if line.startswith("%geometry"):
                    fout.write(line + "\n")
                    continue
                fout.write(geometry + "\n")
            elif line.startswith("%"):
                continue
            fout.write(line if line.endswith("\n") else line + "\n")
            if "," in line:
                parts = line.split(",")
            else:
                parts = line.split()
            if len(parts) >= 4:
                t = float(parts[3])
                if t_first is None:
                    t_first = t
                t_last = t
                n += 1
                if limit_events is not None and n >= limit_events:
                    break
    if n == 0:
        raise RuntimeError(f"no events in {src}")
    t_s = (t_last - t_first) / 1e6 if t_last is not None else 1e-9
    if t_s <= 0:
        t_s = 1e-9
    return n, t_s


class TegraSampler:
    def __init__(self, interval_ms: int = 200):
        self.interval_ms = interval_ms
        self.samples = []
        self._stop = threading.Event()
        self._thread = None
        self.bin = shutil.which("tegrastats")

    def start(self):
        if not self.bin:
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, daemon=True)
        self._thread.start()

    def _run(self):
        proc = subprocess.Popen(
            [self.bin, "--interval", str(self.interval_ms)],
            stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
            text=True,
        )
        try:
            while not self._stop.is_set():
                line = proc.stdout.readline()
                if not line:
                    break
                mw = []
                for m in re.finditer(r"(\d+)mW", line):
                    mw.append(int(m.group(1)))
                ram = re.search(r"RAM\s+(\d+)/(\d+)MB", line)
                sample = {"line": line.strip(), "power_mw": mw, "power_sum_mw": sum(mw) if mw else None}
                if ram:
                    sample["ram_mb"] = int(ram.group(1))
                    sample["ram_total_mb"] = int(ram.group(2))
                self.samples.append(sample)
        finally:
            proc.terminate()
            try:
                proc.wait(timeout=2)
            except subprocess.TimeoutExpired:
                proc.kill()

    def stop(self) -> dict:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=3)
        powers = [s["power_sum_mw"] for s in self.samples if s.get("power_sum_mw")]
        rams = [s["ram_mb"] for s in self.samples if s.get("ram_mb") is not None]
        return {
            "n_samples": len(self.samples),
            "mean_power_mw": (sum(powers) / len(powers)) if powers else None,
            "peak_power_mw": max(powers) if powers else None,
            "peak_ram_mb": max(rams) if rams else None,
        }


def peak_rss_kb(pid: int) -> Optional[int]:
    # Linux smaps_rollup; macOS has no equivalent here (benchmark script uses wait + ps).
    try:
        txt = Path(f"/proc/{pid}/status").read_text()
        for line in txt.splitlines():
            if line.startswith("VmHWM:"):
                return int(line.split()[1])
    except (OSError, ValueError):
        return None
    return None


def run_timed(cmd: List[str], cwd: Path, timeout_s: int) -> dict:
    start = time.perf_counter()
    proc = subprocess.Popen(
        cmd,
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    hwm = None
    try:
        while proc.poll() is None:
            cur = peak_rss_kb(proc.pid)
            if cur is not None:
                hwm = cur if hwm is None else max(hwm, cur)
            time.sleep(0.05)
        out, _ = proc.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        proc.kill()
        return {"ok": False, "elapsed": time.perf_counter() - start, "rss_hwm_kb": hwm, "output": "timeout", "returncode": None}
    elapsed = time.perf_counter() - start
    return {
        "ok": proc.returncode == 0,
        "elapsed": elapsed,
        "rss_hwm_kb": hwm,
        "output": out or "",
        "returncode": proc.returncode,
    }


def benchmark_one(
    src: Path,
    compressor: Path,
    work: Path,
    geometry: str,
    limit_events: Optional[int],
    use_tegrastats: bool,
    repeats: int,
) -> dict:
    converted = work / (src.stem + "_in.txt")
    n, t_s = materialize_input(src, converted, geometry, limit_events)
    runs = []
    for i in range(repeats):
        bin_path = work / f"{src.stem}_{i}.bin"
        log_path = work / f"{src.stem}_{i}.log"
        dec_path = work / f"{src.stem}_{i}_dec.txt"
        tegra = TegraSampler() if use_tegrastats else None
        if tegra:
            tegra.start()
        c = run_timed([str(compressor), "c", str(converted), str(bin_path), str(log_path)], work, 7200)
        d = {"ok": False, "elapsed": None, "rss_hwm_kb": None, "output": "", "returncode": None}
        gamma = None
        if c["ok"] and bin_path.exists():
            gamma = bin_path.stat().st_size
            d = run_timed([str(compressor), "d", str(bin_path), str(dec_path)], work, 7200)
        tegra_stats = tegra.stop() if tegra else {}
        t_c = c["elapsed"]
        t_d = d["elapsed"]
        runs.append({
            "repeat": i,
            "compress_ok": c["ok"],
            "decompress_ok": d["ok"],
            "gamma": gamma,
            "t_c": t_c,
            "t_d": t_d,
            "compress_rss_hwm_kb": c["rss_hwm_kb"],
            "decompress_rss_hwm_kb": d["rss_hwm_kb"],
            "compress_returncode": c["returncode"],
            "decompress_returncode": d["returncode"],
            "tegrastats": tegra_stats,
            "compress_tail": (c["output"] or "")[-400:],
        })
    ok_runs = [r for r in runs if r["compress_ok"] and r["gamma"]]
    summary = {
        "name": src.stem,
        "n_events": n,
        "t_s": t_s,
        "error": None if ok_runs else "compress failed",
        "runs": runs,
    }
    if ok_runs:
        t_c = min(r["t_c"] for r in ok_runs)
        t_d_vals = [r["t_d"] for r in ok_runs if r["decompress_ok"] and r["t_d"]]
        t_d = min(t_d_vals) if t_d_vals else None
        gamma = ok_runs[0]["gamma"]
        summary.update({
            "gamma": gamma,
            "t_c": t_c,
            "t_d": t_d,
            "CR": (n * BYTES_PER_EVENT) / gamma,
            "Lambda_c": t_c / t_s,
            "Lambda_d": (t_d / t_s) if t_d else None,
            "peak_rss_mb": max((r["compress_rss_hwm_kb"] or 0) for r in ok_runs) / 1024.0,
            "mean_power_w": None,
            "peak_power_w": None,
        })
        powers = [r["tegrastats"].get("mean_power_mw") for r in ok_runs if r.get("tegrastats")]
        peaks = [r["tegrastats"].get("peak_power_mw") for r in ok_runs if r.get("tegrastats")]
        powers = [p for p in powers if p]
        peaks = [p for p in peaks if p]
        if powers:
            summary["mean_power_w"] = (sum(powers) / len(powers)) / 1000.0
        if peaks:
            summary["peak_power_w"] = max(peaks) / 1000.0
    return summary


def main():
    parser = argparse.ArgumentParser(description="Time SpaceEventZip on Jetson / embedded Linux")
    parser.add_argument("--inputs", nargs="+", required=True, help="CSV/TXT event files")
    parser.add_argument("--geometry", default="%geometry:1280,720")
    parser.add_argument("--limit-events", type=int, default=None)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--tegrastats", action="store_true")
    parser.add_argument("--keep-temp", action="store_true")
    parser.add_argument("--out", default=str(SCRIPT_DIR / "jetson_benchmark_results.csv"))
    args = parser.parse_args()

    compressor = find_main2()
    if not compressor.exists():
        print(f"Main2 not found at {compressor}. Run `make jetson` first.", file=sys.stderr)
        sys.exit(1)

    info = platform_info()
    print("Platform:", json.dumps(info, indent=2))
    print("Compressor:", compressor)
    print()

    work = Path(tempfile.mkdtemp(prefix="jetson_bench_", dir=str(SCRIPT_DIR)))
    results = []
    try:
        for spec in args.inputs:
            src = Path(spec)
            if not src.is_file():
                print(f"MISSING {src}", file=sys.stderr)
                results.append({"name": src.stem, "error": "file not found"})
                continue
            print(f"Benchmarking {src.name} ...", flush=True)
            r = benchmark_one(
                src, compressor, work, args.geometry, args.limit_events, args.tegrastats, args.repeats
            )
            results.append(r)
            if r.get("error"):
                print(f"  ERROR: {r['error']}")
            else:
                print(
                    f"  N={r['n_events']}, T_s={r['t_s']:.3f}s, CR={r['CR']:.2f}, "
                    f"Lambda_c={r['Lambda_c']:.3f}, Lambda_d={r.get('Lambda_d')}, "
                    f"RSS={r['peak_rss_mb']:.0f} MB, "
                    f"P_mean={r.get('mean_power_w')} W, P_peak={r.get('peak_power_w')} W"
                )
    finally:
        if not args.keep_temp:
            shutil.rmtree(work, ignore_errors=True)

    out = Path(args.out)
    fields = [
        "name", "n_events", "t_s", "gamma", "t_c", "t_d", "CR", "Lambda_c", "Lambda_d",
        "peak_rss_mb", "mean_power_w", "peak_power_w", "error",
    ]
    with out.open("w", newline="") as f:
        w = csv.DictWriter(f, fieldnames=fields, extrasaction="ignore")
        w.writeheader()
        for r in results:
            w.writerow(r)
    meta = out.with_suffix(".meta.json")
    meta.write_text(json.dumps({"platform": info, "results": results}, indent=2, default=str))
    print(f"\nWrote {out}")
    print(f"Wrote {meta}")


if __name__ == "__main__":
    main()
