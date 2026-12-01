#!/usr/bin/env bash
set -euo pipefail

project_dir="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
models_dir="$project_dir/models"
hf="$project_dir/.venv/bin/hf"
export HF_ENDPOINT="${HF_ENDPOINT:-https://hf-mirror.com}"

"$hf" download PaddlePaddle/PP-OCRv5_mobile_det_safetensors \
    --local-dir "$models_dir/PP-OCRv5_mobile_det_safetensors"
"$hf" download PaddlePaddle/en_PP-OCRv5_mobile_rec_safetensors \
    --local-dir "$models_dir/en_PP-OCRv5_mobile_rec_safetensors"
