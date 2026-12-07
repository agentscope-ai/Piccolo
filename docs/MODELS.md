# Published Piccolo models

Vision-language checkpoints: [Piccolo-0.8B-VL](https://huggingface.co/agentscope-ai/Piccolo-0.8B-VL), [Piccolo-2B-VL](https://huggingface.co/agentscope-ai/Piccolo-2B-VL), [Piccolo-4B-VL](https://huggingface.co/agentscope-ai/Piccolo-4B-VL), [Piccolo-9B-VL](https://huggingface.co/agentscope-ai/Piccolo-9B-VL), and [Piccolo-27B-VL](https://huggingface.co/agentscope-ai/Piccolo-27B-VL).

The 12 foundation and GGUF repositories below are public on Hugging Face and ModelScope and use Apache-2.0. Download links point to the current cards; [the manifest](../models/manifest.json) pins weight-bearing revisions, sizes and LFS SHA-256 checksums.

| Size | Complete Safetensors | BF16 GGUF | Q8_0 GGUF | Q4_K_M GGUF |
| --- | --- | --- | --- | --- |
| 4B | [HF](https://huggingface.co/agentscope-ai/Piccolo-4B) · [MS](https://www.modelscope.cn/models/AgentScope/Piccolo-4B) | [HF](https://huggingface.co/agentscope-ai/Piccolo-4B-BF16) · [MS](https://www.modelscope.cn/models/AgentScope/Piccolo-4B-BF16) | [HF](https://huggingface.co/agentscope-ai/Piccolo-4B-Q8_0) · [MS](https://www.modelscope.cn/models/AgentScope/Piccolo-4B-Q8_0) | [HF](https://huggingface.co/agentscope-ai/Piccolo-4B-Q4_K_M) · [MS](https://www.modelscope.cn/models/AgentScope/Piccolo-4B-Q4_K_M) |
| 9B | [HF](https://huggingface.co/agentscope-ai/Piccolo-9B) · [MS](https://www.modelscope.cn/models/AgentScope/Piccolo-9B) | [HF](https://huggingface.co/agentscope-ai/Piccolo-9B-BF16) · [MS](https://www.modelscope.cn/models/AgentScope/Piccolo-9B-BF16) | [HF](https://huggingface.co/agentscope-ai/Piccolo-9B-Q8_0) · [MS](https://www.modelscope.cn/models/AgentScope/Piccolo-9B-Q8_0) | [HF](https://huggingface.co/agentscope-ai/Piccolo-9B-Q4_K_M) · [MS](https://www.modelscope.cn/models/AgentScope/Piccolo-9B-Q4_K_M) |
| 27B | [HF](https://huggingface.co/agentscope-ai/Piccolo-27B) · [MS](https://www.modelscope.cn/models/AgentScope/Piccolo-27B) | [HF](https://huggingface.co/agentscope-ai/Piccolo-27B-BF16) · [MS](https://www.modelscope.cn/models/AgentScope/Piccolo-27B-BF16) | [HF](https://huggingface.co/agentscope-ai/Piccolo-27B-Q8_0) · [MS](https://www.modelscope.cn/models/AgentScope/Piccolo-27B-Q8_0) | [HF](https://huggingface.co/agentscope-ai/Piccolo-27B-Q4_K_M) · [MS](https://www.modelscope.cn/models/AgentScope/Piccolo-27B-Q4_K_M) |

BF16 is converted directly from the original complete Safetensors checkpoint. It retains some normalization and recurrent-state tensors as F32 and does not pass through integer quantization. GGUF is the text decision path; auxiliary vision/MTP tensors remain in the complete checkpoint. Download all numbered GGUF shards into one directory.

## Local model selection

Piccolo is integrated into [QwenPaw main](https://github.com/agentscope-ai/QwenPaw/blob/main/docs/local-piccolo.md). Use the [setup guide](QWENPAW.md) to install QwenPaw from source and its compatible llama.cpp runtime. The memory-aware catalog includes BF16 and Q8_0; Q4_K_M is available by repository ID.

| Model | Q8_0 catalog memory threshold | BF16 catalog memory threshold | BF16 download size |
| --- | ---: | ---: | ---: |
| 4B | 16 GB | 24 GB | 8.42 GB |
| 9B | 24 GB | 32 GB | 17.92 GB |
| 27B | 48 GB | 80 GB | 53.81 GB |

Thresholds are catalog policy, not measured peak-memory guarantees. The managed runtime serves one model at a time. Starting Piccolo selects the decision slot; automatic review and compaction each have their own opt-in switch.

## Deployment

For downloaded Safetensors checkpoints, follow the model card and see the [Transformers examples](../README.md#transformers) for text and image requests. For HTTP serving, see the [SGLang guide](../inference/sglang/README.md).

Inference for the published revisions above requires bidirectional prompt attention in full-attention layers, unchanged linear attention, the exact `flex_twice` layout and candidate-token probability readout. It generates no answer tokens. Stock causal chat completion is not equivalent. Causal full attention is an export-time option for custom checkpoints and is not used by the published revisions. For historical checkpoints, use the inference code commit specified in their model cards. The current reference Transformers and SGLang paths require [normalized Piccolo or PiccoloLoop checkpoints](../inference/README.md#checkpoint-requirements).

## Evaluation

[Benchmark results](../evaluation/README.md) summarize Piccolo performance. Each GGUF model card includes conversion details and numerical comparisons.

## Public entry points

- Website: [Decision](https://decisionplayground.agentscope.io/).
- Source and release notes: [agentscope-ai/Piccolo](https://github.com/agentscope-ai/Piccolo).
- ModelScope: [AgentScope model collection](https://www.modelscope.cn/collections/AgentScope/Piccolo).
