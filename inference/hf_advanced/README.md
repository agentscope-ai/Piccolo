# Piccolo Hugging Face Inference and Evaluation

## Installation

From the Piccolo repository root, enter `inference/hf_advanced` and use that
working directory for the commands below. The CUDA workflows require an NVIDIA
GPU with a compatible driver, Bash, `uv`, and Python 3.12 or later. Evaluation
also requires Git. If `causal-conv1d` builds from source, install the CUDA toolkit
and a C++ compiler, then set `CUDA_HOME` to the toolkit directory containing
`bin/nvcc`.

```bash
cd inference/hf_advanced
export UV_INDEX_URL="https://mirrors.aliyun.com/pypi/simple/"
uv sync
./download_ocr_models.sh
```

For native NVFP4 on Blackwell (SM100+), run `uv sync --extra nvfp4`.
## Download the Model

```bash
.venv/bin/hf download agentscope-ai/Piccolo-9B-VL --local-dir models/Piccolo-9B-VL
```

## Test Inference

```bash
MODEL="$PWD/models/Piccolo-9B-VL"
IMAGE=/path/to/invoice.png

# BF16
.venv/bin/piccolo-infer "$MODEL" "$IMAGE" --precision bf16 --ocr-device cuda:0

# NVFP4
.venv/bin/piccolo-infer "$MODEL" "$IMAGE" --precision nvfp4 --ocr-device cuda:0
```

## Evaluation

### Application Benchmarks

From `inference/hf_advanced`, pass a local Piccolo HF checkpoint. Each script loads
it on the first visible CUDA GPU and runs the full benchmark with its official scorer.

```bash
CUDA_VISIBLE_DEVICES=0 ./benchmarks/eval_harnessjevbench.sh /path/to/checkpoint
CUDA_VISIBLE_DEVICES=0 ./benchmarks/eval_datajevbench.sh /path/to/checkpoint
CUDA_VISIBLE_DEVICES=0 ./benchmarks/eval_jevbench.sh /path/to/checkpoint
```

Each script uses `uv` to install dependencies from `pyproject.toml`. The default
precision is BF16. Set `PRECISION=nvfp4` to install the `nvfp4` extra, or set
`PRECISION=nvfp4-sim` for simulated NVFP4 on supported GPUs.

Application benchmark scripts require Git and `flock`. Each script fetches its
benchmark repository on first use, checks out the pinned revision, and reuses
it under `.cache/`. Set `BENCHMARK_CACHE` to change the cache location or
`BENCHMARK_CODE` to use an existing checkout at the pinned revision.

By default, each script creates a directory under `runs/`. Pass `OUTPUT_DIR` as
the second argument to select your own run directory:

| Benchmark | Score files | Resume with the same `OUTPUT_DIR` |
| --- | --- | --- |
| HarnessJevBench | `harness/scores-hard.json`, `harness/scores-soft.json` | Yes, continues from saved predictions and retains recorded failures |
| DataJevBench | `scores.json` | Yes, retries failed tasks |
| JevBench | `summary.json` | No, use a fresh directory |

Resume with the same checkpoint and precision. Per-task predictions and other
native artifacts stay in the run directory. Incomplete runs or invalid answers
produce a nonzero exit status and leave the available results in place.

### EvalSafe O*NET

