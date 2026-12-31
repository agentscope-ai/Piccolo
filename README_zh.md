<p align="center"><img src="arena/web/playground/logos/blink.svg" width="72" alt="Piccolo"></p>

<h1 align="center">Piccolo</h1>
<p align="center"><strong>面向智能体工作流的快速决策模型</strong></p>
<p align="center">
  <a href="https://decisionplayground.agentscope.io/">🌐 Decision</a> ·
  <a href="https://github.com/agentscope-ai/Piccolo"><img src="assets/brands/github.svg" width="20" height="20" alt=""> GitHub</a> ·
  <a href="https://huggingface.co/agentscope-ai/Piccolo1.5-27B"><img src="assets/brands/huggingface.svg" width="20" height="20" alt=""> Hugging Face</a> ·
  <a href="https://www.modelscope.cn/models/AgentScope/Piccolo-27B"><img src="assets/brands/modelscope.png" width="20" height="20" alt=""> ModelScope</a>
</p>
<p align="center"><a href="README.md">English</a> / 简体中文 · <a href="https://decisionplayground.agentscope.io/piccolo-v1-5.html">Piccolo1.5 发布博客</a> · <a href="docs/MODELS.md">模型说明</a> · <a href="LICENSE">Apache-2.0</a></p>

Piccolo 是一个 **4B、9B、27B 决策模型系列**。给定当前状态、问题与候选项，它返回程序可以直接使用的结构化判断与候选概率，适用于工具审核、上下文筛选、数据工作流和交互环境。访问 [Decision Playground](https://decisionplayground.agentscope.io/) 体验，或通过 QwenPaw 在本地使用。

## News

- **[Piccolo1.5](https://decisionplayground.agentscope.io/piccolo-v1-5.html) 发布！** 在 79 项评测中，4B、9B 和 27B 三款多模态决策模型的综合均分均位列各自对比组第一。[评测结果](evaluation/README.md) · [在线体验](https://decisionplayground.agentscope.io/)
- **2026 年 12 月 4 日**，**Piccolo-27B-VL 以 76.77 分位列 Decision Index Vision Full 第 1**，较前版提高 1.18 分。[官方 Vision 榜单](https://huggingface.co/datasets/multimodalart/decision-index-vision-leaderboard)
- **2026 年 11 月 12 日**，**Piccolo-27B-VL 以 75.59 分位列 Decision Index Vision Full 第 1**。Piccolo-9B-VL 和 Piccolo-4B-VL 分别得分 68.35 和 67.46。[榜单快照](https://huggingface.co/spaces/multimodalart/jev-decision-index/blob/44be00f395c5af148320e9781945fe6ef4351283/data/vision.json)
- **2026 年 11 月 8 日**，Piccolo-VL 发布了 [4B](https://huggingface.co/agentscope-ai/Piccolo-4B-VL)、[9B](https://huggingface.co/agentscope-ai/Piccolo-9B-VL) 和 [27B](https://huggingface.co/agentscope-ai/Piccolo-27B-VL) 三款模型。
- **2026 年 10 月 30 日**，[Piccolo v1.0.0](https://github.com/agentscope-ai/Piccolo/tree/v1.0.0) 发布 4B、9B 和 27B 三款决策模型。

## 模型下载

从 Piccolo1.5 开始，我们将文本模型和视觉语言（VL）模型合并为一个系列。三款模型均支持文本和图像输入。每张模型卡都附有可运行的示例。

**从 Hugging Face 下载 Piccolo1.5** · [Piccolo1.5-4B](https://huggingface.co/agentscope-ai/Piccolo1.5-4B) · [Piccolo1.5-9B](https://huggingface.co/agentscope-ai/Piccolo1.5-9B) · [Piccolo1.5-27B](https://huggingface.co/agentscope-ai/Piccolo1.5-27B)

<details>
<summary>历史模型下载（Piccolo、GGUF 和 Piccolo-VL）</summary>

初代模型与 GGUF 版本的下载链接如下。

| 模型 | 完整 Safetensors | BF16 GGUF | Q8_0 GGUF | Q4_K_M GGUF |
| --- | --- | --- | --- | --- |
| Piccolo-4B | [HF](https://huggingface.co/agentscope-ai/Piccolo-4B) | [BF16](https://huggingface.co/agentscope-ai/Piccolo-4B-BF16) | [Q8_0](https://huggingface.co/agentscope-ai/Piccolo-4B-Q8_0) | [Q4_K_M](https://huggingface.co/agentscope-ai/Piccolo-4B-Q4_K_M) |
| Piccolo-9B | [HF](https://huggingface.co/agentscope-ai/Piccolo-9B) | [BF16](https://huggingface.co/agentscope-ai/Piccolo-9B-BF16) | [Q8_0](https://huggingface.co/agentscope-ai/Piccolo-9B-Q8_0) | [Q4_K_M](https://huggingface.co/agentscope-ai/Piccolo-9B-Q4_K_M) |
| Piccolo-27B | [HF](https://huggingface.co/agentscope-ai/Piccolo-27B) | [BF16](https://huggingface.co/agentscope-ai/Piccolo-27B-BF16) | [Q8_0](https://huggingface.co/agentscope-ai/Piccolo-27B-Q8_0) | [Q4_K_M](https://huggingface.co/agentscope-ai/Piccolo-27B-Q4_K_M) |

`-BF16` GGUF 从完整 Safetensors 直接转换，部分归一化和递归状态张量保留 F32；Q8_0、Q4_K_M 用较小体积换取一定数值精度损失。下载分片模型时，须将**全部 GGUF 分片放在同一目录**。[完整模型说明、固定 revision 与限制](docs/MODELS.md)。

此前发布的 Piccolo-VL 系列也支持多模态输入。

- [Piccolo-0.8B-VL](https://huggingface.co/agentscope-ai/Piccolo-0.8B-VL)
- [Piccolo-2B-VL](https://huggingface.co/agentscope-ai/Piccolo-2B-VL)
- [Piccolo-4B-VL](https://huggingface.co/agentscope-ai/Piccolo-4B-VL)
- [Piccolo-9B-VL](https://huggingface.co/agentscope-ai/Piccolo-9B-VL)
- [Piccolo-27B-VL](https://huggingface.co/agentscope-ai/Piccolo-27B-VL)

同时，[ModelScope / Piccolo-27B](https://www.modelscope.cn/models/AgentScope/Piccolo-27B) 已开放下载，初代模型与 GGUF 版本的 12 个仓库收录在 [AgentScope 模型合集](https://www.modelscope.cn/collections/AgentScope/Piccolo)。

</details>

## Piccolo1.5 新能力

| 能力 | 示例 | 返回结果 |
| --- | --- | --- |
| [`rationale` 决策解释](inference/hf/README.md#rationale) | 判断工具调用是否会修改文件，并解释原因 | 先给出候选概率，再解释选中的答案 |
| [`point` 点定位](inference/sglang/README.md#point) | 在截图中找到“设置”按钮的点击位置 | 归一化坐标 `x` 和 `y` |
| [`box` 框定位](inference/sglang/README.md#box) | 在截图中框出“设置”按钮 | 目标区域的估计边界 `top, bottom, left, right` |


## 部署方法

### Piccolo1.5

Piccolo1.5 支持用 Transformers 在本地推理，也支持用 SGLang 提供 HTTP 服务。默认分支加载 `PiccoloLoopModel`，按 `config.json` 中的设置重复执行指定层。`no-loop` 分支使用相同权重，加载 `PiccoloModel`，每层只执行一次。

- **[Transformers](inference/hf/README.md)** — 在 Python 中加载模型，直接运行推理。
- **[SGLang](inference/sglang/README.md)** — 启动 HTTP 服务，通过 `/v1/systemone` 接口发送请求。
- **[Docker](docker/README.md)** — 构建镜像并挂载 Piccolo1.5 模型权重，在容器中运行 SGLang。

### 早期模型

<details>
<summary>早期模型的 Transformers 部署示例</summary>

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

</details>

### Docker

按 [Docker 指南](docker/README.md)构建镜像、挂载模型权重并启动 SGLang 服务。

## 评测表现

### Piccolo1.5 在 79 项评测上的表现

| 模型 | 文本 (43) | 多模态 (20) | 智能体安全 (16) | 综合均分 | 较 1.0 | 组内排名 |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Piccolo1.5-4B | 73.03 | 64.54 | 48.96 | **62.18** | +6.10 | 1 / 15 |
| Piccolo1.5-9B | 74.43 | 63.52 | 46.49 | **61.48** | +3.29 | 1 / 12 |
| Piccolo1.5-27B | 79.69 | 72.79 | 67.28 | **73.25** | +4.57 | 1 / 14 |

综合均分按 18 项能力等权计算，三个领域各占三分之一。智能体安全分数来自论文评测时使用的 [Agent Cyber Decision Index](https://github.com/agentscope-ai/AgentCyberDecisionIndex) 公开集。增幅以同规模的 Piccolo1.0 为基准。4B 组包含 12 个检查点和 3 个 API 模型，9B 和 27B 组分别包含 12 个和 14 个检查点。[技术报告数据](https://decisionplayground.agentscope.io/piccolo-v1-5.html#general) · [分项成绩](evaluation/README.md)

### Decision Index 与应用评测

Text Full 和 Text Public 分别为 Decision Index 文本榜的全量和公开集得分。后三列为应用评测准确率。横线表示本表未报告该项成绩。

| Model | Text Full | Text Public | JevBench-231 | HarnessJevBench Hard | DataJevBench |
| --- | ---: | ---: | ---: | ---: | ---: |
| Piccolo1.5-27B | — | — | 95.24% | 85.93% | 85.00% |
| Piccolo1.5-9B | — | — | 90.91% | 70.00% | 74.20% |
| Piccolo1.5-4B | — | — | 87.45% | 63.56% | 73.20% |
| Piccolo-27B | 68.40 | 68.08 | 92.21% | 84.41% | 82.60% |
| Piccolo-9B | 57.34 | 60.30 | 89.61% | 70.68% | 69.20% |
| Piccolo-4B | 50.00 | 57.14 | 87.01% | 63.22% | 71.20% |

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
    <td width="50%" align="center"><a href="https://cloud.video.taobao.com/vod/koN93pGymnXExAkcLd-jG70nZH0abu65D8U9Vl0Eod8.mp4"><img src="https://decisionplayground.agentscope.io/blog/assets/zenless-zone-zero.gif" width="100%" alt="绝区零战斗实录，点击播放完整视频（1:35）"></a></td>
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

Piccolo 在全注意力层使用双向 prompt attention，保留线性注意力层计算，直接读取候选 token 的 logits 并归一化，通过原生 `/v1/systemone` 返回结构化结果。决策本身无需生成回答文本。普通因果聊天接口不实现这一协议。[推理总览与请求格式](inference/README.md)。

## 本地运行 Arena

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
| [examples/osty/](examples/osty/README.md) | 用 Osty 审查智能体的输入输出和工具调用 |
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
