#!/usr/bin/env python3
"""
Prepare a small Jetson bundle: converter-format TXT files for the lightweight
JPEG-XE scenes (the SSA-relevant subset), plus sources.

On the Mac (has jpeg_xe/*.xe and optionally ctc_tools):
  python3 prepare_jetson_inputs.py

This writes jetson_inputs/*.txt that you copy to the Jetson together with
the C++ sources. Star-tracking uses the existing CSV (no xe_to_csv needed).
Other sequences are converted if CTC_TOOLS_BUILD/xe_to_csv is present;
otherwise they are skipped with a warning.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Optional

SCRIPT_DIR = Path(__file__).resolve().parent
JPEG_XE_DIR = SCRIPT_DIR / "jpeg_xe"
OUT_DIR = SCRIPT_DIR / "jetson_inputs"
LIGHTWEIGHT = [
    "activemarkers_handheld",
    "industrial_counting",
    "industrial_spray",
    "surveillance_startracking",
    "industrial_fluidflow",
]
DEFAULT_GEOMETRY = "%geometry:1280,720"
CTC_TOOLS_BUILD = Path(os.environ.get("CTC_TOOLS_BUILD", "/Users/sydneydolan/Documents/ctc_tools-main/build"))


def write_from_csv(csv_path: Path, out_path: Path, geometry: str, limit: Optional[int] = None) -> int:
    n = 0
    with csv_path.open("r") as fin, out_path.open("w") as fout:
        fout.write(geometry + "\n")
        for line in fin:
            line = line.strip()
            if not line or line.startswith("%"):
                continue
            fout.write(line + "\n")
            n += 1
            if limit is not None and n >= limit:
                break
    return n


def convert_xe(xe_path: Path, out_path: Path, xe_to_csv: Path, limit: Optional[int] = None) -> int:
    tmp_csv = out_path.with_suffix(".tmp.csv")
    r = subprocess.run([str(xe_to_csv), str(xe_path), str(tmp_csv)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(r.stderr or r.stdout or "xe_to_csv failed")
    n = write_from_csv(tmp_csv, out_path, DEFAULT_GEOMETRY, limit)
    tmp_csv.unlink(missing_ok=True)
    return n


def main():
    OUT_DIR.mkdir(exist_ok=True)
    xe_to_csv = CTC_TOOLS_BUILD / "xe_to_csv"
    limit = None
    if "--limit-events" in sys.argv:
        limit = int(sys.argv[sys.argv.index("--limit-events") + 1])

    for stem in LIGHTWEIGHT:
        out = OUT_DIR / f"{stem}.txt"
        csv_path = JPEG_XE_DIR / f"{stem}.csv"
        xe_path = JPEG_XE_DIR / f"{stem}.xe"
        print(f"{stem} ...", flush=True)
        try:
            if csv_path.is_file():
                n = write_from_csv(csv_path, out, DEFAULT_GEOMETRY, limit)
            elif xe_path.is_file() and xe_to_csv.is_file():
                n = convert_xe(xe_path, out, xe_to_csv, limit)
            elif xe_path.is_file():
                print(f"  skip: need {xe_to_csv} to convert {xe_path.name}")
                continue
            else:
                print("  skip: no csv/xe")
                continue
        except Exception as e:
            print(f"  failed: {e}")
            continue
        mb = out.stat().st_size / 1e6
        print(f"  wrote {out.name}: {n} events, {mb:.1f} MB")

    print("\nCopy to the Jetson:")
    print("  rsync -av --exclude jpeg_xe --exclude '*.xe' --exclude Main2 \\")
    print(f"    {SCRIPT_DIR}/  jetson:~/SpaceEventZip/")
    print("  rsync -av jetson_inputs/ jetson:~/SpaceEventZip/jetson_inputs/")


if __name__ == "__main__":
    main()
