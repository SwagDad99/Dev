#!/usr/bin/env bash
# Full pipeline: model -> heightfield -> mold halves (STL) -> one NC file per half -> check -> preview.
# Usage: ./make_mold.sh MODEL.stl|MODEL.3mf [OUTDIR] [extra build_mold.py options, e.g. --scale 0.65]
set -euo pipefail
here="$(cd "$(dirname "$0")" && pwd)"
model="${1:?usage: make_mold.sh MODEL.stl|MODEL.3mf [OUTDIR] [build_mold options]}"
out="${2:-out}"
shift $(( $# >= 2 ? 2 : 1 ))
mkdir -p "$out"
python3 "$here/heights.py" "$model" "$out/heights.npz"
python3 "$here/build_mold.py" "$out/heights.npz" "$out" "$@"
python3 "$here/cam.py" "$out" A
python3 "$here/cam.py" "$out" B
python3 "$here/check_nc.py" "$out/Mold_Half_A_complete.nc" "$out/Mold_Half_B_complete.nc"
python3 "$here/preview.py" "$out"
