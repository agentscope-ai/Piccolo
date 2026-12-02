#!/usr/bin/env bash
set -euo pipefail

case "${1:-}" in
  --help|-h)
    printf 'Usage: %s MODEL_DIR [OUTPUT_DIR]\n' "${0##*/}"
    printf '%s\n' 'PRECISION=bf16|nvfp4|nvfp4-sim (default: bf16)' \
      'BENCHMARK_CACHE overrides the cache directory; BENCHMARK_CODE reuses a pinned checkout.'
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
sync_options=(--project "$project" --inexact)
case "$precision" in
  bf16|nvfp4-sim) ;;
  nvfp4) sync_options+=(--extra nvfp4) ;;
  *) printf 'Unsupported PRECISION: %s\n' "$precision" >&2; exit 2 ;;
esac

revision=5010f6aa899dd268aae8b0b9dbc4665e02999443
if [[ -n ${BENCHMARK_CODE:-} ]]; then
  checkout=$BENCHMARK_CODE
  if [[ $(git -C "$checkout" rev-parse HEAD) != "$revision" ]]; then
    printf 'Expected a benchmark checkout at %s: %s\n' "$revision" "$checkout" >&2
    exit 1
  fi
else
  cache=${BENCHMARK_CACHE:-"$project/.cache"}/data
  checkout="$cache/$revision"
  if [[ ! -d $checkout ]]; then
    mkdir -p -- "$cache"
    git clone https://github.com/datajuicer/DataJevBench.git "$checkout"
  fi
  if [[ $(git -C "$checkout" rev-parse HEAD) != "$revision" ]]; then
    git -C "$checkout" checkout --detach "$revision"
  fi
fi
checkout=$(cd -- "$checkout" && pwd -P)
uv sync "${sync_options[@]}"

out=${2:-}
if [[ -z $out ]]; then
  mkdir -p -- "$project/runs"
  out=$(mktemp -d "$project/runs/data-$precision.XXXXXXXX")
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
export PYTHONPATH="$checkout:$benchmark_dir:$project"
cd -- "$checkout"

printf 'DataJevBench results: %s\n' "$out"
tmp=$(mktemp -d)
trap 'rm -rf -- "$tmp"' EXIT
"$python" "$benchmark_dir/benchmark_io.py" data-config "$tmp" "$model" "$precision" "$revision"

if [[ -f $out/environment.json ]]; then
  set -- --resume
else
  set --
fi
"$python" -u -m datajevbench run --engine piccolo_datajevbench:create_engine \
  --engine-options "$tmp/engine.json" --settings "$tmp/settings.json" \
  --model-id "${model##*/}" --model-revision "$(<"$tmp/checkpoint-revision")" \
  --backend piccolo-hf --backend-revision "$(<"$tmp/backend-revision")" --out "$out" "$@"
"$python" -m datajevbench score --run "$out"
"$python" "$benchmark_dir/benchmark_io.py" data-check "$out"
