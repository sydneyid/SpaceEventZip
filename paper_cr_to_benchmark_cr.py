#!/usr/bin/env python3
"""
Convert compression ratio from the point-cloud paper to run_jpeg_xe_benchmark equivalent.

Paper: "Comparison of point-cloud construction strategies for the lossless
        compression of event camera data"
Table 2: CR = input size in bits / encoded size

run_jpeg_xe_benchmark: CR = (N_events * 8) / gamma  [bytes / bytes]

Usage:
  # If paper reports encoded size in BYTES (e.g. kB, MB):
  python paper_cr_to_benchmark_cr.py --paper-cr 12.5
  # -> Benchmark-equivalent CR = 12.5 / 8 = 1.5625

  # If paper reports encoded size in BITS (no conversion):
  python paper_cr_to_benchmark_cr.py --paper-cr 12.5 --encoded-in-bits
  # -> Benchmark-equivalent CR = 12.5
"""

import argparse


def paper_cr_to_benchmark_cr(paper_cr: float, encoded_size_in_bits: bool = False) -> float:
    """
    Convert paper CR to run_jpeg_xe_benchmark CR.

    Paper: CR_paper = input_bits / encoded_size.
    Benchmark: CR_bench = (N_events * 8) / gamma = input_bytes / gamma_bytes.

    - If encoded_size is in BYTES: CR_paper = input_bits / gamma_bytes = 8 * CR_bench
      -> CR_bench = CR_paper / 8
    - If encoded_size is in BITS: CR_paper = input_bits / gamma_bits = CR_bench
      -> CR_bench = CR_paper
    """
    if encoded_size_in_bits:
        return paper_cr
    return paper_cr / 8.0


def benchmark_cr_to_paper_cr(benchmark_cr: float, encoded_size_in_bits: bool = False) -> float:
    """Convert run_jpeg_xe_benchmark CR to paper CR (reverse of above)."""
    if encoded_size_in_bits:
        return benchmark_cr
    return benchmark_cr * 8.0


def main():
    ap = argparse.ArgumentParser(
        description="Convert CR between point-cloud paper and run_jpeg_xe_benchmark"
    )
    ap.add_argument("--paper-cr", type=float, default=None, help="CR from paper (input_bits/encoded_size)")
    ap.add_argument("--benchmark-cr", type=float, default=None, help="CR from run_jpeg_xe_benchmark")
    ap.add_argument(
        "--encoded-in-bits",
        action="store_true",
        help="If set, paper encoded size is in bits (no conversion). Default: encoded size in bytes -> CR_bench = CR_paper/8",
    )
    args = ap.parse_args()

    if args.paper_cr is not None:
        cr_bench = paper_cr_to_benchmark_cr(args.paper_cr, args.encoded_in_bits)
        print(f"Paper CR = {args.paper_cr}")
        print(f"Benchmark-equivalent CR (run_jpeg_xe_benchmark) = {cr_bench}")
        return
    if args.benchmark_cr is not None:
        cr_paper = benchmark_cr_to_paper_cr(args.benchmark_cr, args.encoded_in_bits)
        print(f"Benchmark CR = {args.benchmark_cr}")
        print(f"Paper-equivalent CR (input_bits/encoded_size) = {cr_paper}")
        return
    ap.print_help()
    print("\nExample: python paper_cr_to_benchmark_cr.py --paper-cr 12.5")
    print("         (encoded size in bytes -> benchmark CR = 12.5/8 = 1.5625)")


if __name__ == "__main__":
    main()
