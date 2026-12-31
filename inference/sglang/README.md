# Piccolo SGLang guide

[Back to the inference overview](../README.md)

This guide covers plugin installation, server startup and `/v1/systemone` calls.
Piccolo and PiccoloLoop share the same interface. See the overview for common
[inputs and outputs](../README.md#inputs-and-outputs).

## Installation and startup

Install the plugin in a Python 3.12 environment on a CUDA host. The package
pins SGLang 1.0.1 and Transformers 5.19.0.
For both Piccolo and PiccoloLoop, the plugin reads `text_config.is_causal`
from the checkpoint. Set it to `true` for causal full attention. If it is
`false` or absent, full attention is bidirectional. GDN remains causal.
The plugin requires no runtime source patch.

```bash
python -m pip install ./inference/sglang
bash inference/sglang/scripts/launch_sglang.sh /models/Piccolo 0 18604
```

The three positional arguments are checkpoint path, GPU and port. The launcher
uses BF16, TP1 and a 32K context, binds to `127.0.0.1`, and derives the served
model name from the checkpoint directory name. Append native SGLang arguments
after the positional arguments. `HOST` controls the bind address;
`CONTEXT_LENGTH` and `MEM_FRACTION_STATIC` control context and memory budgets.
Use the native `--api-key` argument for authentication.

The plugin name is `piccolo`. Include it in `SGLANG_PLUGINS` for manual launches.
For Python API use, call `sglang.srt.plugins.load_plugins()` before constructing
ModelConfig or ServerArgs.

The distribution is `piccolo-serving`; the Python package is `piccolo_serving`.

### Optional OCR

With a checkpoint exported using the current tools, install the OCR extra and
enable OCR at server startup:

```bash
python -m pip install './inference/sglang[ocr]'
PICCOLO_OCR_ENABLED=1 \
PICCOLO_OCR_DET_MODEL=/models/PP-OCRv5_mobile_det_safetensors \
PICCOLO_OCR_REC_MODEL=/models/en_PP-OCRv5_mobile_rec_safetensors \
bash inference/sglang/scripts/launch_sglang.sh /models/Piccolo 0 18604
```

Set `PICCOLO_OCR_DEVICE=cuda:0` to use CUDA. OCR uses CPU by default.
The model path variables can be omitted if both weights are in the local
Hugging Face cache. Only image requests are augmented and the HTTP schema
stays the same.

## HTTP requests

The request model name must match the server. This example uses `/models/Piccolo`:

```bash
curl --fail-with-body http://127.0.0.1:18604/v1/systemone \
  -H 'Content-Type: application/json' \
  -d '{"model":"Piccolo","state":"The sky is blue.","questions":{"q":{"type":"noul","instructions":"Is the sky blue?"}}}'
```

For image requests, use the overview's assets format and add the same `model`
field. HTTP image sources support HTTP/HTTPS URLs and `data_base64`;
client-supplied local paths are rejected.

Responses contain `model`, `answers` and `usage`. Answers are keyed by question ID:

| Type | Main fields |
| --- | --- |
| `choice` | `choice`, candidate `probabilities`, `confidence` |
| `multi-choice` | `choices` (list of selected keys), per-option `probabilities` |
| `noul` | `noul`, the probability that the proposition is true |
| `score` | `score`, level `probabilities`, `confidence`, `legend` |
| `point` | `point` (`{x, y}` normalized to `[0, 1]`), or `point: null` with `status` (`not_found` / `ambiguous`) |
| `box` | `box` (`{top, bottom, left, right}` normalized to `[0, 1]`), or `box: null` with `status` (`not_found` / `ambiguous`) |

## choice, noul, and score

For `choice`, `noul`, and `score`, use the question formats and examples following Jev API schema. Send the request to `/v1/systemone` with `model` set to your served model name.

## multi-choice

The server returns keys with P(true) ≥ 0.5 in input order. The list may be empty.

```json
{
  "model": "Piccolo",
  "state": "The bag contains a pen and a book.",
  "questions": {
    "items": {
      "type": "multi-choice",
      "instructions": "Which items are in the bag?",
      "criteria": {"A": "pen", "B": "key", "C": "book"}
    }
  }
}
```

Example `answers.items` response

```json
{"type": "multi-choice", "choices": ["A", "C"], "probabilities": {"A": 0.95, "B": 0.08, "C": 0.91}}
```

## point and box

Describe what you want to find in an image. Piccolo locates the target and
returns its position as a **Point** or its estimated bounds as a **BBox**.

For example, given [this screenshot](../../assets/showcase/snake.png) and
the instruction “Locate the snake's head”:

- **Point** gives the `(x, y)` coordinates of the snake's head.
- **BBox** gives the top, bottom, left and right edges of a rectangle around the predicted location.

Use a vision checkpoint with AdaptiveGrid support. Set `"type": "point"` for
a Point or `"type": "box"` for a BBox. Describe the target in `instructions`
and omit `criteria`. To get both, send two questions in the same request.

### Point

```bash
curl --fail-with-body http://127.0.0.1:18604/v1/systemone \
  -H 'Content-Type: application/json' --data-binary @- <<JSON
{
  "model": "Piccolo",
  "state": {"image": "screen_1"},
  "assets": {
    "screen_1": {"type": "image", "format": "png", "data_base64": "$(base64 < assets/showcase/snake.png | tr -d '\r\n')"}
  },
  "questions": {
    "head_point": {"type": "point", "asset": "screen_1", "instructions": "Locate the snake's head."}
  }
}
JSON
```

```json
{
  "model": "Piccolo",
  "answers": {
    "head_point": {"type": "point", "point": {"x": 0.351852, "y": 0.388889}, "confidence": null}
  },
  "usage": {"input_tokens": 4100, "output_tokens": 0}
}
```

> point and box answers always include `"confidence": null`.

### Box

```bash
curl --fail-with-body http://127.0.0.1:18604/v1/systemone \
  -H 'Content-Type: application/json' --data-binary @- <<JSON
{
  "model": "Piccolo",
  "state": {"image": "screen_1"},
  "assets": {
    "screen_1": {"type": "image", "format": "png", "data_base64": "$(base64 < assets/showcase/snake.png | tr -d '\r\n')"}
  },
  "questions": {
    "head_bbox": {"type": "box", "asset": "screen_1", "instructions": "Locate the snake's head."}
  }
}
JSON
```

```json
{
  "model": "Piccolo",
  "answers": {
    "head_bbox": {"type": "box", "box": {"top": 0.370370, "bottom": 0.407407, "left": 0.333333, "right": 0.370370}, "confidence": null}
  },
  "usage": {"input_tokens": 4100, "output_tokens": 0}
}
```

> point and box answers always include `"confidence": null`.

### Python client

[example_point_bbox.py](example_point_bbox.py) sends the mixed request, prints
the response and saves `sglang_point_bbox.png` if either search succeeds.
A red ring marks the Point and a blue rectangle shows the BBox.

```bash
python -m pip install httpx Pillow
python inference/sglang/example_point_bbox.py
```

### Interpret the response

The Point is the center of the final search region. The BBox follows the
edges of that region, so it may include nearby squares or only part of the head.

Coordinates start at the top left of the original image. Multiply `x`, `left`
and `right` by its width, and `y`, `top` and `bottom` by its height to get pixels.

Check each answer independently. A successful answer contains coordinates.
Otherwise the requested field is `null` and `status` explains why. For example,
the following entries can appear under `answers`:

```json
{
  "head_point": {"type": "point", "point": null, "status": "not_found", "confidence": null},
  "head_bbox": {"type": "box", "box": null, "status": "ambiguous", "confidence": null}
}
```

### Rationale

Set `"rationale": true` on a `choice`, `noul`, or `score` question to generate
a rationale for the selected answer. Omit the field or set `"rationale": false`
for scoring only. The `point` and `box` question types do not accept this field.

```bash
curl --fail-with-body http://127.0.0.1:18604/v1/systemone \
  -H 'Content-Type: application/json' \
  -d '{"model":"Piccolo","state":"The sky is blue.","questions":{"q":{"type":"noul","instructions":"Is the sky blue?","rationale":true}}}'
```

When enabled on a question, `answers[qid]` keeps its original scoring fields
unchanged and adds:

- `rationale`: decoded explanation text conditioned on the winning
  candidate token and the fixed guide prefix `"\n\n接下来分析原因："`.
- `rationale_finish_reason`: `"stop"` or `"length"`.

By default, the server waits for all rationales and returns one JSON response.
Set `"stream": true` at the request root to receive Server-Sent Events (SSE):

```bash
curl -N --fail-with-body http://127.0.0.1:18604/v1/systemone \
  -H 'Content-Type: application/json' \
  -d '{"model":"Piccolo","stream":true,"state":"The sky is blue.","questions":{"q":{"type":"noul","instructions":"Is the sky blue?","rationale":true}}}'
```

- `answers` contains `model` and the scored `answers` for choice, multi-choice, noul and score
  questions. It is sent before rationale generation or further grounding
  rounds. Grounding-only requests skip this event.
- `result` contains the full JSON response, including rationales, grounding
  results and final `usage`. The stream then closes.
- If processing fails after streaming starts, `error` replaces `result`.

Decoding uses greedy generation (`temperature=0`) up to `2048` new tokens
(clipped to the remaining context length; an error is raised if no budget
remains), stops at `<|im_end|>` or tokenizer EOS, and adds generated tokens to
`usage.output_tokens`.

In SGLang, `rationale` requires a **causal non-loop Piccolo checkpoint**
(`model_type="piccolo_qwen3_5"` with `text_config.is_causal=true`) exported with
the current checkpoint tools. To generate rationales with bidirectional
(`is_causal=false`) or `PiccoloLoop` checkpoints, use HF inference.

## Runtime constraints

The plugin adapts only explicitly tagged Piccolo and PiccoloLoop checkpoints;
other models retain native settings. Both architectures disable prefix reuse and
chunked prefill. Complete prompts must fit in one prefill; overlong inputs fail.
Both adapters explicitly enable FP32 LM-head output for candidate scoring,
including when the backbone uses BF16. This controls readout precision; it does
not guarantee identical probabilities across HF and SGLang kernels.
Configuration, request schemas and input processing come from the checkpoint.
The serving package does not depend on checkpoint preparation tools.

Piccolo uses the native Qwen3.5 execution class. PiccoloLoop selects a dedicated
class from `loop_config` and requires:

- Unquantized inference, TP=PP=1 and `kv_cache_dtype=auto`.
- Physical `layer_types` matching the runtime's `full_attention_interval`.
- No MTP, deepstack or incremental generation.
- Disabled language CUDA graphs, empty GDN scan states per pass, and materialized residuals between physical layers.

When vision loop blocks are nonempty, the execution class disables vision CUDA
graphs before constructing the vision model. Piccolo and language-only PiccoloLoop
do not change `SGLANG_VIT_ENABLE_CUDA_GRAPH`; no manual setting is needed.

The plugin uses runtime lifecycle interfaces. After changing runtimes, verify
server initialization and representative text/image requests on the deployment GPU.

## Source layout

Paths below are relative to `inference/sglang/piccolo_serving/`:

| Path | Responsibility |
| --- | --- |
| `plugin.py` | Register initialization, request validation, server configuration and warmup hooks |
| `models/__init__.py` | Select the adapter by checkpoint type |
| `models/piccolo/adapter.py` | Adapt native Qwen3.5 configuration and enforce complete-prompt constraints |
| `models/piccolo_loop/adapter.py` | Configure loop execution and its additional constraints |
| `models/piccolo_loop/modeling.py`, `execution.py` | Execute native recurrence, schedule layers and mix hidden states in FP32 |
| `encoding.py` | Use checkpoint schemas and processors to prepare native scoring inputs |
| `serving.py` | Bind HTTP routes and convert structured responses |

Each architecture has its own package. Piccolo reuses the native model and needs
no separate `modeling.py`.
