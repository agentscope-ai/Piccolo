# Evaluation

## Piccolo1.5 across 79 benchmarks

| Model | Text (43) | Multimodal (20) | Cybersecurity (16) | Overall | Δ vs. 1.0 | Group rank |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Piccolo1.5-4B | 73.03 | 64.54 | 48.96 | **62.18** | +6.10 | 1 / 15 |
| Piccolo1.5-9B | 74.43 | 63.52 | 46.49 | **61.48** | +3.29 | 1 / 12 |
| Piccolo1.5-27B | 79.69 | 72.79 | 67.28 | **73.25** | +4.57 | 1 / 14 |

The overall score gives equal weight to 18 capabilities, six per domain. The paper reports cybersecurity scores on the Public split of the [Agent Cyber Decision Index](https://github.com/agentscope-ai/AgentCyberDecisionIndex). Gains compare each model with Piccolo1.0 at the same size. The 4B group includes 12 checkpoints and three API models. The 9B and 27B groups include 12 and 14 checkpoints, respectively. [Report tables](https://decisionplayground.agentscope.io/piccolo-v1-5.html#general) · [Results JSON](piccolo1.5.json)

The 79 benchmarks comprise 34 text and 11 vision benchmarks from the public Decision Index, 18 standalone benchmarks and 16 security benchmarks. We average benchmark scores within each capability before computing the overall mean. Table 3 ranks all 41 models within their comparison groups using unrounded scores.

**Scope of the results.** The model cards document some overlap between training and evaluation examples. These results describe the reported suite. Performance on previously unseen tasks may differ.

### Rank coverage

Tables 3 and 7 count first-place and top-three finishes across the 79 benchmarks, including ties. AvgRank is the mean of the 18 capability ranks within each group. Lower values are better.

| Model | Comparison group | First | Top 3 | AvgRank |
| --- | --- | ---: | ---: | ---: |
| Piccolo1.5-4B | 4B + API | 6 | 25 | 3.94 |
| Piccolo1.5-9B | 9B | 15 | 43 | 3.33 |
| Piccolo1.5-27B | 27B | 19 | 40 | 4.00 |

### Piccolo1.5 inference settings

The reported evaluation used SGLang on one accelerator with BF16, bidirectional attention and a fixed Loop schedule for each size. The default revisions (`main` on Hugging Face and `master` on ModelScope) load `PiccoloLoopModel` and follow the schedule in `config.json`. The `no-loop` revision loads `PiccoloModel` with the same weights and runs each layer once. Its scores can differ from the results above.

To match the evaluation setup, check the repeated layers and residual coefficients in the model cards for [4B](https://huggingface.co/agentscope-ai/Piccolo1.5-4B#inference-settings), [9B](https://huggingface.co/agentscope-ai/Piccolo1.5-9B#inference-settings) and [27B](https://huggingface.co/agentscope-ai/Piccolo1.5-27B#inference-settings). The cards use zero-based layer indices. Figure 13 of the technical report numbers layers from one.

### Agent Cyber Decision Index (Public)

| Capability | 4B | 9B | 27B |
| --- | ---: | ---: | ---: |
| Authorization | 69.53 | 48.71 | 73.17 |
| Context and memory | 56.25 | 57.56 | 60.26 |
| Tool safety | 40.10 | 41.37 | 58.43 |
| Data and privacy | 26.57 | 18.16 | 71.07 |
| Execution and output | 45.19 | 49.37 | 63.76 |
| Agent collaboration | 56.12 | 63.77 | 77.00 |

The public split covers 8,676 scoring units. Across all three sizes, Piccolo1.5 ranks first in its group for authorization and agent collaboration.

### Standalone benchmarks

Scores are on a 0–100 scale. Counts refer to each benchmark’s own evaluation unit. For example, AndroidControl scores the action and its arguments at each step.

| Benchmark | Metric | Units | 4B | 9B | 27B |
| --- | --- | ---: | ---: | ---: | ---: |
| JevBench 231 | Accuracy | 231 | 87.45 | 90.91 | 95.24 |
| OpenDecisions | Capability score | 2,352 | 79.83 | 81.97 | 87.37 |
| MMDM | Single-answer accuracy | 4,112 | 68.90 | 70.55 | 81.15 |
| DecisionPivot Core | Accuracy | 7,800 | 69.41 | 73.76 | 87.58 |
| DecideBench v2 | Accuracy | 450 | 83.78 | 87.56 | 91.56 |
| JevAdvBench | Clean accuracy | 862 | 91.76 | 93.04 | 93.85 |
| HarnessJevBench Hard | Workflow accuracy | 295 | 63.56 | 70.00 | 85.93 |
| DataJevBench | Accuracy | 500 | 73.20 | 74.20 | 85.00 |
| AgentDecisionBench L2 Shift | Macro accuracy | 100 | 90.26 | 93.52 | 95.45 |
| VisualDecisionBench | Hard accuracy | 1,402 | 84.71 | 85.24 | 88.82 |
| JevOCRBench | AUROC | 2,267 | 81.66 | 85.30 | 95.88 |
| COCO-12 | Exact set match | 4,952 | 75.28 | 74.47 | 67.06 |
| RefCOCO+ | IoU ≥ 0.5 | 1,500 | 54.27 | 45.00 | 78.93 |
| ScreenSpot v2 | Point or status | 1,272 | 42.14 | 31.53 | 63.36 |
| OSWorld-G | Point or refusal | 564 | 19.50 | 13.48 | 33.33 |
| AndroidControl | Full action, IDD High | 3,853 | 55.15 | 57.49 | 71.53 |
| Mind2Web | Step success | 1,256 | 29.22 | 31.45 | 43.71 |
| WebLINX | Unconditional, test IID | 2,013 | 14.73 | 12.20 | 18.21 |

The technical report *Piccolo-1.5: Multimodal Decision Models through Data-Driven Recursive Self-Improvement* describes the evaluation in Section 4.1 and Appendix A. Tables 3 and 6–8 summarize the results. Appendix I lists all 79 benchmark scores.

## Decision Index and application benchmarks

Text Full and Text Public are scores on the full and public splits of the Decision Index text leaderboard. The last three columns show application accuracy. A dash means no score is reported here.

| Model | Text Full | Text Public | JevBench-231 | HarnessJevBench Hard | DataJevBench |
| --- | ---: | ---: | ---: | ---: | ---: |
| Piccolo1.5-27B | — | — | 95.24% | 85.93% | 85.00% |
| Piccolo1.5-9B | — | — | 90.91% | 70.00% | 74.20% |
| Piccolo1.5-4B | — | — | 87.45% | 63.56% | 73.20% |
| Piccolo-27B | 68.40 | 68.08 | 92.21% | 84.41% | 82.60% |
| Piccolo-9B | 57.34 | 60.30 | 89.61% | 70.68% | 69.20% |
| Piccolo-4B | 50.00 | 57.14 | 87.01% | 63.22% | 71.20% |

[Decision Index leaderboard](https://huggingface.co/spaces/multimodalart/jev-decision-index) · [Results JSON](results.json) · [Live leaderboard](https://decisionplayground.agentscope.io/)

## Reproduce five application benchmarks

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
