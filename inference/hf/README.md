# Piccolo HF guide

[Back to the inference overview](../README.md)

This guide covers Transformers inference for Piccolo and PiccoloLoop. Both load
their model, processor and template from the checkpoint, without installing this
repository's model definitions or serving plugin. See the overview for shared
[inputs and outputs](../README.md#inputs-and-outputs).

- **Score candidates** with [example.py](example.py) using the [Transformers instructions](#using-transformers).
- **Explain a decision** by setting [`"rationale": True`](#rationale) in the same example.
- **Locate a target** with [example_point_bbox.py](example_point_bbox.py) to draw the [Point and BBox](#point-and-bbox) on a screenshot.

## Installation

```bash
python -m pip install -r inference/hf/requirements.txt
```

The example defaults to `device="cuda:0"`, `dtype=torch.bfloat16` and SDPA. For CPU
inference, set `device="cpu"` and `dtype=torch.float32`. Avoid optional GPU-only
FLA or causal-conv1d packages in a CPU environment, since Transformers may select
kernels that cannot run on CPU.

## Using Transformers

[example.py](example.py) is a complete minimal example. Set `model_path`, `device`,
`dtype` and `payload`, then run it from the repository root:

```bash
python inference/hf/example.py
```

The example calls `AutoProcessor.from_pretrained()` and
`AutoModel.from_pretrained()`, encodes requests with `processor.encode_request()`,
and runs the model forward pass. Piccolo and PiccoloLoop use the same flow.

`encode_request()` returns one encoded item per question. For a single question,
you can also use `processor(payload)`. Image requests pass through the complete
multimodal model. Probabilities always follow `item.option_keys`. The model and
processor support independent reloading after `save_pretrained()`.

### Multi-choice

```python
payload = {
    "state": "The bag contains a pen and a book.",
    "questions": {
        "items": {
            "type": "multi-choice",
            "instructions": "Which items are in the bag?",
            "criteria": {"A": "pen", "B": "key", "C": "book"},
        }
    },
}
with torch.inference_mode():
    result = model(**processor(payload).to(model.device))
print(result.choices, result.probabilities)
```

`choices` lists keys with P(true) ≥ 0.5 in input order and can be empty.
`probabilities` and `logits` have shape `[1, number_of_options]`.

### Optional OCR

With a checkpoint exported using the current tools, install
`opencv-python-headless` and `pyclipper`, then load the two PP-OCRv5 models
once and pass the backend when encoding:

```python
ocr = processor.load_ocr(
    "/models/PP-OCRv5_mobile_det_safetensors",
    "/models/en_PP-OCRv5_mobile_rec_safetensors",
    device="cuda:0",
)
items = processor.encode_request(payload, ocr=ocr)
```

The default device is CPU. Model paths can be omitted when the
[detector](https://huggingface.co/PaddlePaddle/PP-OCRv5_mobile_det_safetensors) and
[English recognizer](https://huggingface.co/PaddlePaddle/en_PP-OCRv5_mobile_rec_safetensors)
are in the local Hugging Face cache. Image requests include one transcription
per image in prompt order and still pass the original image inputs to the model.

## Requests and results

To use an existing request file, replace the example's `payload` with:

```python
import json
from pathlib import Path

payload = json.loads(Path("examples/request.json").read_text())
```

Inputs contain `state`, `questions` and optional `assets`. They do not need the
`model` field used by HTTP requests.

| Field | Meaning |
| --- | --- |
| `item.question_id` | Current question ID |
| `item.option_keys` | Candidate order |
| `item.inputs` | Encoded tensors ready to pass to the model |
| `result.logits` | Candidate scores |
| `result.probabilities` | Per-option P(true) for `multi-choice`, otherwise normalized over the candidate set |
| `result.choices` | Selected keys for `multi-choice`, otherwise `None` |
| `result.rationale_ids` | Tuple of 1D generated token-ID tensors when `rationale` is enabled, otherwise `None` |
| `result.rationale_finish_reason` | Tuple of `"stop"` / `"length"` finish reasons when `rationale` is enabled, otherwise `None` |

Candidate projection uses only the requested LM-head rows. Projection and softmax
run in FP32 with autocast disabled; the backbone retains its configured dtype.
This policy also applies to PiccoloLoop.

HF `noul` probabilities use false, true order. By default the model does not
generate answer tokens, and the checkpoint's processor rejects prompts exceeding
its context limit.

### Rationale

Set `"rationale": True` on a `choice`, `noul`, or `score` question to generate
a rationale for the selected answer. The default is `False`. The `point` and
`box` question types do not accept this field.

```python
payload = {
    "state": "The sky is blue.",
    "questions": {
        "q": {
            "type": "noul",
            "instructions": "Is the sky blue?",
            "rationale": True,
        }
    },
}
with torch.inference_mode():
    for item in processor.encode_request(payload):
        result = model(**item.inputs.to(model.device))
        text = processor.decode_rationale(result.rationale_ids[0])
        print(item.question_id, result.rationale_finish_reason[0], text)
```

Scoring probabilities remain unchanged because stage 1 scores the original prompt
before appending the selected letter and guide prefix. Generation uses greedy
decoding up to `2048` tokens (clipped to the remaining `max_length` budget; an
error is raised if no budget remains) and stops on `<|im_end|>` or the
tokenizer's EOS token. Both bidirectional (`is_causal=False`) and causal
(`is_causal=True`) checkpoints are supported: `PiccoloModel` uses two-stage
KV/GDN caching (preserving bidirectional prompt attention and causal suffix
attention), while `PiccoloLoopModel` runs uncached token-by-token Prefix-LM
forward passes while reusing encoded vision features.

## Point and BBox

Describe what you want to find in an image. Piccolo locates the target and
returns its position as a **Point** or its estimated bounds as a **BBox**.

For example, given [this screenshot](../../assets/showcase/snake.png) and
the instruction “Locate the snake's head”:

- **Point** gives the `(x, y)` coordinates of the snake's head.
- **BBox** gives the top, bottom, left and right edges of a rectangle around the predicted location.

### Run the example

One HF search returns both the Point and the BBox.
Set `model_path` in [example_point_bbox.py](example_point_bbox.py) and run
from the repository root:

```bash
python inference/hf/example_point_bbox.py
```

The script prints the result and, on success, saves `hf_point_bbox.png` with a red
ring around the Point and a blue rectangle for the BBox. Change `image_path`
and `instruction` to search your own screenshot.

### Locate a target in your own code

With the model and processor loaded as in
[example.py](example.py), replace the `encode_request()` loop with:

```python
from PIL import Image

with Image.open("assets/showcase/snake.png") as image:
    grid = processor.adaptive_grid(image, "Locate the snake's head.")

with torch.inference_mode():
    while not grid.done:
        item = grid.encode()
        output = model(**item.inputs.to(model.device))
        grid.step(output.probabilities)

print(grid.result)
```

### Interpret the result

The Point is the center of the final search region. The BBox follows the
edges of that region, so it may include nearby squares or only part of the head.

| `grid.result` field | Meaning |
| --- | --- |
| `status` | `found`, `not_found` or `ambiguous`. The latter two set all three coordinate fields to `None`. |
| `point` | Center as normalized `[x, y]`, measured from the top left of the original image |
| `point_px` | `[x, y]` in original pixels, rounded down |
| `box` | Normalized BBox bounds `{top, bottom, left, right}` |
| `confidence` | Always `None`. |
| `stop_reason` | Why the search ended |
| `path` | Each choice with the preceding region in pixels and its normalized center |

Check `stop_reason` before using a `found` result. Only `click_center` means
the model accepted the center. At `max_rounds` (eight decisions) or
`pixel_resolution` (both dimensions at most one pixel), the search returns
the center of the last selected cell as an estimate.

## PiccoloLoop

PiccoloLoop uses the same calls as Piccolo, without a separate profile or extra
inference parameters. Language and vision blocks execute according to the
checkpoint configuration, with one weight set per physical layer.

Each loop block completes all its passes before proceeding to later layers.
Every pass computes `h_next = h + alpha × (block(h) - h)` in FP32 and casts the
result back to the input dtype. Candidate scoring is unchanged; inference does
not use `generate()` or reuse KV/GDN caches.

To choose loop ranges or prepare a checkpoint, see the checkpoint tools'
[loop configuration](../../scripts/checkpoints/README.md#loop-configuration).
Existing checkpoints load their bundled inference code. To adopt an updated
readout implementation, re-export the checkpoint with the current checkpoint
tools; updating this repository alone does not update existing checkpoint code.
