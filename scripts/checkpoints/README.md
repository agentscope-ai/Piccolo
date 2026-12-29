# Piccolo checkpoint tools

These tools convert complete Qwen3.5 VL Safetensors checkpoints into Piccolo or
PiccoloLoop HF format. This directory also contains export sources, input
templates and structural validation tools. HF and SGLang inference in
`inference/` do not depend on this directory.

## Directory responsibilities

| Path | Contents |
| --- | --- |
| `checkpoint.py` | Script entry point for conversion and validation |
| `piccolo_checkpoint/checkpoint.py` | Conversion, asset export and weight structure validation |
| `piccolo_checkpoint/gguf_export.py` | Text-only BF16, Q8_0 and Q4_K_M GGUF export |
| `piccolo_checkpoint/*_configuration.py`, `*_modeling.py` | Model sources bundled with checkpoints |
| `piccolo_checkpoint/piccolo_processing.py`, `common_*.py`, `piccolo_images.py`, `piccolo_ocr.py` | Input processing sources bundled with checkpoints |
| `piccolo_checkpoint/piccolo_qwen35.jinja` | Decision template source |

Export copies the required sources into the checkpoint root, preserving module
names such as `piccolo_configuration`, `piccolo_modeling`,
`piccolo_loop_configuration`, `piccolo_loop_modeling` and `piccolo_processing`.
Inference loads the files inside the checkpoint.

## Installation and usage

Install the tools and their dependencies from the repository root:

```bash
python -m pip install ./scripts/checkpoints
```

Use the installed `piccolo-checkpoint` command or the script entry point below.

### Piccolo

```bash
python scripts/checkpoints/checkpoint.py convert /models/Qwen35-source /models/Piccolo \
  --template scripts/checkpoints/piccolo_checkpoint/piccolo_qwen35.jinja \
  --image-min-pixels 65536 --image-max-pixels 1638400 --max-length 32768
```

### Decision temperature (HF and SGLang)

Pass `--decision-temperature 1.3965` to store a global calibration temperature
in `config.json`. Candidate probabilities use `softmax(logits / decision_temperature)`.
HF returns the original logits. Rationale decoding stays greedy. Re-exporting
preserves the existing temperature unless overridden. The default is 1.0.
An explicit SGLang decision configuration takes precedence.

### Causal Attention (HF and SGLang)

The export option `--attention-mode causal` makes the language model's
full-attention layers attend only to the current position and earlier ones:

```bash
python scripts/checkpoints/checkpoint.py convert /models/source /models/Piccolo-causal \
  --attention-mode causal \
  --template scripts/checkpoints/piccolo_checkpoint/piccolo_qwen35.jinja \
  --image-min-pixels 65536 --image-max-pixels 1638400 --max-length 262144
```

The export stores `"text_config": {"is_causal": true, ...}` in `config.json`;
`false` means bidirectional attention over the whole prompt. GDN linear attention
is always causal and the vision module is unaffected. The option applies to both
Piccolo and PiccoloLoop; the number of loops is still controlled separately by
`loop_config`.

Defaults and migration:

- Converting original Qwen weights without the option stays bidirectional.
  Reconverting Piccolo weights keeps their existing mode, and an explicit
  `--attention-mode` overrides it.
- Configs without `text_config.is_causal` default to bidirectional attention.
- Re-export existing checkpoints to use this option. The mode is applied when the
  model is built from the Python sources bundled in the checkpoint, so editing
  `config.json` of an older export changes nothing.
- Both Transformers and the Piccolo SGLang plugin read the field at model
  load time. No extra server flag is needed.

Load a causal export like any other Piccolo checkpoint. By default, the model
scores the full prompt in one forward pass without generating any tokens.

```python
from transformers import AutoConfig, AutoModel, AutoProcessor
import torch

path = "/models/Piccolo-causal"
config = AutoConfig.from_pretrained(path, trust_remote_code=True)
assert config.text_config.is_causal is True
processor = AutoProcessor.from_pretrained(path, trust_remote_code=True)
model = AutoModel.from_pretrained(
    path, config=config, trust_remote_code=True,
    dtype=torch.bfloat16, attn_implementation="sdpa",
).eval().to("cuda:0")
payload = {"state": "The sky is blue.", "questions": {
    "q": {"type": "noul", "instructions": "Is the sky blue?"}
}}
with torch.inference_mode():
    for item in processor.encode_request(payload):
        probabilities = model(**item.inputs.to("cuda:0")).probabilities
        print(item.question_id, item.option_keys, probabilities)
```

### Rationale (HF)

Piccolo and PiccoloLoop can generate rationales with either bidirectional or
causal attention. No conversion flag is needed. If your checkpoint uses the
old field name, re-export it to update the bundled processor and model code.

Set `"rationale": True` on each `choice`, `noul`, or `score` question that
needs an explanation. The model scores the original prompt first, then appends
the winning candidate letter and a guide prefix to generate the explanation.
This leaves the probabilities unchanged. With the payload above:

