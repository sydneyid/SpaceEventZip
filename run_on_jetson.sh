#!/usr/bin/env bash
# Run onboard timings on an NVIDIA Jetson. Copy this repo to the board first.
set -euo pipefail
cd "$(dirname "$0")"

if [[ -x /usr/bin/nvpmodel ]]; then
  sudo nvpmodel -m 0 || true
fi
if command -v jetson_clocks >/dev/null 2>&1; then
  sudo jetson_clocks || true
fi

make jetson

INPUTS=(jetson_inputs/*.txt)
if [[ ! -e "${INPUTS[0]}" ]]; then
  echo "No jetson_inputs/*.txt — run prepare_jetson_inputs.py on the desktop and copy the folder." >&2
  exit 1
fi

python3 run_jetson_benchmark.py \
  --inputs "${INPUTS[@]}" \
  --tegrastats \
  --repeats 3
