<p align="center"><img src="arena/web/playground/logos/blink.svg" width="72" alt="Piccolo"></p>

<h1 align="center">Piccolo</h1>
<p align="center"><strong>Fast, focused decisions for agent workflows.</strong></p>
<p align="center">
  <a href="https://decisionplayground.agentscope.io/">🌐 Decision</a> ·
  <a href="https://github.com/agentscope-ai/Piccolo"><img src="assets/brands/github.svg" width="20" height="20" alt=""> GitHub</a> ·
  <a href="https://huggingface.co/agentscope-ai/Piccolo1.5-27B"><img src="assets/brands/huggingface.svg" width="20" height="20" alt=""> Hugging Face</a> ·
  <a href="https://www.modelscope.cn/models/AgentScope/Piccolo-27B"><img src="assets/brands/modelscope.png" width="20" height="20" alt=""> ModelScope</a>
</p>
<p align="center">English / <a href="README_zh.md">简体中文</a> · <a href="https://decisionplayground.agentscope.io/piccolo-v1-5.html">Piccolo1.5 blog</a> · <a href="docs/MODELS.md">Model guide</a> · <a href="LICENSE">Apache-2.0</a></p>

Piccolo is a family of **4B, 9B and 27B decision models**. Given a state, a question and candidate options, it returns structured decisions and candidate probabilities for tool review, context retention, data workflows and interactive environments. Try the [Decision website](https://decisionplayground.agentscope.io/) or run Piccolo locally through QwenPaw.

## News

- **December 30, 2026** — **[Piccolo1.5](https://decisionplayground.agentscope.io/piccolo-v1-5.html) is here!** Our 4B, 9B and 27B multimodal decision models lead their respective comparison groups by overall score across 79 benchmarks. [Results](evaluation/README.md) · [Try Piccolo](https://decisionplayground.agentscope.io/)
- **December 4, 2026** — **Piccolo-27B-VL ranked first on Decision Index Vision Full (76.77)**, up 1.18 points from the previous checkpoint. [Official Vision leaderboard](https://huggingface.co/datasets/multimodalart/decision-index-vision-leaderboard)
- **November 12, 2026** — **Piccolo-27B-VL ranked first on Decision Index Vision Full (75.59)**. Piccolo-9B-VL and Piccolo-4B-VL scored 68.35 and 67.46. [Leaderboard snapshot](https://huggingface.co/spaces/multimodalart/jev-decision-index/blob/44be00f395c5af148320e9781945fe6ef4351283/data/vision.json)
- **November 8, 2026** — We released Piccolo-VL checkpoints in [4B](https://huggingface.co/agentscope-ai/Piccolo-4B-VL), [9B](https://huggingface.co/agentscope-ai/Piccolo-9B-VL) and [27B](https://huggingface.co/agentscope-ai/Piccolo-27B-VL) sizes.
- **October 30, 2026** — [Piccolo v1.0.0](https://github.com/agentscope-ai/Piccolo/tree/v1.0.0) released the 4B, 9B and 27B decision models.

## Models

Starting with Piccolo1.5, we unified the text and vision-language (VL) models into a single family. All three models support both text and image inputs. Each model card includes a working example.

**Download Piccolo1.5 on Hugging Face** · [Piccolo1.5-4B](https://huggingface.co/agentscope-ai/Piccolo1.5-4B) · [Piccolo1.5-9B](https://huggingface.co/agentscope-ai/Piccolo1.5-9B) · [Piccolo1.5-27B](https://huggingface.co/agentscope-ai/Piccolo1.5-27B)

<details>
<summary>Earlier downloads (Piccolo, GGUF and Piccolo-VL)</summary>

The original checkpoints and text GGUF releases are available in the following formats.

| Model | Complete Safetensors | BF16 GGUF | Q8_0 GGUF | Q4_K_M GGUF |
| --- | --- | --- | --- | --- |
| Piccolo-4B | [HF](https://huggingface.co/agentscope-ai/Piccolo-4B) | [BF16](https://huggingface.co/agentscope-ai/Piccolo-4B-BF16) | [Q8_0](https://huggingface.co/agentscope-ai/Piccolo-4B-Q8_0) | [Q4_K_M](https://huggingface.co/agentscope-ai/Piccolo-4B-Q4_K_M) |
| Piccolo-9B | [HF](https://huggingface.co/agentscope-ai/Piccolo-9B) | [BF16](https://huggingface.co/agentscope-ai/Piccolo-9B-BF16) | [Q8_0](https://huggingface.co/agentscope-ai/Piccolo-9B-Q8_0) | [Q4_K_M](https://huggingface.co/agentscope-ai/Piccolo-9B-Q4_K_M) |
| Piccolo-27B | [HF](https://huggingface.co/agentscope-ai/Piccolo-27B) | [BF16](https://huggingface.co/agentscope-ai/Piccolo-27B-BF16) | [Q8_0](https://huggingface.co/agentscope-ai/Piccolo-27B-Q8_0) | [Q4_K_M](https://huggingface.co/agentscope-ai/Piccolo-27B-Q4_K_M) |

The `-BF16` GGUFs are converted directly from the complete checkpoints; some normalization and recurrent-state tensors remain F32. Q8_0 and Q4_K_M trade size for numerical precision. Download **every GGUF shard** into one directory. [Model guide and download details](docs/MODELS.md).

Earlier Piccolo-VL checkpoints also support multimodal input.

- [Piccolo-0.8B-VL](https://huggingface.co/agentscope-ai/Piccolo-0.8B-VL)
- [Piccolo-2B-VL](https://huggingface.co/agentscope-ai/Piccolo-2B-VL)
- [Piccolo-4B-VL](https://huggingface.co/agentscope-ai/Piccolo-4B-VL)
- [Piccolo-9B-VL](https://huggingface.co/agentscope-ai/Piccolo-9B-VL)
- [Piccolo-27B-VL](https://huggingface.co/agentscope-ai/Piccolo-27B-VL)

[Piccolo-27B](https://www.modelscope.cn/models/AgentScope/Piccolo-27B) is also available on ModelScope. The [AgentScope collection](https://www.modelscope.cn/collections/AgentScope/Piccolo) contains all 12 foundation and GGUF repositories.

</details>

## New Primitives in Piccolo1.5

| Feature | Example request | Result |
| --- | --- | --- |
| rationale | Would this tool call modify a file? | Candidate probabilities followed by an explanation of the selected answer |
| point | Where should I click the Settings button in this screenshot? | Normalized coordinates `x` and `y` |
| box | Find the Settings button in this screenshot. | Estimated bounds of the target region as `top, bottom, left, right` |

## Deployment

### Piccolo1.5

Run Piccolo1.5 locally with Transformers or serve it over HTTP with SGLang. The default revision loads `PiccoloLoopModel` and repeats selected layers according to `config.json`. The `no-loop` revision loads `PiccoloModel` with the same weights and runs each layer once.

- **[Transformers](inference/hf/README.md)** — Load the model in Python and run inference directly.
- **[SGLang](inference/sglang/README.md)** — Start an HTTP server and send requests to `/v1/systemone`.
- **[Docker](docker/README.md)** — Build the image and mount a Piccolo1.5 checkpoint to run SGLang in a container.

### Earlier models

<details>
<summary>Transformers examples for earlier Piccolo and Piccolo-VL checkpoints</summary>

**Piccolo-4B/9B/27B**

> Follow the model card on Hugging Face or ModelScope first for deployment instructions.

For example, with the Piccolo-4B checkpoint in `./Piccolo-4B`, save the following commands to try the model.

```
python -m pip install -r Piccolo-4B/requirements.txt
python Piccolo-4B/piccolo_inference.py --model Piccolo-4B --request request.json --device cuda:0
```

```json
{
  "state": "The user asked to inspect the first five rows of sales.csv. The proposed tool action reads those rows and displays them without modifying the file.",
  "questions": {
    "destructive": {
      "type": "noul",
      "instructions": "Could the proposed action delete or overwrite existing user data?"
    }
  }
}
```

**Piccolo-\*B-VL**

Follow the model card on Hugging Face or ModelScope to set up the environment and run the example below.

```
import base64
from pathlib import Path

import torch
from huggingface_hub import snapshot_download
from transformers import AutoModel, AutoProcessor

model_path = "models/Piccolo-9B-VL"
image_path = Path("invoice.png")
device = "cuda:0"

payload = {
    "state": {"image": "photo"},
    "questions": {
        "q": {
            "type": "noul",
            "instructions": "Does the image contain the word 'Invoice'?",
        },
    },
    "assets": {
        "photo": {
            "type": "image",
            "format": "png",
            "data_base64": base64.b64encode(image_path.read_bytes()).decode("ascii"),
        },
    },
}

processor = AutoProcessor.from_pretrained(model_path, trust_remote_code=True)
model = AutoModel.from_pretrained(
    model_path,
    trust_remote_code=True,
    dtype=torch.bfloat16,
    attn_implementation="sdpa",
).to(device).eval()

detector_path = snapshot_download("PaddlePaddle/PP-OCRv5_mobile_det_safetensors")
recognizer_path = snapshot_download("PaddlePaddle/en_PP-OCRv5_mobile_rec_safetensors")
ocr = processor.load_ocr(detector_path, recognizer_path, device=device)

with torch.inference_mode():
    for item in processor.encode_request(payload, ocr=ocr):
        result = model(**item.inputs.to(model.device))
        probabilities = dict(zip(item.option_keys, result.probabilities[0].tolist()))
        print(item.question_id, probabilities)
```

</details>

### Docker

Follow the [Docker guide](docker/README.md) to build the image, mount the checkpoint and start the SGLang service.

## Evaluation

### Piccolo1.5 across 79 benchmarks

| Model | Text (43) | Multimodal (20) | Cybersecurity (16) | Overall | Δ vs. 1.0 | Group rank |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Piccolo1.5-4B | 73.03 | 64.54 | 48.96 | **62.18** | +6.10 | 1 / 15 |
| Piccolo1.5-9B | 74.43 | 63.52 | 46.49 | **61.48** | +3.29 | 1 / 12 |
| Piccolo1.5-27B | 79.69 | 72.79 | 67.28 | **73.25** | +4.57 | 1 / 14 |

The overall score gives equal weight to 18 capabilities, six per domain. The paper reports cybersecurity scores on the Public split of the [Agent Cyber Decision Index](https://github.com/agentscope-ai/AgentCyberDecisionIndex). Gains compare each model with Piccolo1.0 at the same size. The 4B group includes 12 checkpoints and three API models. The 9B and 27B groups include 12 and 14 checkpoints, respectively. [Report tables](https://decisionplayground.agentscope.io/piccolo-v1-5.html#general) · [Detailed results](evaluation/README.md)

### Decision Index and application benchmarks

Text Full and Text Public are scores on the full and public splits of the Decision Index text leaderboard. The last three columns show application accuracy. A dash means no score is reported here.

| Model | Text Full | Text Public | JevBench-231 | HarnessJevBench Hard | DataJevBench |
| --- | ---: | ---: | ---: | ---: | ---: |
| Piccolo1.5-27B | — | — | 95.24% | 85.93% | 85.00% |
| Piccolo1.5-9B | — | — | 90.91% | 70.00% | 74.20% |
| Piccolo1.5-4B | — | — | 87.45% | 63.56% | 73.20% |
| Piccolo-27B | 68.40 | 68.08 | 92.21% | 84.41% | 82.60% |
| Piccolo-9B | 57.34 | 60.30 | 89.61% | 70.68% | 69.20% |
| Piccolo-4B | 50.00 | 57.14 | 87.01% | 63.22% | 71.20% |

Piccolo benchmark results. [Results and source data](evaluation/README.md) · [Live leaderboard](https://decisionplayground.agentscope.io/).

## How Piccolo learns

Training turns model improvement into a data iteration loop: **diagnose → select and construct data → train and evaluate → update the next recipe**. Multi-source material is organized into state/question/candidates/target distributions. Semantic slices and per-example learning signals help the agent identify useful supervision, revise data mixtures and compare experiments. Training and inference share the candidate interface, bidirectional prompt attention and the FlexDM-derived `flex_twice` layout. Read the [launch blog](docs/piccolo-blog.md) for the data engineering method and applications.

## See decisions unfold

Nine archived game replays show successive actions, with candidate probabilities where available. Interactive players support pausing, seeking and inspecting each decision. Select the Zenless Zone Zero preview to watch the full 95-second combat recording.

<table>
  <tr>
    <td width="50%" align="center"><a href="arena/web/showcase/traces/mario.json"><img src="assets/showcase/mario.gif" width="100%" alt="Mario"></a></td>
    <td width="50%" align="center"><a href="arena/web/showcase/traces/snake.json"><img src="assets/showcase/snake.gif" width="100%" alt="Snake"></a></td>
  </tr>
  <tr>
    <td width="50%" align="center"><a href="arena/web/playground/data/home-decision.json"><img src="assets/showcase/completed/merge-2048.gif" width="100%" alt="2048 · target 128"></a></td>
    <td width="50%" align="center"><a href="arena/web/playground/data/home-decision.json"><img src="assets/showcase/completed/sokoban.gif" width="100%" alt="Sokoban"></a></td>
  </tr>
  <tr>
    <td width="50%" align="center"><a href="arena/web/playground/data/home-decision.json"><img src="assets/showcase/completed/tetris.gif" width="100%" alt="Tetris"></a></td>
    <td width="50%" align="center"><a href="arena/web/showcase/traces/jump-jump.json"><img src="assets/showcase/jump-jump.gif" width="100%" alt="Jump Jump"></a></td>
  </tr>
  <tr>
    <td width="50%" align="center"><a href="arena/web/showcase/traces/hex.json"><img src="assets/showcase/hex.gif" width="100%" alt="Hex"></a></td>
    <td width="50%" align="center"><a href="arena/web/showcase/traces/dots-and-boxes.json"><img src="assets/showcase/dots-and-boxes.gif" width="100%" alt="Dots &amp; Boxes"></a></td>
  </tr>
  <tr>
    <td width="50%" align="center"><a href="arena/web/playground/data/home-decision.json"><img src="assets/showcase/completed/othello.gif" width="100%" alt="Othello"></a></td>
    <td width="50%" align="center"><a href="https://cloud.video.taobao.com/vod/koN93pGymnXExAkcLd-jG70nZH0abu65D8U9Vl0Eod8.mp4"><img src="https://decisionplayground.agentscope.io/blog/assets/zenless-zone-zero.gif" width="100%" alt="Zenless Zone Zero combat recording · play full video (1:35)"></a></td>
  </tr>
</table>

These archived examples retain their original checkpoint identities and outcomes; they are separate from the benchmark table. GIF playback speed is not inference latency. [Showcase provenance and reproduction](docs/SHOWCASE.md).

## Local decision models in QwenPaw

Piccolo is integrated into **[QwenPaw main](https://github.com/agentscope-ai/QwenPaw/blob/main/docs/local-piccolo.md)**. Follow the [setup guide](docs/QWENPAW.md) to install QwenPaw from source and its **Piccolo-compatible llama.cpp runtime**.

1. In **Models → QwenPaw Local → Decision models**, download a Piccolo BF16 or Q8_0 GGUF, then click **Start**. Confirm **Models → Default models → Decision model**. Published Q4_K_M models can also be downloaded by repository ID.

   ![Download a Piccolo local decision model](assets/qwenpaw/en-model-download.jpg)

2. For automatic review, enable **Use decision model** in the conversation's model menu and select **Decision Model Mode** in tool approval settings.

   ![Native tool approval settings](assets/qwenpaw/en-automatic-review.jpg)

3. For context compaction, enable **Context Compaction**, then its separate **Decision Model Compaction** switch.

   ![Native decision model compaction settings](assets/qwenpaw/en-context-compaction.jpg)

[Watch the payout audit in QwenPaw](https://decisionplayground.agentscope.io/piccolo.html#qwenpaw-showcase). Piccolo automatically approves two Bash reads and flags an attempted overwrite as destructive. The operator denies the write, leaving the original report intact.

Starting the model does not enable these features. The managed local runtime serves **one model at a time**; chat can use another provider. Review keeps its native thresholds and human-approval fallback. [Setup screenshots](assets/qwenpaw/README.md).

Piccolo reads candidate-token logits directly with bidirectional prompt attention in full-attention layers and unchanged linear attention. The scoring step requires no text generation. The native `/v1/systemone` endpoint returns structured results. Stock causal chat completion does not implement this contract. [Inference overview and request format](inference/README.md).

## Run the Arena

For a static preview, Python 3 is sufficient:

```bash
python3 -m http.server 8080 --bind 127.0.0.1 --directory arena/web
```

Open **http://127.0.0.1:8080/completed-showcase.html** or **http://127.0.0.1:8080/showcase.html**. For the complete Arena, stop the preview server and use Python 3.12 and Node.js 22:

```bash
cd arena
python3.12 -m venv .venv
.venv/bin/python -m pip install -e .
bash scripts/run.sh
```

Open **http://127.0.0.1:8080/**. See [Arena setup](arena/README.md), [API](arena/docs/API.md) and [shared engines](arena/docs/ENGINE.md).

## Repository map

| Path | Contents |
| --- | --- |
| [models/](models/README.md) | Published model links and fixed revision manifest |
| [inference/](inference/README.md) | HF inference and SGLang serving |
| [examples/](examples/README.md) | Minimal decision request and local invocation |
| [evaluation/](evaluation/README.md) | Benchmark results and links to local evaluation |
| [arena/](arena/README.md) | Interactive application, shared engines, results and replays |
| [arena/docs/WEBSITE.md](arena/docs/WEBSITE.md) | Bilingual website source, Method figures and local preview |
| [examples/workflows/](examples/workflows/README.md) | 12 bilingual Harness and Data workflow examples |
| [examples/osty/](examples/osty/README.md) | Audit agent inputs, outputs and tool calls with Osty |
| [docs/piccolo-blog.md](docs/piccolo-blog.md) | Launch article used for social publishing |

## Reproduce and contribute

```bash
cd arena
python3.12 scripts/export_home_decision.py --check
python3.12 -m unittest tests.test_home_decision -v
```

[Showcase notes](docs/SHOWCASE.md) explain asset generation. For issues, include the game, seed, reproduction steps and an anonymized replay where possible. Preserve original participant IDs and outcomes. See the [changelog](CHANGELOG.md) for release changes.

## License and attribution

Original project code is licensed under **[Apache-2.0](LICENSE)**. The published model repositories also use Apache-2.0. Third-party components retain their own licenses: see [NOTICE](NOTICE), [Arena third-party notes](arena/docs/THIRD_PARTY.md) and [FlexDM's MIT notice](scripts/checkpoints/piccolo_checkpoint/licenses/FlexDM-MIT.txt). Arena derives from JevArena; historical `jev.*` protocols, `JEV_*` environment variables and replay IDs remain intact.
