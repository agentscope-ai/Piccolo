FROM python:3.12-slim AS builder
ARG PIP_INDEX_URL
RUN pip install --no-cache-dir huggingface_hub

ARG HF_ENDPOINT=https://huggingface.co
RUN HF_HUB_DISABLE_XET=1 python3 - <<'PY'
from huggingface_hub import snapshot_download

snapshot_download(
    "PaddlePaddle/PP-OCRv5_mobile_det_safetensors",
    revision="c5041d225cf951ff06900ab81a3c7d543c45e2ad",
    local_dir="/opt/ocr/det",
)
snapshot_download(
    "PaddlePaddle/en_PP-OCRv5_mobile_rec_safetensors",
    revision="e4abce2bbd335f6c3eda0507b7f8e8abd5af3419",
    local_dir="/opt/ocr/rec",
)
PY

WORKDIR /opt/piccolo
COPY inference/sglang/pyproject.toml ./
COPY inference/sglang/piccolo_serving/ ./piccolo_serving/
# Reuse the runtime image's CUDA and Python dependencies.
RUN pip install --no-cache-dir --no-deps --target /opt/plugin . 'pyclipper>=1.3'

FROM lmsysorg/sglang:v1.0.1
COPY --link --from=builder /opt/ocr/ /opt/ocr/
COPY --link --from=builder /opt/plugin/ /opt/sglang/lib/python3.12/site-packages/
RUN python3 -c "import cv2, pyclipper, piccolo_serving"
ENV SGLANG_PLUGINS=piccolo TOKENIZERS_PARALLELISM=false \
    PICCOLO_OCR_ENABLED=1 \
    PICCOLO_OCR_DET_MODEL=/opt/ocr/det \
    PICCOLO_OCR_REC_MODEL=/opt/ocr/rec
EXPOSE 18604

# Leave GPU visibility to Docker and append native SGLang options from docker run.
ENTRYPOINT ["python3", "-m", "sglang.launch_server", \
            "--model-path", "/models/Piccolo", "--served-model-name", "Piccolo", \
            "--host", "0.0.0.0", "--port", "18604", \
            "--trust-remote-code", "--dtype", "bfloat16", \
            "--context-length", "32768", "--mem-fraction-static", "0.80", \
            "--mamba-ssm-dtype", "float32"]