```python
payload["questions"]["q"]["rationale"] = True
with torch.inference_mode():
    for item in processor.encode_request(payload):
        result = model(**item.inputs.to(model.device))
        print(item.question_id, item.option_keys, result.probabilities[0])
        if result.rationale_ids is not None:
            text = processor.decode_rationale(result.rationale_ids[0])
            print(result.rationale_finish_reason[0], text)
```

Both rationale fields are `None` for questions with generation disabled.
Greedy decoding ends with `"stop"` on `<|im_end|>` or EOS, or `"length"` when
it reaches 2,048 tokens or the remaining `--max-length` budget, whichever is
smaller. Encoding fails if the prompt, letter and guide leave no room to generate.

### Scoring several questions in one request (HF)

Reuse the HF `processor` and `model` loaded above. `encode_request` preprocesses
any images once and returns one item per question. Run the model once per item
and pair the probabilities with `item.option_keys` in order.

```python
payload = {
    "state": "The Settings window has a blue Save button.",
    "questions": {
        "color": {
            "type": "choice",
            "instructions": "What color is the button?",
            "criteria": {"a": "Blue", "b": "Red", "c": "Green"},
        },
        "action": {
            "type": "choice",
            "instructions": "What does the button do?",
            "criteria": {"save": "Save changes", "cancel": "Discard changes"},
        },
    },
}
with torch.inference_mode():
    for item in processor.encode_request(payload):
        probs = model(**item.inputs.to(model.device)).probabilities[0]
        print(item.question_id, dict(zip(item.option_keys, probs.tolist())))
```

### Adaptive grid localization (HF, VL checkpoints)

In Computer Use, Piccolo can find a click point in a screenshot.

Replace `screenshot.png` with your screenshot path and describe the target.
Each round shows the model the full screenshot and a numbered 3×3 grid over
the current crop. The model can zoom into a cell, accept the cyan cross at
the center, or report a missing or ambiguous target. No click is performed.

```python
from PIL import Image

with Image.open("screenshot.png") as image:
    grid = processor.adaptive_grid(image, "Click the Settings button")

with torch.inference_mode():
    while not grid.done:
        item = grid.encode()
        output = model(**item.inputs.to(model.device))
        grid.step(output.probabilities)

print(grid.result)
```

**Check `stop_reason` before using a `found` result.** Only `click_center`
means the model accepted the center. The search also returns `found` at the
final crop center after eight decisions (`max_rounds`) or when both dimensions
are at most one pixel (`pixel_resolution`).

- `point` gives normalized `[x, y]` coordinates from the top left. `point_px`
  gives original screenshot coordinates rounded down. `box` gives the normalized
  `{top, bottom, left, right}` bounds of the final search region. All three are
  `None` for `not_found` and `ambiguous`.
- `path` records each choice, the crop bounds in original pixels
  `[left, top, right, bottom]` and the normalized center before that choice.

To include previous actions or other context, pass JSON-serializable
`prior_actions` and `history` to `processor.adaptive_grid`.

### PiccoloLoop

