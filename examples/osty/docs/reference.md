# 审查接口参考

## 配置规则

### 本地规则

配置文件只写 `{}` 即启用内置检查。`local.secret` 默认拦截私钥头及部分明确格式的令牌，`local.suspected` 对疑似凭据告警，`local.risky_command` 对递归删除、Git 强制推送或硬重置等告警。动作可设为 `block`、`warning` 或 `"off"`。`local` 为保留的规则组名。

`local.patterns` 下每条规则填写 `target`、Python 正则 `pattern`、可选的 `message` 和 `action`（默认拦截）。`text` 匹配当前输入、回复、工具参数或结果的字符串，`tool` 匹配工具名，`path` 匹配 `path`、`file_path`、`filePath`、`paths`、`cwd`、`workdir` 字段，`command` 匹配 `command`、`cmd`、`script`、`argv` 以及字符串参数。后三类只在调用前检查。路径按原始字符串匹配，不解析 shell、符号链接或间接访问。格式检测可能误报或漏报。

本地拦截后本次事件不会发给 Piccolo。其余事件按配置发送原文，包括所选历史。没有语义规则时无需服务或 Key。

### Piccolo 规则

`user_prompt`、`tool_call`、`tool_result` 和 `assistant_output` 下可以各定义多个具名规则组。每组的 `inputs` 为组内所有断言选择同一份上下文，`lints` 给每条断言一个 ID。用 `osty schema` 输出配置的 JSON Schema。

每条 lint 配置 `rule` 和 `action`。`block` 拦截并显示可选的 `message`，未配置时显示拦截原因和规则 ID。`warning` 放行并显示必填的 `message`。多条消息按规则顺序显示，用空行分隔。配置见[示例](../config.example.yaml)。

Osty 按配置顺序逐组、逐条审查。每次请求只发送一条规则，组内共享相同的事件和上下文。首次明确命中 `block` 规则后停止，剩余规则标为 `not_evaluated`，宿主只显示拦截消息。所有请求共用事件的 `timeout`，默认 10 秒。规则越多，串行请求越容易耗尽时限。

| 选择器 | 送给模型的值 |
| --- | --- |
| `first_query` | 会话第一条用户消息的内容 |
| `latest_query` | 最近一条用户消息的内容 |
| `latest_queries: N` | 最近 N 条用户消息的内容，按时间顺序 |
| `messages` | 审查事件之前的会话消息 |
| `latest_messages: N` | 审查事件之前的最近 N 条消息，按时间顺序 |

`latest_messages` 和 `latest_queries` 会在请求的 `state.omitted` 中分别记录窗口省略的消息数和用户消息数。默认 `on_truncation: review` 继续审查。若规则依赖窗口外可能存在的授权或撤销记录，可在规则组中与 `inputs` 同级设置 `on_truncation: block`。任一窗口省略了内容，该组就跳过模型请求并记录 `history_truncated`，本次事件会被拦截。该设置也适用于只有 warning 的组。

计数仅涵盖宿主传入的历史，无法识别宿主先前的删减。`first_query`、`latest_query` 和 `messages` 不触发窗口检查。需要强制授权的操作仍应由宿主检查权限。

设置 `inputs: []` 可省略会话历史。工具审查始终附上本次工具调用，工具结果审查再附上结果，输出审查附上已完成的助手消息全文。Osty 保留宿主 提供的事件内容，Piccolo 拒绝过长输入时记录错误。

Codex 和 Claude Code 的历史选择器读取由宿主生成、通过 Hook 传入的会话文件。启用了历史选择器时，Hook 进程需要能读取该文件。路径缺失或文件读取失败时，对应规则组会记录 `history_unavailable`，按该组规则动作处理。

## 事件与日志

Codex 和 Claude Code 通过 `osty-hook` 转换原生 Hook 事件，Pi 扩展自行转换。各适配器通过 stdin 给对应的 `osty audit` 子命令传入一个 JSON 对象。所有事件均要求 `session_id`，可带 `source`、`turn_id` 和 `messages`。缺少 `messages` 表示历史不可用，空列表表示历史可读且为空。

| 命令 | 场景必填字段 |
| --- | --- |
| `osty audit user-prompt` | `text` |
| `osty audit session-end` | 无额外字段 |
| `osty audit tool-call` | `tool_call`，内含 `id`、`name`、`arguments` |
| `osty audit tool-result` | `tool_call`、`response`。可附带布尔值 `is_error` |
| `osty audit assistant-output` | `message_id`、`text`，其中 `text` 是已完成的消息全文 |

用 `osty schema tool-call`、`osty schema tool-result` 或 `osty schema assistant-output` 查看对应的输入 JSON Schema。

审查返回 `action`（`allow`、`block` 或 `warning`）、`reason`、按规则组索引的 `lints` 和分组错误 `errors`。`blocks` 和 `warnings` 以 `规则组.规则 ID` 为键，分别记录拦截消息和警告消息。模型返回 `insufficient_context` 时，`block` 规则拦截，`warning` 规则只提示上下文不足并附规则 ID。审查服务异常、超时或历史读取失败按对应规则动作处理。显式的 `on_truncation: block` 仍然拦截。拦截裁决的 CLI 退出码为 0。

Pi 在 `tool_call` 审查前从历史中移除同 ID 的当前调用，保留其余内容。相同提示只显示一次。要阻止工具副作用，须在 `tool_call` 审查，`tool_result` 只能替换执行结果。`assistant_output` 在 `message_end` 处理，无法阻止此前已发出的流式正文。

默认日志为 `~/.osty/audit.jsonl`。`config_sha256` 为排除 API 密钥后的配置摘要，`model` 为配置的模型名，`elapsed_ms` 按规则记录审查耗时，`omitted` 按组记录窗口省略量。

## 宿主事件

Pi 和 Codex 的流式片段可能在裁决前显示。Claude Code 在 `MessageDisplay` Hook 启动失败或超时时可能显示原文。

Claude Code 和 Pi 将助手输出的警告追加在消息末尾。Codex 在 `Stop` Hook 中显示系统警告。工具调用的警告由宿主显示为通知。工具结果的警告在 Pi 中追加到结果末尾，在 Codex 和 Claude Code 中显示为系统警告。

工具审查覆盖各 宿主 实际上报的调用。Codex 原生 Hook 启动失败或被宿主直接超时时，宿主仍可能放行。

### 输入与会话结束

| 宿主 | 输入 | 结束 | 轮次 |
|---|---|---|---|
| Codex | UserPromptSubmit | SessionEnd | turn_id |
| Claude Code | UserPromptSubmit | SessionEnd | 按事件顺序 |
| Pi | input | session_shutdown（排除 reload） | 扩展生成 ID |

Codex 和 Claude Code 的输入 Hook 返回拦截裁决，Pi 拦截时将输入标为已处理。Pi 的扩展命令可能跳过输入事件，文本检查发生在模板展开前，不检查附件。这里只能检查宿主实际提供的内容，无法覆盖完整模型请求。`Stop` 和助手输出均不表示会话结束。旧版宿主缺失 Hook、进程异常退出、并发输入都可能导致记录不完整。

适配器参考 [Codex Hooks](https://learn.chatgpt.com/docs/hooks)、[Claude Code Hooks](https://code.claude.com/docs/en/hooks) 和 [Pi 扩展事件](https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/extensions.md#events)。
