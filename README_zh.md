<p align="center"><img src="arena/web/playground/logos/blink.svg" width="72" alt="Piccolo"></p>

<h1 align="center">Piccolo</h1>
<p align="center"><strong>面向智能体工作流的快速决策模型</strong></p>
<p align="center">
  <a href="https://decisionplayground.agentscope.io/">🌐 Decision</a> ·
  <a href="https://github.com/agentscope-ai/Piccolo"><img src="assets/brands/github.svg" width="20" height="20" alt=""> GitHub</a> ·
  <a href="https://huggingface.co/agentscope-ai/Piccolo-27B"><img src="assets/brands/huggingface.svg" width="20" height="20" alt=""> Hugging Face</a> ·
  <a href="https://www.modelscope.cn/models/AgentScope/Piccolo-27B"><img src="assets/brands/modelscope.png" width="20" height="20" alt=""> ModelScope</a>
</p>
<p align="center"><a href="README.md">English</a> / 简体中文 · <a href="docs/piccolo-blog.md">发布 Blog</a> · <a href="docs/MODELS.md">模型说明</a> · <a href="LICENSE">Apache-2.0</a></p>

Piccolo 是一个 **4B、9B、27B 决策模型系列**。给定当前状态、问题与候选项，它返回程序可以直接使用的结构化判断与候选概率，适用于工具审核、上下文筛选、数据工作流和交互环境。访问 [Decision 官网](https://decisionplayground.agentscope.io/)体验，或通过 QwenPaw 在本地使用。

## News

- **October 30, 2026** — [Piccolo v1.0.0](https://github.com/agentscope-ai/Piccolo/tree/v1.0.0) released the 4B, 9B and 27B decision models.
- **November 8, 2026** — We released Piccolo-VL checkpoints in [4B](https://huggingface.co/agentscope-ai/Piccolo-4B-VL), [9B](https://huggingface.co/agentscope-ai/Piccolo-9B-VL) and [27B](https://huggingface.co/agentscope-ai/Piccolo-27B-VL) sizes.
- **2026 年 11 月 12 日**，**Piccolo-27B-VL 以 75.59 分位列 Decision Index Vision Full 第 1**。Piccolo-9B-VL 和 Piccolo-4B-VL 分别得分 68.35 和 67.46。[榜单快照](https://huggingface.co/spaces/multimodalart/jev-decision-index/blob/44be00f395c5af148320e9781945fe6ef4351283/data/vision.json)
- **2026 年 12 月 4 日**，**Piccolo-27B-VL 以 76.77 分位列 Decision Index Vision Full 第 1**，较前版提高 1.18 分。[官方 Vision 榜单](https://huggingface.co/datasets/multimodalart/decision-index-vision-leaderboard)

## 模型下载

模型 checkpoints 与 GGUF 版可从如下链接下载：

| 模型 | 完整 Safetensors | BF16 GGUF | Q8_0 GGUF | Q4_K_M GGUF |
| --- | --- | --- | --- | --- |
| Piccolo-4B | [HF](https://huggingface.co/agentscope-ai/Piccolo-4B) | [BF16](https://huggingface.co/agentscope-ai/Piccolo-4B-BF16) | [Q8_0](https://huggingface.co/agentscope-ai/Piccolo-4B-Q8_0) | [Q4_K_M](https://huggingface.co/agentscope-ai/Piccolo-4B-Q4_K_M) |
| Piccolo-9B | [HF](https://huggingface.co/agentscope-ai/Piccolo-9B) | [BF16](https://huggingface.co/agentscope-ai/Piccolo-9B-BF16) | [Q8_0](https://huggingface.co/agentscope-ai/Piccolo-9B-Q8_0) | [Q4_K_M](https://huggingface.co/agentscope-ai/Piccolo-9B-Q4_K_M) |
| Piccolo-27B | [HF](https://huggingface.co/agentscope-ai/Piccolo-27B) | [BF16](https://huggingface.co/agentscope-ai/Piccolo-27B-BF16) | [Q8_0](https://huggingface.co/agentscope-ai/Piccolo-27B-Q8_0) | [Q4_K_M](https://huggingface.co/agentscope-ai/Piccolo-27B-Q4_K_M) |

`-BF16` GGUF 从完整 Safetensors 直接转换，部分归一化和递归状态张量保留 F32；Q8_0、Q4_K_M 用较小体积换取一定数值精度损失。下载分片模型时，须将**全部 GGUF 分片放在同一目录**。[完整模型说明、固定 revision 与限制](docs/MODELS.md)。

多模态版本模型 checkpoint 对图像多模态问题表现更佳，可以从如下链接下载：

- [Piccolo-0.8B-VL](https://huggingface.co/agentscope-ai/Piccolo-0.8B-VL)
- [Piccolo-2B-VL](https://huggingface.co/agentscope-ai/Piccolo-2B-VL)
- [Piccolo-4B-VL](https://huggingface.co/agentscope-ai/Piccolo-4B-VL)
- [Piccolo-9B-VL](https://huggingface.co/agentscope-ai/Piccolo-9B-VL)
- [Piccolo-27B-VL](https://huggingface.co/agentscope-ai/Piccolo-27B-VL)

同时，[ModelScope / Piccolo-27B](https://www.modelscope.cn/models/AgentScope/Piccolo-27B) 已开放下载，全部 12 个 Piccolo 仓库收录在 [AgentScope 模型合集](https://www.modelscope.cn/collections/AgentScope/Piccolo)。

## 部署方法

### 基于 transformers 部署

**Piccolo-4B/9B/27B**

> 优先参照 HuggingFace 或 ModelScope 的模型卡部署。

在下载完模型 checkpoint 后，使用如下命令即可测试模型

```
python -m pip install -r Piccolo-4B/requirements.txt
python Piccolo-4B/piccolo_inference.py --model Piccolo-4B --request request.json --device cuda:0
```

request.json 示范

```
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

**Piccolo-*B-VL**

请直接参照 HuggingFace 或 ModelScope 的模型卡配置环境并运行：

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

### 基于 SGLang 部署

参考 [推理](https://github.com/agentscope-ai/Piccolo/tree/main/inference)。

## 评测表现

| Model | Vision Full | Vision Public | Vision Private | Text Full | Text Public | JevBench-231 | HarnessJevBench Hard | DataJevBench |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| **Piccolo-27B-VL** | **76.77** | **81.17** | **72.37** | — | — | — | — | — |
| Piccolo-9B-VL | 68.35 | 71.67 | 65.04 | — | — | — | — | — |
| Piccolo-4B-VL | 67.46 | 71.42 | 63.49 | — | — | — | — | — |
| Piccolo-27B | — | — | — | 68.40 | 68.08 | 92.21% | 84.41% | 82.60% |
| Piccolo-9B | — | — | — | 57.34 | 60.30 | 89.61% | 70.68% | 69.20% |
| Piccolo-4B | — | — | — | 50.00 | 57.14 | 87.01% | 63.22% | 71.20% |

Piccolo 的评测成绩与 [结果数据](evaluation/README.md)同步，完整排名见 [在线榜单](https://decisionplayground.agentscope.io/)。

## 方法：让反馈驱动下一轮训练

Piccolo 将模型优化组织为 **诊断 → 数据选择与构造 → 训练评测 → 更新配方** 的循环。多源材料统一为“状态、问题、候选项、目标分布”，结合语义切片与逐题学习信号，定位值得继续学习的数据。Agent 据此调整配比、补充能力缺口并比较实验。训练与推理使用一致的候选接口、双向 prompt attention 和源自 FlexDM 的 `flex_twice` 布局。方法和应用见 [发布 Blog](docs/piccolo-blog.md)。

## 看见连续决策

九段归档游戏回放呈现模型的连续动作，有概率记录的场景在右侧展示候选分布。交互播放器支持暂停、拖动与逐步查看。点击《绝区零》预览，可播放完整的 95 秒战斗实录。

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
    <td width="50%" align="center"><a href="arena/web/playground/data/home-decision.json"><img src="assets/showcase/completed/othello.gif" width="100%" alt="黑白棋"></a></td>
    <td width="50%" align="center"><a href="https://decisionplayground.agentscope.io/blog/assets/zenless-zone-zero.mp4"><img src="https://decisionplayground.agentscope.io/blog/assets/zenless-zone-zero.gif" width="100%" alt="绝区零战斗实录，点击播放完整视频（1:35）"></a></td>
  </tr>
</table>

回放保留原 checkpoint 身份和终局，与上方发布模型的 benchmark 表分开记录。GIF 播放速度不代表模型推理延迟。[来源与复现说明](docs/SHOWCASE.md)。

## QwenPaw：本地部署的决策模型

Piccolo 已集成到 **[QwenPaw 主分支](https://github.com/agentscope-ai/QwenPaw/blob/main/docs/local-piccolo.md)**。按 [安装指南](docs/QWENPAW.md)从官方源码安装 QwenPaw，并配置 **兼容 Piccolo 的 llama.cpp 运行时**。

1. 打开 **模型 → QwenPaw Local → 决策模型**，下载适合设备的 Piccolo BF16 或 Q8_0 GGUF，点击 **启动**，到 **模型 → 默认模型 → 决策模型** 确认选择。Q4_K_M 也已发布，可按仓库 ID 自定义下载。

   ![本地模型下载](assets/qwenpaw/zh-model-download.jpg)

2. 在会话模型菜单启用 **使用决策模型**，将工具审批模式设为 **决策模型模式**。

   ![自动审核入口](assets/qwenpaw/zh-automatic-review.jpg)

3. 在 **运行配置 → 上下文容量** 中启用上下文压缩，再打开独立的 **决策模型压缩** 开关。

   ![上下文压缩入口](assets/qwenpaw/zh-context-compaction.jpg)

[观看 QwenPaw 结算审计实录](https://decisionplayground.agentscope.io/piccolo.html#qwenpaw-showcase)。Piccolo 自动放行两次 Bash 读取，识别到覆盖报告的破坏性风险后拒绝自动放行。操作者点选 Deny，核算结果为 ¥188，原报告保留 ¥276。

启动模型不会自动开启审核与压缩。内置 llama.cpp 同时运行**一个模型**，对话模型可以使用其他提供商。原生审批阈值和人工确认回退继续生效。[三步配置截图](assets/qwenpaw/README.md)。

Piccolo 在全注意力层使用双向 prompt attention，保留线性注意力层计算，直接读取候选 token 的 logits 并归一化，通过原生 `/v1/systemone` 返回结果，不生成回答文本。普通因果聊天接口不实现这一协议。[推理总览与请求格式](inference/README.md)。

## 本地运行 Arena

完整 Blog 视频使用 Git LFS；克隆后执行 `git lfs pull`。Actions 源码包已包含全部素材。

只读预览仅需 Python 3：

```bash
python3 -m http.server 8080 --bind 127.0.0.1 --directory arena/web
```

打开 **http://127.0.0.1:8080/completed-showcase.html** 或 **http://127.0.0.1:8080/showcase.html**。运行完整应用前停止静态服务，使用 Python 3.12 与 Node.js 22：

```bash
cd arena
python3.12 -m venv .venv
.venv/bin/python -m pip install -e .
bash scripts/run.sh
```

打开 **http://127.0.0.1:8080/**。详见 [Arena 文档](arena/README.md)、[API](arena/docs/API.md) 和 [共享引擎](arena/docs/ENGINE.md)。

## 仓库内容

| 目录 | 内容 |
| --- | --- |
| [models/](models/README.md) | 已发布模型入口与固定 revision 清单 |
| [inference/](inference/README.md) | HF 推理与 SGLang 服务 |
| [examples/](examples/README.md) | 最小决策请求与本地调用 |
| [evaluation/](evaluation/README.md) | 基准成绩与本地评测指南 |
| [arena/](arena/README.md) | 交互应用、引擎、榜单和回放 |
| [arena/docs/WEBSITE.md](arena/docs/WEBSITE.md) | 双语官网源码、Method 图示与本地预览 |
| [examples/workflows/](examples/workflows/README.md) | 12 个双语 Harness / Data 工作流案例 |
| [docs/piccolo-blog.md](docs/piccolo-blog.md) | 公众号与小红书共用的发布母稿 |

## 复现与贡献

```bash
cd arena
python3.12 scripts/export_home_decision.py --check
python3.12 -m unittest tests.test_home_decision -v
```

素材复现见 [Showcase 说明](docs/SHOWCASE.md)。反馈问题时附玩法、种子、步骤及脱敏回放，保留原参与者身份与终局。版本变更见 [变更说明](CHANGELOG.md)。

## 许可与署名

仓库自有代码采用 **[Apache-2.0](LICENSE)**，已发布模型权重也采用 Apache-2.0。第三方组件保留各自许可，详见 [NOTICE](NOTICE)、[Arena 第三方说明](arena/docs/THIRD_PARTY.md) 与 [FlexDM MIT 声明](scripts/checkpoints/piccolo_checkpoint/licenses/FlexDM-MIT.txt)。Arena 改编自 JevArena，历史 `jev.*` 协议、`JEV_*` 环境变量与回放 ID 保留。
