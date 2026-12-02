# Evaluation

Decision Index Vision scores belong to the VL checkpoints. Text scores and the three application benchmarks belong to the foundation releases. All Decision Index scores use the board’s 0–100 scale.

| Model | Vision Full | Vision Public | Vision Private | Text Full | Text Public | JevBench-231 | HarnessJevBench Hard | DataJevBench |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Piccolo-27B-VL** | **75.59** | **80.22** | **70.97** | — | — | — | — | — |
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

## Export a local result

Convert one completed run to a separate file with the same structure as `results.json`.
Replace `BENCHMARK` with `harnessjevbench`, `datajevbench`, `jevbench`, `decisionindex`
(Text), or `decisionindex-vision`. Pass that benchmark's run directory and the actual
evaluation date.

```bash
python evaluation/align_results.py BENCHMARK /path/to/run /path/to/local-results.json \
  --model Piccolo-4B --evaluated-at YYYY-MM-DD
```

Decision Index exports include the public score. Use a distinct output file for each run.

## Local inference measurements

BF16, Q8_0 and Q4_K_M conversion checks are documented in their model cards. Each size's Q4_K_M regression covers 265 requests and 556 decisions across tool review, context retention and scoring. See the [QwenPaw measurements](../docs/QWENPAW.md#macos-本地延迟) for local latency and context compaction.
