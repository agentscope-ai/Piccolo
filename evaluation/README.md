# Evaluation

Decision Index Vision scores belong to the VL checkpoints. Text scores and the three application benchmarks belong to the foundation releases. All Decision Index scores use the board’s 0–100 scale.

| Model | Vision Full | Vision Public | Vision Private | Text Full | Text Public | JevBench-231 | HarnessJevBench Hard | DataJevBench |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Piccolo-27B-VL** | **76.77** | **81.17** | **72.37** | — | — | — | — | — |
| Piccolo-9B-VL | 68.35 | 71.67 | 65.04 | — | — | — | — | — |
| Piccolo-4B-VL | 67.46 | 71.42 | 63.49 | — | — | — | — | — |
| Piccolo-27B | — | — | — | 68.40 | 68.08 | 92.21% | 84.41% | 82.60% |
| Piccolo-9B | — | — | — | 57.34 | 60.30 | 89.61% | 70.68% | 69.20% |
| Piccolo-4B | — | — | — | 50.00 | 57.14 | 87.01% | 63.22% | 71.20% |

[Decision Index leaderboard](https://huggingface.co/spaces/multimodalart/jev-decision-index) · [Results JSON](results.json) · [Live leaderboard](https://decisionplayground.agentscope.io/)

## Reproduce the evaluations

Run the 5 benchmarks from [the local HF evaluation guide](../inference/hf_advanced/README.md#application-benchmarks). Each script loads a local Piccolo checkpoint and runs the pinned upstream evaluator and scorer on CUDA GPUs.

| Benchmark | Source | Scope |
| --- | --- | --- |
| HarnessJevBench | [Official evaluator](https://github.com/agentscope-ai/HarnessJevBench) | Hard decisions and Soft probability distributions |
| DataJevBench | [Official evaluator](https://github.com/datajuicer/DataJevBench) | 500 data-workflow questions |
| JevBench | [Official evaluator](https://github.com/fstandhartinger/jevbench) | 231 public tasks across original, easy and hard |
| Decision Index Text | [Official evaluator](https://github.com/apolinario/decision-index) | |
| Decision Index Vision | [Official evaluator](https://github.com/apolinario/decision-index) | |

Follow this [doc](../inference/hf_advanced/README.md) to evaluate those suites.

## Run on GitHub Actions

Open **Actions → Benchmark Evaluation → Run workflow** and enter the runner
label and the absolute paths to the text and VL checkpoints. The workflow uses a
self-hosted Linux runner labeled `gpu` by default. Prepare the CUDA driver, Git,
`flock`, and checkpoints on the runner. The workflow installs Python 3.12 and
`uv`. If the public Decision Index suites need to be rebuilt, provide a repository
secret named `HF_TOKEN` with the required dataset access, or authenticate on the
runner. See the [Vision setup](../inference/hf_advanced/README.md#run-vision-evaluation-and-scoring-in-one-command)
for the font requirement.

Download `piccolo-evaluation-<run-id>-<attempt>` from the workflow run's
**Artifacts** section. It contains each benchmark's full run directory, including
nested and hidden files, plus the aligned `results.json` and `status.tsv` with run
and export statuses. A benchmark failure does not stop the remaining benchmarks.

## Export a local result

From the repository root, run the exporter once per benchmark run. It creates
an output file in the `results.json` format if needed and appends one entry per
invocation. Reuse the same output path to collect multiple runs.

```bash
python evaluation/align_results.py BENCHMARK /path/to/run local-results.json \
  --model Piccolo-4B --evaluated-at YYYY-MM-DD
```

Benchmark names are `harnessjevbench`, `datajevbench`, `jevbench`, `decisionindex`
(Text), and `decisionindex-vision`. Decision Index exports include the public score.

## Local inference measurements

BF16, Q8_0 and Q4_K_M conversion checks are documented in their model cards. Each size's Q4_K_M regression covers 265 requests and 556 decisions across tool review, context retention and scoring. See the [QwenPaw measurements](../docs/QWENPAW.md#macos-本地延迟) for local latency and context compaction.
