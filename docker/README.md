# Deploy Piccolo with Docker

Build the image from the Piccolo repository root with Docker BuildKit. The image is based on SGLang v1.0.1, installs the [Piccolo plugin](../inference/sglang/README.md), and downloads pinned PP-OCRv5 weights from Hugging Face during the build. Mount the main checkpoint when starting the container.

```bash
docker build -f docker/Dockerfile -t piccolo:sglang .
```

If a mirror is required, add these arguments before the final `.`.

```bash
--build-arg HF_ENDPOINT=https://hf-mirror.com \
--build-arg PIP_INDEX_URL=https://mirrors.aliyun.com/pypi/simple/
```

## Start the service

The host needs an NVIDIA driver and the NVIDIA Container Toolkit. Set `CHECKPOINT` to the absolute path of a [complete Piccolo or PiccoloLoop checkpoint](../inference/README.md#checkpoint-requirements). The service executes Python code bundled with the checkpoint, so mount only trusted directories.

```bash
CHECKPOINT=/path/to/checkpoint
docker run --rm --gpus all --ipc=host \
  -p 18604:18604 -v "$CHECKPOINT:/models/Piccolo:ro" \
  piccolo:sglang
```

The defaults are one GPU, BF16, a 32768-token context, and a 0.80 static memory fraction. OCR is enabled by default and runs on the CPU. The checkpoint processor must support `load_ocr`. Disable OCR with `-e PICCOLO_OCR_ENABLED=0`, or run OCR on a GPU with `-e PICCOLO_OCR_DEVICE=cuda:0`.

Append native SGLang arguments after the image name. PiccoloLoop requires TP=PP=1.
The following four-GPU example applies to ordinary Piccolo checkpoints only.
Set `API_KEY` on the host first.

```bash
docker run --rm --gpus 4 --ipc=host \
  -p 18604:18604 -v "$CHECKPOINT:/models/Piccolo:ro" \
  piccolo:sglang --tp-size 4 --mem-fraction-static 0.9 --api-key "${API_KEY:?}"
```

For ordinary Piccolo checkpoints, configure `--tp-size`, `--pp-size`, and `--dp-size` as required by the model and hardware. PiccoloLoop requires both TP and PP to remain 1.

## Call the API

Text and image requests use the same endpoint. The examples below assume authentication is disabled. When authentication is enabled, add `-H "Authorization: Bearer $API_KEY"` to `curl`.

```bash
curl --fail-with-body http://127.0.0.1:18604/v1/systemone \
  -H 'Content-Type: application/json' \
  -d '{"model":"Piccolo","state":"The sky is blue.","questions":{"q":{"type":"noul","instructions":"Is the sky blue?"}}}'
```

Images can be supplied as HTTP(S) URLs or `data_base64`. This command reads a local PNG from the repository root and sends its contents as base64 data.

```bash
curl --fail-with-body http://127.0.0.1:18604/v1/systemone \
  -H 'Content-Type: application/json' --data-binary @- <<JSON
{
  "model": "Piccolo",
  "state": {"image": "photo"},
  "assets": {"photo": {
    "type": "image", "format": "png",
    "data_base64": "$(base64 < arena/web/blog/assets/2048-poster.png | tr -d '\\n')"
  }},
  "questions": {"q": {"type": "noul", "instructions": "Is there text in the image?"}}
}
JSON
```
