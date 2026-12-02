#!/usr/bin/env bash
set -euo pipefail

usage() {
  cat <<'EOF'
Usage: ./benchmarks/eval_decision_index_text.sh MODEL_DIR [OUTPUT_DIR]

Run and score the full Decision Index 0.3 text suite on a local Piccolo HF checkpoint.
CUDA_VISIBLE_DEVICES selects the GPU; only the first visible GPU is used.
PRECISION=bf16|nvfp4|nvfp4-sim (default: bf16)
DI_WORK sets the toolkit and dataset workspace; DI_CODE uses an existing checkout.
TEXT_SUITE uses a prepared suite; otherwise the script builds it under DI_WORK.
OUTPUT_DIR defaults to a new run directory. Pass an existing run directory to resume.
EOF
}

case "${1:-}" in
  --help|-h) usage; exit 0 ;;
esac
if [[ $# -lt 1 || $# -gt 2 ]]; then
  usage >&2
  exit 2
fi

project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
model=$1
out=${2:-}
precision=${PRECISION:-bf16}
python="$project/.venv/bin/python"
di_work=${DI_WORK:-"$project/.cache/decision-index-text"}
di_code=${DI_CODE:-"$di_work/decision-index"}
di_python="$di_work/.venv/bin/python"
suite=${TEXT_SUITE:-"$di_work/suite-0.3"}
revision=25c6ec7b6b5f44a216c63c3a700de3a9c6d6699d

sync_options=(--project "$project" --inexact)
case "$precision" in
  bf16|nvfp4-sim) ;;
  nvfp4) sync_options+=(--extra nvfp4) ;;
  *) printf 'Unsupported PRECISION: %s\n' "$precision" >&2; exit 2 ;;
esac
if [[ ! -f "$model/config.json" ]]; then
  printf 'Checkpoint not found: %s\n' "$model" >&2
  exit 1
fi

suite_ready() {
  local file
  for file in manifest.json excluded-questions.json selected-rows.jsonl.gz added-rows.jsonl.gz gsm8k-rows.jsonl.gz; do
    [[ -s "$suite/$file" ]] || return 1
  done
}

if [[ -n ${TEXT_SUITE:-} ]] && ! suite_ready; then
  printf 'TEXT_SUITE must point to a complete Decision Index 0.3 suite: %s\n' "$suite" >&2
  exit 1
fi

mkdir -p "$di_work"
if [[ -z ${DI_CODE:-} ]]; then
  if [[ ! -d "$di_code/.git" ]]; then
    git clone https://github.com/apolinario/decision-index.git "$di_code"
  fi
  if [[ $(git -C "$di_code" rev-parse HEAD) != "$revision" ]]; then
    git -C "$di_code" checkout --detach "$revision"
  fi
elif [[ $(git -C "$di_code" rev-parse HEAD) != "$revision" || ! -f "$di_code/pyproject.toml" ]]; then
  printf 'DI_CODE must point to a Decision Index checkout at %s: %s\n' "$revision" "$di_code" >&2
  exit 1
fi
di_code=$(cd -- "$di_code" && pwd)

uv sync "${sync_options[@]}"
export CUDA_DEVICE_ORDER=${CUDA_DEVICE_ORDER:-PCI_BUS_ID}
export HF_HUB_DISABLE_XET=${HF_HUB_DISABLE_XET:-1}
export PYTHONDONTWRITEBYTECODE=1

if ! suite_ready; then
  if [[ ! -x "$di_python" ]]; then
    uv venv --python 3.12 "$di_work/.venv"
  fi
  uv pip install --python "$di_python" -r "$di_code/pyproject.toml" --extra rebuild
  PYTHONPATH="$di_code" "$di_python" -u -m decision_index suite rebuild --edition 0.3 --work "$di_work/build"
  artifacts="$di_work/build/artifacts/benchmark-suite"
  PYTHONPATH="$di_code" "$di_python" -u -m decision_index suite import --edition 0.3 --dir "$suite" \
    --rows "$artifacts/release-v2-rebuilt/selected-rows.jsonl.gz" \
    --added-rows "$artifacts/release-v2-rebuilt/added-rows.jsonl.gz" \
    --gsm8k-rows "$artifacts/release-v3-rebuilt/gsm8k-rows.jsonl.gz"
fi

if [[ -z $out ]]; then
  mkdir -p "$project/runs"
  out=$(mktemp -d "$project/runs/piccolo-text-$precision.XXXXXXXX")
fi
printf 'Decision Index text results: %s\n' "$out"
export PYTHONPATH="$project/benchmarks:$project:$di_code"
exec "$python" -u -m decision_index pipeline --edition 0.3 --suite-dir "$suite" \
  --engine piccolo_text_engine:PiccoloText --model "$model" --option "precision=$precision" --out "$out"