From `inference/hf_advanced`, pass a local Piccolo HF checkpoint to run all 7,500
[EvalSafe O*NET](https://huggingface.co/datasets/typesafeAI/evalsafe-onet) questions
on the first visible CUDA GPU.

```bash
CUDA_VISIBLE_DEVICES=0 ./benchmarks/eval_evalsafe_onet.sh /path/to/checkpoint
```

The script installs the `evalsafe` extra and downloads the pinned dataset revision
to `.cache/evalsafe-onet/` on first use. Set `EVALSAFE_DATA` to an existing download
of that revision, or `PRECISION=nvfp4` or `PRECISION=nvfp4-sim` as above.

Predictions are compared with the dataset's consensus targets using the dataset's
metrics. The run directory contains `predictions.jsonl` and `scores.json`. To
resume, pass the previous run directory as the second argument with the same
checkpoint and precision; failed questions are retried. To rescore an existing
run, use:

```bash
.venv/bin/python benchmarks/piccolo_evalsafe_onet.py score /path/to/evalsafe-onet /path/to/run
```

### Decision Index Text

From `inference/hf_advanced`, pass a local Piccolo HF checkpoint using the
[current checkpoint format](../README.md#checkpoint-requirements). Both text and
VL checkpoints can run the full Decision Index 0.3 text suite on one CUDA GPU.

```bash
CUDA_VISIBLE_DEVICES=0 ./benchmarks/eval_decision_index_text.sh /path/to/checkpoint
```

The default precision is BF16. Set `PRECISION=nvfp4` or `PRECISION=nvfp4-sim` on
supported GPUs. Set `TEXT_SUITE` to reuse a prepared 0.3 suite, `DI_WORK` to change
the cache directory, or `DI_CODE` to reuse a Decision Index checkout at
`25c6ec7b6b5f44a216c63c3a700de3a9c6d6699d`. If the suite needs to be rebuilt,
accept the [HLE dataset terms](https://huggingface.co/datasets/cais/hle) and log
in to Hugging Face beforehand. The rebuild needs about 7 GB of downloads and
17 GB of working space.

The script writes `results.jsonl` and `scores.json` to a new directory under
`runs/`. To resume, pass the previous run directory as the second argument and
use the same checkpoint, precision, and suite.

### Decision Index Vision

From `inference/hf_advanced`, download the VL checkpoint as shown above, then run:

```bash
CUDA_VISIBLE_DEVICES=0 ./benchmarks/eval_decision_index_vision.sh
```

The script defaults to `models/Piccolo-9B-VL` and BF16. It prepares the OCR
models and public Vision dataset as needed, then writes `results.jsonl` and
`vision-scores.json` under `runs/piccolo-vision-$PRECISION`. Pass a checkpoint and
an output directory as positional arguments to override the defaults. To use
multiple GPUs, list them in `CUDA_VISIBLE_DEVICES`. The worker count defaults to
the number of visible GPUs, each of which must fit a full checkpoint and OCR models.

Set `VISION_SUITE` to a directory containing `vision-rows.jsonl` to reuse an
existing dataset. To build the suite, log in to Hugging Face and obtain access
to Winoground. On Linux, set `DECISION_INDEX_FONT` to the path of the Arial Bold
font file for Mind2Web image validation.

### Advanced Vision Workflow

Build the dataset separately or score existing predictions with the commands below.
Run them from `inference/hf_advanced`. Use the project environment, local VL
checkpoint, and OCR models prepared in the installation and download steps above.

#### Build the Vision Dataset

```bash
DI_WORK="$PWD/.cache/decision-index-vision"
SUITE="$DI_WORK/vision"

mkdir -p "$DI_WORK"
git clone https://github.com/apolinario/decision-index.git "$DI_WORK/decision-index"
git -C "$DI_WORK/decision-index" checkout --detach 25c6ec7b6b5f44a216c63c3a700de3a9c6d6699d
uv venv --python 3.12 "$DI_WORK/.venv"
uv pip install --python "$DI_WORK/.venv/bin/python" -e "$DI_WORK/decision-index[vision]" 'Pillow==12.3.0'

if [ ! -f "$SUITE/vision-rows.jsonl" ]; then
  HF_HUB_DISABLE_XET=1 "$DI_WORK/.venv/bin/python" -m decision_index suite rebuild --vision --work "$DI_WORK"
fi
```

#### Run Inference and Score Predictions

The commands use `DI_WORK` and `SUITE` from the previous step. To score an
existing run, set `RUN` to its directory and run the final command.

```bash
MODEL="$PWD/models/Piccolo-9B-VL"
PRECISION=bf16
RUN="runs/piccolo-vision-$PRECISION"

PYTHONPATH="$PWD/benchmarks:$PWD:$DI_WORK/decision-index" CUDA_DEVICE_ORDER=PCI_BUS_ID CUDA_VISIBLE_DEVICES=0 \
.venv/bin/python -u -m decision_index vision run \
  --engine piccolo_vision_engine:PiccoloVision \
  --dir "$SUITE" --model "$MODEL" \
  --option "ocr_models=$PWD/models" --option "precision=$PRECISION" \
  --workers 1 --out "$RUN"

"$DI_WORK/.venv/bin/python" -m decision_index vision score \
  --dir "$SUITE" --results "$RUN/results.jsonl" --out "$RUN"
```
