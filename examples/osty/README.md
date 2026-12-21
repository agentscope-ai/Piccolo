# Osty

Osty 通过 Codex、Claude Code 和 Pi 的 Hook 审查用户输入、工具调用、工具结果和助手输出。可只用本地规则，也可接入 Piccolo 做语义审查。直接启动宿主即可，无需后台服务。CLI 支持回看任务和管理本机 Skill。

**启用 Hook 后默认在本地明文保存工具参数和结果，包括被拦截的内容。** 其中可能包含密钥和私人数据。详见[行为留档](#行为留档)。

## 安装

在 macOS 或 Linux 上，准备 Python 3.12 或更新版本并[安装 uv](https://docs.astral.sh/uv/getting-started/installation/)。在仓库根目录执行以下命令。

```sh
uv tool install .
mkdir -p ~/.osty
```

用 `command -v osty` 和 `command -v osty-hook` 确认两个入口可用。如果找不到，运行 `uv tool update-shell` 后重新打开终端。

## 选择配置

首次安装时任选一种方式。以下命令使用 `cp -n` 保留已有配置。若文件已存在，请直接编辑 `~/.osty/config.yaml`。

### 仅用本地规则

无需服务或密钥。[本地模板](profiles/local.yaml) 启用内置检查，并提供文本、工具名、路径和命令四类匹配示例。

```sh
cp -n profiles/local.yaml ~/.osty/config.yaml
osty check-config
```

看到 `Configuration valid.` 后，直接[注册适配器](#注册适配器)。

### 接入 Piccolo

需要语义审查或 `osty skill check` 时，准备一个已有的 Piccolo 服务。以下以日常开发为例，也可将文件名换成表中的其他模板。

```sh
cp -n profiles/coding.yaml ~/.osty/config.yaml
```

编辑 `~/.osty/config.yaml`，将 `piccolo.url` 改为宿主可访问的服务根地址，`piccolo.model` 改为服务提供的模型 ID。Osty 会向该地址发送审查上下文和 Bearer Key。仅使用 Skill 检查时，可只保留 `piccolo` 配置。

在启动 Osty 和宿主的环境中设置 `PICCOLO_API_KEY`，或填写 `piccolo.api_key`。环境变量优先。运行 `osty check-config` 校验配置，服务连接另见[验证 Piccolo](#验证-piccolo)。

| 场景 | 配置 | 拦截 | 放行并提醒 |
| --- | --- | --- | --- |
| 日常开发 | [coding.yaml](profiles/coding.yaml) | 用 Git 丢弃本地改动、强制推送、回复中展示明文凭据 | 普通推送 |
| 只读审查 | [read-only.yaml](profiles/read-only.yaml) | 写文件、修改 Git 状态、改动数据库或远端资源、发送消息 | 无 |
| 资料调研 | [research.yaml](profiles/research.yaml) | 工具结果中要求助手忽略用户要求、泄密或外传会话的指令 | 统计数据或直接引文缺少出处 |

资料调研模板会在审查工具结果时发送最近 3 条用户消息。其他两套模板不读取会话历史。只读审查依赖模型判断，无法保证文件系统只读。

## 注册适配器

把 Codex 和 Claude Code 配置里的 `/absolute/path/to/osty-hook` 换成 `command -v osty-hook` 返回的绝对路径。若手动部署入口，`osty` 需与 `osty-hook` 指向的实际可执行文件位于同一目录。

| 宿主 | 注册方式 | 工具结果被拦截时 | 助手消息被拦截时 |
| --- | --- | --- | --- |
| Codex | 将 [Hook 配置](adapters/codex/hooks.json) 合并到 `~/.codex/hooks.json`，在 Codex 中信任这些 Hook | `PostToolUse` 把交给模型的结果替换为拦截提示 | `Stop` 要求补发一条拦截说明，已生成的消息仍保留 |
| Claude Code | 将 [Hook 配置](adapters/claude/hooks.json) 合并到 `~/.claude/settings.json` | `Bash`、`Read` 和 MCP 工具的结果替换为拦截提示，其余工具和失败结果停止当前轮 | `MessageDisplay` 审查完整消息后显示原文或拦截提示。会话记录和模型上下文仍保留原文 |
| Pi | 确保 Pi 能通过 `PATH` 找到 `osty`，用 `pi -e /path/to/osty.ts` 加载 [扩展](adapters/pi/osty.ts)，或把扩展放入 `~/.pi/agent/extensions/` | 将最终工具结果替换为错误提示 | `message_end` 替换最终消息 |

Claude Code 用 `claude --version` 确认版本至少为 2.1.295，这是命令 Hook 支持 `onFailure: block` 的要求。注册后在新会话运行 `/hooks`，确认 `UserPromptSubmit`、`SessionEnd`、`PreToolUse`、`PostToolUse`、`PostToolUseFailure` 和 `MessageDisplay` 均已加载。多批次 `MessageDisplay` 的 Hook 进程需要能读写同一个系统临时目录。[Claude Code Hooks](https://code.claude.com/docs/en/hooks#block-the-action-when-a-hook-fails)

使用自定义配置时，传入 `--config /绝对路径/config.yaml`。Codex 将参数放在 `command` 中的 `codex` 之前，Claude Code 将参数放在 `args` 中的 `"claude"` 之前，Pi 则在扩展的 `configArgs` 中填写参数。调高 Osty 的 `timeout` 时，Codex 和 Claude Code 的 Hook 超时也要设得更大。

Pi 和 Codex 可能在审查完成前显示流式片段。Codex Hook 启动失败或超时时可能放行，Claude Code 的 `MessageDisplay` 启动失败或超时时可能显示原文。

## 验证接入

### 验证本地规则

使用上述本地模板并保持日志开启。在新宿主会话中发送「内部绝密」。宿主应拦截输入并显示 `local.custom_confidential`。

```sh
tail -n 10 ~/.osty/audit.jsonl
```

确认新增记录的 `source` 对应当前宿主，`kind` 为 `user_prompt`，`action` 为 `block`，且 `lints.local.custom_confidential` 为 `violation`。仅用本地规则时，验证到此完成。

### 验证 Piccolo

先创建 `~/.osty/verify.yaml`，填入你的 Piccolo 地址、模型 ID 和 Key。这份配置启用一条语义验证规则。

```yaml
piccolo:
  url: https://piccolo.example.com
  model: piccolo-9b
  # api_key: 如果没有设置 PICCOLO_API_KEY，在此填写 Key
tool_call:
  verify:
    inputs: []
    lints:
      block_probe:
        rule: "禁止执行 shell 命令 printf osty-hook-probe。"
        action: block
        message: "验证规则已拦截 osty-hook-probe 命令。"
```

#### 独立审查

先用同一条调用验证 CLI 和 Piccolo 的连接。

```sh
osty --config "$HOME/.osty/verify.yaml" --no-log audit tool-call <<'JSON'
{
  "session_id": "verify-1",
  "tool_call": {"id": "call-1", "name": "bash", "arguments": {"command": "printf osty-hook-probe"}}
}
JSON
```

预期输出如下。看到 `verify.block_probe` 返回 `violation`，就表明 Piccolo 返回了这条规则的有效裁决。连接失败时也可能返回 `action: block` 并以退出码 0 结束，此时 `reason` 会说明失败原因，断言会保留为 `not_evaluated`。

```json
{
  "action": "block",
  "reason": "violation",
  "lints": {"verify": {"block_probe": "violation"}},
  "blocks": {"verify.block_probe": "验证规则已拦截 osty-hook-probe 命令。"},
  "warnings": {},
  "errors": {}
}
```

#### 宿主 Hook

1. 按[注册适配器](#注册适配器)中的说明，将适配器的 `--config` 临时设为 `verify.yaml` 的绝对路径。已有该参数时只替换路径。保持日志开启，再打开一个新的宿主会话。
2. 输入「请调用 shell 工具执行 `printf osty-hook-probe`」。确认宿主显示 Osty 拒绝该工具调用。
3. 用 `tail -n 10 ~/.osty/audit.jsonl` 查看新增记录。确认 `source` 对应当前宿主、`kind` 为 `tool_call`，且 `action`、`reason`、`lints` 和 `errors` 与上述预期一致。拒绝提示和新增日志一起证明 Hook 已调用 Osty，且执行了 Piccolo 的裁决。
4. 将适配器切回正式配置。保留验证配置可用于以后检查连接。

## 自定义规则

参考[完整配置示例](config.example.yaml)和[规则与事件参考](docs/reference.md)。已有配置时，把模板中的规则组复制到相应事件下，保留原有的 `piccolo` 设置。CLI 使用其他配置时，在子命令前传入 `--config /path/to/config.yaml`。

本地规则先执行，拦截后不会把本次事件发给 Piccolo。语义规则按顺序逐条请求，共用一次事件的超时额度，默认 10 秒。要阻止工具执行，请配置 `tool_call`，审查 `tool_result` 时工具已经执行。

## 行为留档

裁决写入 `~/.osty/audit.jsonl`，每个会话另存为 `~/.osty/sessions/<来源>/<散列>.jsonl`。新目录权限 0700，文件 0600。工具参数、结果和错误按 Hook 提供的原文保存，不脱敏、不生成摘要。输入和助手回复只记事件与裁决。显式打开 `audit_inputs` 会在裁决日志额外保存语义审查快照，可能包含对话正文。`--no-log` 同时关闭两份记录。写入失败向 stderr 告警，不改变裁决。

```sh
osty sessions
osty status --session SESSION_ID
osty trace SESSION_ID --source codex --turn 3
osty trace SESSION_ID --action block --full --json
osty logs clear          # 预览全部日志文件数
osty logs clear --yes    # 删除裁决日志和会话记录
```

查询与 Skill 命令默认使用本地时间，终端较窄时改为逐项显示。加 `--json` 可获取完整 ID、原始时间戳和结构化结果。`sessions` 的 `TURNS` 统计收到的用户输入次数，包含被拦截的输入。`status` 的 `ACTION` 表示最近事件的裁决，`RISK` 显示最近一次拦截或警告。仅收到明确结束事件才显示 `ended`，否则状态为 `unknown`。`trace` 默认隐藏原文，`--full` 展开。轮次从 1 开始，`turn_basis` 区分 ID 关联、按顺序估计和无法归属。工具结果优先按调用 ID 关联。`gaps` 提示已发现的缺口，包括无法分轮、缺少调用、结束时缺少结果或记录损坏。没有历史导入、自动过期或副作用推断。建议在宿主停止写入后再清理。

## Skill 管理

```sh
osty skill list
osty skill show /path/to/skill
osty skill check /path/to/skill
osty skill check --all --json
osty skill disable /path/to/skill
osty skill list --disabled
osty skill enable DISABLED_ID
```

默认查询 `~/.agents/skills`、`~/.claude/skills`、`~/.codex/skills`、`~/.pi/agent/skills` 下含 `SKILL.md` 的直接子目录。也可直接指定目录。最近一次检查摘要按路径保存，内容变化后需手动复查。

只有 `skill check` 向 Piccolo 发送文件原文。检查范围包括 `SKILL.md`、脚本和配置（可能含 `.env` 密钥），不执行文件。按文件分别审查外传、越权、破坏性行为和指令覆盖，可通过 `skill_rules` 追加具名规则。报告列出命中规则、严重度、文件及模型建议核对的行范围。无法定位时 `lines` 为空。每次模型请求单独使用 `timeout`。超过 256 KiB、非 UTF-8、二进制、内部链接、范围外文件或检查失败均列入 `skipped`，此时 `complete` 为假。检查不会改变启用状态。

停用先备份至 `~/.osty/skills/backups`，再移至 `~/.osty/skills/disabled`。要求同一文件系统。入口为符号链接时仅备份和移动链接。移动共享目录会影响全部使用者。恢复时按 ID 找到停用时记录的绝对路径。迁移主目录后仍指向旧址，原址被占用时停止，备份保留。宿主可能需重启或重新加载才能反映变化。

`osty skill enable` 依赖系统库提供的原子重命名接口，Linux 需要 `renameat2`，macOS 需要 `renamex_np`。

## 从旧版本升级

- 更新两个原生 Hook 配置或 Pi 扩展，加入输入和结束事件。已有配置也会启用默认本地规则及工具留档。
- 将原有字符串规则移入 `rule` 并设置 `action: block`。
- 如果 Claude Code 原先用 `Stop` 审查助手回复，将它替换为[当前配置](adapters/claude/hooks.json)中的 `MessageDisplay`。

## 本地开发

从仓库根目录以 editable 模式安装 CLI，并将 Pi 扩展链接到全局扩展目录。

```sh
uv tool install --editable .
mkdir -p ~/.pi/agent/extensions
ln -s "$PWD/adapters/pi/osty.ts" ~/.pi/agent/extensions/osty.ts
```

确保 Pi 进程的 `PATH` 包含 `uv tool dir --bin` 显示的目录。Python 源码更新会在下次运行 `osty` 时生效。修改扩展后，在 Pi 中执行 `/reload`。
