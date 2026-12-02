# Shared environment setup for the local benchmark entry points.
run_local_benchmark() {
  local benchmark=$1 entrypoint=$2
  shift 2
  if [[ ${1:-} == --help || ${1:-} == -h || $# -lt 1 || $# -gt 2 ]]; then
    printf 'Usage: %s MODEL_DIR [OUTPUT_DIR]\n\n' "${0##*/}"
    printf '%s\n' 'Runs the full benchmark on the first visible CUDA GPU.' \
      'PRECISION=bf16|nvfp4|nvfp4-sim (default: bf16)' \
      'BENCHMARK_CACHE overrides the cache directory; BENCHMARK_CODE reuses a pinned checkout.'
    [[ ${1:-} == --help || ${1:-} == -h ]] && return 0
    return 2
  fi

  local project precision=${PRECISION:-bf16}
  project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
  local -a sync_options=(--project "$project" --inexact)
  case "$precision" in
    bf16|nvfp4-sim) ;;
    nvfp4) sync_options+=(--extra nvfp4) ;;
    *) printf 'Unsupported PRECISION: %s\n' "$precision" >&2; return 2 ;;
  esac
  if [[ ! -f "$1/config.json" ]]; then
    printf 'Checkpoint not found: %s\n' "$1" >&2
    return 1
  fi

  uv sync "${sync_options[@]}"
  export CUDA_DEVICE_ORDER=${CUDA_DEVICE_ORDER:-PCI_BUS_ID}
  export PYTHONDONTWRITEBYTECODE=1
  exec "$project/.venv/bin/python" -u "$project/$entrypoint" "$benchmark" "$precision" "$@"
}
