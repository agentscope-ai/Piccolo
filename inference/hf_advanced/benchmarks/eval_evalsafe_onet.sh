#!/usr/bin/env bash
set -euo pipefail

case "${1:-}" in
  --help|-h)
    printf 'Usage: %s MODEL_DIR [OUTPUT_DIR]\n' "${0##*/}"
    printf '%s\n' 'PRECISION=bf16|nvfp4|nvfp4-sim (default: bf16)' \
      'EVALSAFE_DATA uses an existing dataset download; BENCHMARK_CACHE overrides the cache directory.'
    exit 0 ;;
esac
if [[ $# -lt 1 || $# -gt 2 ]]; then
  printf 'Usage: %s MODEL_DIR [OUTPUT_DIR]\n' "${0##*/}" >&2
  exit 2
fi
if [[ ! -f "$1/config.json" ]]; then
  printf 'Checkpoint not found: %s\n' "$1" >&2
  exit 1
fi

benchmark_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd -P)
project=$(dirname -- "$benchmark_dir")
python="$project/.venv/bin/python"
model=$(cd -- "$1" && pwd -P)
precision=${PRECISION:-bf16}
sync_options=(--project "$project" --inexact --extra evalsafe)
case "$precision" in
  bf16|nvfp4-sim) ;;
  nvfp4) sync_options+=(--extra nvfp4) ;;
  *) printf 'Unsupported PRECISION: %s\n' "$precision" >&2; exit 2 ;;
esac
uv sync "${sync_options[@]}"

revision=bda14bdd85be4d93140a842332359f526543b314
data=${EVALSAFE_DATA:-"${BENCHMARK_CACHE:-"$project/.cache"}/evalsafe-onet/$revision"}
if [[ ! -f $data/data/cases.parquet || ! -f $data/data/questions.parquet ]]; then
  if [[ -n ${EVALSAFE_DATA:-} ]]; then
    printf 'EVALSAFE_DATA must contain data/cases.parquet and data/questions.parquet: %s\n' "$data" >&2
    exit 1
  fi
  "$project/.venv/bin/hf" download --repo-type dataset typesafeAI/evalsafe-onet \
    --revision "$revision" --local-dir "$data"
fi
data=$(cd -- "$data" && pwd -P)

out=${2:-}
if [[ -z $out ]]; then
  mkdir -p -- "$project/runs"
  out=$(mktemp -d "$project/runs/evalsafe-$precision.XXXXXXXX")
else
  mkdir -p -- "$out"
  out=$(cd -- "$out" && pwd -P)
fi
exec 9>"$out/.run.lock"
if ! flock -n 9; then
  printf 'Run directory is already in use: %s\n' "$out" >&2
  exit 1
fi
export CUDA_DEVICE_ORDER=${CUDA_DEVICE_ORDER:-PCI_BUS_ID}
export PYTHONDONTWRITEBYTECODE=1
export PYTHONPATH="$benchmark_dir:$project"

"$python" -u -m piccolo_evalsafe_onet run "$model" "$precision" "$data" "$out"