Follow the [loop configuration](#loop-configuration) format and save the value of
`loop_config` to a local JSON file, such as `/path/to/loop-config.json`. The file
contains only that object, without the outer model identity fields.

```bash
python scripts/checkpoints/checkpoint.py convert /models/Qwen35-source /models/Piccolo-loop \
  --loop-config /path/to/loop-config.json \
  --template scripts/checkpoints/piccolo_checkpoint/piccolo_qwen35.jinja \
  --image-min-pixels 65536 --image-max-pixels 1638400 --max-length 32768
```

`--loop-config` selects the loop architecture. The example ranges below apply
only to the corresponding 24-layer 2B recipe; supply appropriate ranges for other
models. Reconverting a loop checkpoint preserves its architecture and loop
configuration by default. Piccolo exports reject loop configurations.

### Structural validation

```bash
python scripts/checkpoints/checkpoint.py validate /models/Piccolo-loop
```

Validation loads the checkpoint's AutoConfig, AutoProcessor and AutoModel, then
checks the frozen template, shard index, parameter names and shapes. Safetensors
headers supply weight shapes, and the model is constructed on the meta device,
without loading full weight tensors. Structural validation does not establish
numerical equivalence or model quality.

### GGUF export

Prepare a local copy of the llama.cpp source before running `convert-gguf`.
Pass its root directory to `--llama-cpp-dir`. The root must contain
`conversion/qwen.py` and `gguf-py/`. This source checkout is required for
every output format, including when llama.cpp is already installed from
prebuilt binaries. The exporter was tested with llama.cpp commit
`1548a240e36079f07856c95c53de1ec2770840ab`.

- **BF16 (default)** uses the Python converter from the source checkout
  and requires no llama.cpp build.
- **Q8_0 and Q4_K_M** also require a compatible `llama-quantize` executable.
  A build in the source checkout is picked up at `build/bin/llama-quantize`.
  For a compatible prebuilt binary or an executable in another directory,
  pass its path with `--llama-quantize-bin`.

```bash
python scripts/checkpoints/checkpoint.py convert-gguf \
  --input /models/Piccolo --output /models/Piccolo-BF16.gguf \
  --llama-cpp-dir /src/llama.cpp

python scripts/checkpoints/checkpoint.py convert-gguf \
  --input /models/Piccolo --output /models/Piccolo-Q8_0.gguf \
  --llama-cpp-dir /src/llama.cpp --weight-type q8_0

python scripts/checkpoints/checkpoint.py convert-gguf \
  -i /models/Piccolo -o /models/Piccolo-Q4_K_M.gguf \
  -l /src/llama.cpp -t q4_k_m
```

The short options are `-i` for `--input`, `-o` for `--output`,
`-l` for `--llama-cpp-dir`, `-t` for `--weight-type`, and
`-q` for `--llama-quantize-bin`.

Quantized exports apply llama.cpp's presets to a temporary BF16 GGUF. The
output directory needs room for both files during conversion.

To produce both quantized formats from the same checkpoint, run the BF16
export once as above and reuse it with the quantizer:

```bash
/src/llama.cpp/build/bin/llama-quantize \
  /models/Piccolo-BF16.gguf /models/Piccolo-Q8_0.gguf Q8_0
/src/llama.cpp/build/bin/llama-quantize \
  /models/Piccolo-BF16.gguf /models/Piccolo-Q4_K_M.gguf Q4_K_M
```

The source must be a standard `piccolo_qwen3_5` HF checkpoint and the output
must be a new file outside the checkpoint directory. The exporter uses the
Qwen3.5 tensor layout, excludes vision and MTP weights, and records the source's
full-attention mode and recurrent layer layout. The output keeps the
language model head and tokenizer. PiccoloLoop requires a runtime that executes
its configured loops and is outside this export path.

The file carries the decision template and readout settings under
`piccolo.decision.*`:

| Key suffix | Value |
| --- | --- |
| `version` | Decision contract version, currently `1` |
| `prompt_template` | The source checkpoint's frozen Jinja template |
| `candidate_labels`, `candidate_token_ids` | Ordered vocabulary labels and token IDs |
| `temperature` | Candidate softmax temperature, currently `1.0` |
| `max_length` | The smaller of the Processor limit and the model's context length |

For decision inference, use the source HF Processor to render and tokenize the
request, then pass its token IDs and candidate IDs to a GGUF runtime that scores
the whole prompt in one prefill. Read the last real prompt token's logits and
normalize over the requested candidates. A SystemOne runtime for this contract
is a separate integration from QwenPaw's historical `flex_twice` path.

## Conversion boundaries

The HF `convert` command requires complete Qwen3.5 VL Safetensors weights and
processor/tokenizer assets. Its output directory must be new; failed conversions
remove that output while preserving the source. Weights are hardlinked when
possible and copied otherwise. Treat linked weights as immutable.

Changing the template changes inference semantics; historical published scores
do not validate a new configuration. Conversion does not change pinned model
revisions in the release manifest. Third-party notices are retained in
[licenses](piccolo_checkpoint/licenses/).

## Loop configuration

Checkpoints retain standard HF weights, tokenizer, processor and
`chat_template.jinja` files. The `auto_map` in `config.json` points to independent
Python modules bundled with the checkpoint:

```json
{
  "model_type": "piccolo_qwen3_5_loop",
  "architectures": ["PiccoloLoopModel"],
  "auto_map": {
    "AutoConfig": "piccolo_loop_configuration.PiccoloLoopConfig",
    "AutoModel": "piccolo_loop_modeling.PiccoloLoopModel"
  },
  "loop_config": {
    "text": {
      "blocks": [
        {"layers": [8, 12], "alphas": [1, 0.375]},
        {"layers": [12, 16], "alphas": [1, 0.375]}
      ]
    },
    "vision": {"blocks": []}
  }
}
```

This is a configuration fragment. A complete configuration also includes the
language and vision towers and special token settings. `loop_config` is required;
`{}` means neither tower has additional recurrence. There is no separate
configuration format version field.

| Field | Constraints |
| --- | --- |
| `text`, `vision` | Optional; omitted towers default to `{"blocks": []}` |
| `blocks` | Required when a tower is explicitly provided; an ordered list |
| `layers` | Two integers defining a zero-based half-open range `[start,end)`, within the physical depth |
| `alphas` | A nonempty list of finite values in `[0,1]`, including the first pass |

Blocks must be ordered and disjoint; adjacent blocks are allowed. Unknown fields,
nested blocks and learnable coefficients are unsupported. Physical language
depth comes from `text_config.num_hidden_layers`; vision depth comes from
`vision_config.depth`. Each physical layer's weights are saved once. Recurrence
does not increase the number of parameter layers.

Each block completes all its passes before the next layer or block. Two adjacent
blocks with two passes execute as `A → A → B → B`. Layers outside loop blocks
execute once. Each pass updates hidden states as follows:

```text
h_next = h + alpha × (block(h) - h)
```

Mixing uses FP32 and casts the result back to the input dtype. `[0.5,0.5]` applies
a half-step update on both passes. `[0]` still computes the block but retains its
input at the exit. `[1]` is equivalent to ordinary single-pass execution.
Language and vision recurrence are configured independently. Vision recurrence
runs after patch embedding and before the merger. Each GDN pass starts with an
empty scan state, while hidden states continue from the preceding pass.
