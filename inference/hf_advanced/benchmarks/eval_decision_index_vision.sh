#!/usr/bin/env bash
set -euo pipefail

if [[ ${1:-} == --help || ${1:-} == -h ]]; then
  cat <<'EOF'
Usage: ./benchmarks/eval_decision_index_vision.sh [MODEL_DIR] [OUTPUT_DIR]

PRECISION=bf16|nvfp4|nvfp4-sim (default: bf16)
CUDA_VISIBLE_DEVICES selects the GPUs; WORKERS defaults to the visible GPU count.
DI_WORK sets the toolkit and dataset workspace; DI_CODE uses an existing checkout.
VISION_SUITE uses an existing dataset; otherwise the script builds it under DI_WORK.
EOF
  exit 0
fi

project=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
model=${1:-"$project/models/Piccolo-9B-VL"}
precision=${PRECISION:-bf16}
out=${2:-"$project/runs/piccolo-vision-$precision"}
python="$project/.venv/bin/python"
ocr_models="$project/models"
di_work=${DI_WORK:-"$project/.cache/decision-index-vision"}
di_code=${DI_CODE:-"$di_work/decision-index"}
di_python="$di_work/.venv/bin/python"
suite=${VISION_SUITE:-"$di_work/vision"}
revision=25c6ec7b6b5f44a216c63c3a700de3a9c6d6699d

sync_options=(--project "$project" --inexact)
case "$precision" in
  bf16|nvfp4-sim) ;;
  nvfp4) sync_options+=(--extra nvfp4) ;;
  *) printf 'Unsupported PRECISION: %s\n' "$precision" >&2; exit 2 ;;
esac
if [[ ! -f "$model/config.json" ]]; then
  printf 'Checkpoint not found: %s. See the model download command in README.md.\n' "$model" >&2
  exit 1
fi
if [[ -n ${VISION_SUITE:-} && ! -f "$suite/vision-rows.jsonl" ]]; then
  printf 'Missing vision-rows.jsonl in VISION_SUITE: %s\n' "$suite" >&2
  exit 1
fi

export UV_INDEX_URL="${UV_INDEX_URL:-https://mirrors.aliyun.com/pypi/simple/}"
export CUDA_DEVICE_ORDER="${CUDA_DEVICE_ORDER:-PCI_BUS_ID}"
project_environment_ready() {
  [[ -x "$python" && -x "$project/.venv/bin/hf" ]] || return 1
  "$python" - "$project/pyproject.toml" "$precision" <<'PYTHON'
import sys
import tomllib
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from packaging.requirements import Requirement
from packaging.specifiers import SpecifierSet

project = tomllib.loads(Path(sys.argv[1]).read_text())["project"]
python_version = ".".join(map(str, sys.version_info[:3]))
if python_version not in SpecifierSet(project["requires-python"]):
    sys.exit(1)
requirements = list(project["dependencies"])
if sys.argv[2] == "nvfp4":
    requirements.extend(project["optional-dependencies"]["nvfp4"])
for entry in requirements:
    requirement = Requirement(entry)
    if requirement.marker is not None and not requirement.marker.evaluate():
        continue
    try:
        installed = version(requirement.name)
    except PackageNotFoundError:
        sys.exit(f"Missing dependency: {requirement}")
    if installed not in requirement.specifier:
        sys.exit(f"Installed {requirement.name} {installed} does not satisfy {requirement}")
PYTHON
}

if ! project_environment_ready; then
  uv sync "${sync_options[@]}"
fi
workers=${WORKERS:-$("$python" -c 'import torch; print(torch.cuda.device_count())')}
if [[ ! $workers =~ ^[1-9][0-9]*$ ]]; then
  printf 'Select at least one CUDA GPU and set WORKERS to a positive integer.\n' >&2
  exit 1
fi

for ocr_dir in PP-OCRv5_mobile_det_safetensors en_PP-OCRv5_mobile_rec_safetensors; do
  if [[ ! -s "$ocr_models/$ocr_dir/config.json" || ! -s "$ocr_models/$ocr_dir/model.safetensors" ]]; then
    "$project/download_ocr_models.sh"
    break
  fi
done

mkdir -p "$di_work"
if [[ -z ${DI_CODE:-} ]]; then
  if [[ ! -d "$di_code/.git" ]]; then
    git clone https://github.com/apolinario/decision-index.git "$di_code"
  fi
  if [[ $(git -C "$di_code" rev-parse HEAD) != "$revision" ]]; then
    git -C "$di_code" checkout --detach "$revision"
  fi
fi
if [[ ! -x "$di_python" ]]; then
  uv venv --python 3.12 "$di_work/.venv"
fi
if ! "$di_python" -c 'import decision_index, pyarrow, numpy, PIL; assert PIL.__version__ == "12.3.0"' 2>/dev/null; then
  uv pip install --python "$di_python" -e "${di_code}[vision]" 'Pillow==12.3.0'
fi

if [[ ! -f "$suite/vision-rows.jsonl" ]]; then
  HF_HUB_DISABLE_XET="${HF_HUB_DISABLE_XET:-1}" PYTHONPATH="$di_code" \
    "$di_python" -u -m decision_index suite rebuild --vision --work "$di_work"
fi

PYTHONPATH="$project/benchmarks:$project:$di_code" "$python" -u -m decision_index vision run \
  --engine piccolo_vision_engine:PiccoloVision \
  --dir "$suite" --model "$model" \
  --option "ocr_models=$ocr_models" --option "precision=$precision" \
  --workers "$workers" --out "$out"

PYTHONPATH="$di_code" "$di_python" -m decision_index vision score \
  --dir "$suite" --results "$out/results.jsonl" --out "$out"
