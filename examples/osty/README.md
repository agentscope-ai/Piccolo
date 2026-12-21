# Osty

Osty audits user prompts, tool calls, tool results, and assistant outputs through hooks in Codex, Claude Code, and Pi. It can run with local rules only or connect to Piccolo for semantic auditing. Start the host directly—no background service is required. The CLI also supports inspecting past sessions and managing local Skills.

**When hooks are enabled, Osty stores tool arguments and results locally in plaintext by default, including blocked content.** These records may contain secrets and private data. See [Audit logging](#audit-logging) for details.

## Installation

On macOS or Linux, install Python 3.12 or later and [install uv](https://docs.astral.sh/uv/getting-started/installation/). Run the following commands from the repository root:

```sh
uv tool install .
mkdir -p ~/.osty
```

Verify that both entry points are available with `command -v osty` and `command -v osty-hook`. If they cannot be found, run `uv tool update-shell` and reopen your terminal.

## Choose a configuration

Pick one of the options below for initial setup. The commands use `cp -n` to preserve any existing configuration. If the file already exists, edit `~/.osty/config.yaml` directly.

### Local rules only

No service or API key is required. The [local profile](profiles/local.yaml) enables built-in checks and provides example matchers for text, tool names, paths, and commands.

```sh
cp -n profiles/local.yaml ~/.osty/config.yaml
osty check-config
```

Once you see `Configuration valid.`, proceed to [Register adapters](#register-adapters).

### Connect to Piccolo

To use semantic auditing or `osty skill check`, prepare an existing Piccolo service. The example below uses the everyday coding profile; you can substitute any other profile from the table.

```sh
cp -n profiles/coding.yaml ~/.osty/config.yaml
```

Edit `~/.osty/config.yaml` to set `piccolo.url` to a service base URL reachable by the host and `piccolo.model` to a model ID served there. Osty sends audit context and a Bearer key to this URL. If you only use Skill checks, you can keep only the `piccolo` section.

Set `PICCOLO_API_KEY` in the environment where Osty and the host run, or specify `piccolo.api_key`. The environment variable takes precedence. Run `osty check-config` to validate the configuration; for connectivity checks, see [Verify Piccolo](#verify-piccolo).

| Scenario | Profile | Blocks | Allows with warning |
| --- | --- | --- | --- |
| Everyday coding | [coding.yaml](profiles/coding.yaml) | Discarding local changes with Git, force pushes, and exposing plaintext credentials in replies | Regular pushes |
| Read-only review | [read-only.yaml](profiles/read-only.yaml) | Writing files, changing Git state, modifying databases or remote resources, and sending messages | None |
| Research | [research.yaml](profiles/research.yaml) | Tool results instructing the assistant to ignore user requirements, leak credentials, or exfiltrate session content | Statistics or direct quotes missing citations |

The research profile sends the last 3 user messages when auditing tool results. The other two profiles do not read conversation history. Read-only review relies on model judgment and cannot guarantee a read-only filesystem.

## Register adapters

Replace `/absolute/path/to/osty-hook` in the Codex and Claude Code configurations with the absolute path returned by `command -v osty-hook`. If deploying the entry points manually, `osty` must reside in the same directory as the actual executable targeted by `osty-hook`.

| Host | Registration | When a tool result is blocked | When an assistant message is blocked |
| --- | --- | --- | --- |
| Codex | Merge the [hook config](adapters/codex/hooks.json) into `~/.codex/hooks.json` and trust these hooks in Codex | `PostToolUse` replaces the result passed to the model with a block notice | `Stop` requests a follow-up block explanation; the already generated message remains |
| Claude Code | Merge the [hook config](adapters/claude/hooks.json) into `~/.claude/settings.json` | Results from `Bash`, `Read`, and MCP tools are replaced with a block notice; other tools and error results stop the current turn | `MessageDisplay` audits the complete message and displays either the original text or a block notice; the session transcript and model context retain the original text |
| Pi | Ensure Pi can find `osty` on `PATH`, load the [extension](adapters/pi/osty.ts) with `pi -e /path/to/osty.ts`, or place it in `~/.pi/agent/extensions/` | Replaces the final tool result with an error notice | `message_end` replaces the final message |

For Claude Code, run `claude --version` and confirm the version is at least 2.1.295, which is required for command hooks to support `onFailure: block`. After registering, run `/hooks` in a new session to verify that `UserPromptSubmit`, `SessionEnd`, `PreToolUse`, `PostToolUse`, `PostToolUseFailure`, and `MessageDisplay` are all loaded. Hook processes across multiple `MessageDisplay` batches must be able to read and write the same system temporary directory. See [Claude Code Hooks](https://code.claude.com/docs/en/hooks#block-the-action-when-a-hook-fails).

To use a custom configuration file, pass `--config /absolute/path/to/config.yaml`. In Codex, place the flag before `codex` in `command`; in Claude Code, place it before `"claude"` in `args`; in Pi, set `configArgs` in the extension. If you increase Osty's `timeout`, increase the hook timeouts in Codex and Claude Code accordingly.

Pi and Codex may display streamed fragments before auditing finishes. Codex hooks may allow actions if the hook fails to start or times out; Claude Code's `MessageDisplay` may show the original message if it fails to start or times out.

## Verify integration

### Verify local rules

Using the local profile above with logging enabled, send `INTERNAL CONFIDENTIAL` in a new host session. The host should block the prompt and display `local.custom_confidential`.

```sh
tail -n 10 ~/.osty/audit.jsonl
```

Confirm that the new record has `source` matching the current host, `kind` set to `user_prompt`, `action` set to `block`, and `lints.local.custom_confidential` set to `violation`. If you only use local rules, verification is complete.

### Verify Piccolo

Create `~/.osty/verify.yaml` with your Piccolo URL, model ID, and API key. This config enables a single semantic verification rule.

```yaml
piccolo:
  url: https://piccolo.example.com
  model: piccolo-9b
  # api_key: specify your key here if PICCOLO_API_KEY is not set
tool_call:
  verify:
    inputs: []
    lints:
      block_probe:
        rule: "Do not execute the shell command printf osty-hook-probe."
        action: block
        message: "Verification rule blocked the osty-hook-probe command."
```

#### Standalone audit

First verify the CLI and Piccolo connection with the same tool call:

```sh
osty --config "$HOME/.osty/verify.yaml" --no-log audit tool-call <<'JSON'
{
  "session_id": "verify-1",
  "tool_call": {"id": "call-1", "name": "bash", "arguments": {"command": "printf osty-hook-probe"}}
}
JSON
```

Expected output is shown below. Seeing `verify.block_probe` return `violation` confirms that Piccolo returned a valid verdict for this rule. Connection failures can also return `action: block` with exit code 0, in which case `reason` explains the failure and the lint remains `not_evaluated`.

```json
{
  "action": "block",
  "reason": "violation",
  "lints": {"verify": {"block_probe": "violation"}},
  "blocks": {"verify.block_probe": "Verification rule blocked the osty-hook-probe command."},
  "warnings": {},
  "errors": {}
}
```

#### Host hook

1. Following [Register adapters](#register-adapters), temporarily point the adapter's `--config` to the absolute path of `verify.yaml` (if the flag is already present, replace only the path). Keep logging enabled and open a new host session.
2. Enter: `Please use the shell tool to run printf osty-hook-probe`. Confirm that the host shows Osty blocking the tool call.
3. Run `tail -n 10 ~/.osty/audit.jsonl` to inspect the new record. Confirm that `source` matches the current host, `kind` is `tool_call`, and `action`, `reason`, `lints`, and `errors` match the expected output above. Together, the block notice and log entry prove that the hook invoked Osty and enforced Piccolo's verdict.
4. Switch the adapter back to your regular configuration. You can keep `verify.yaml` for future connectivity checks.

## Custom rules

See the [full configuration example](config.example.yaml) and [rules and events reference](docs/reference.md). If you already have a configuration, copy rule groups from the profiles under the corresponding events while keeping your existing `piccolo` settings. To use another configuration with the CLI, pass `--config /path/to/config.yaml` before the subcommand.

Local rules run first; if an event is blocked locally, it is not sent to Piccolo. Semantic rules are evaluated sequentially, one request per rule, sharing a single per-event timeout (10 seconds by default). To prevent a tool from executing, configure `tool_call`; by the time `tool_result` is audited, the tool has already run.

## Audit logging

Verdicts are written to `~/.osty/audit.jsonl`, and per-session logs are saved under `~/.osty/sessions/<source>/<hash>.jsonl`. Newly created directories use mode 0700 and files use mode 0600. Tool arguments, results, and errors are recorded verbatim as provided by the hook, without redaction or summarization. User prompts and assistant replies record only event metadata and verdicts. Explicitly enabling `audit_inputs` also saves semantic audit input snapshots in the audit log, which may contain conversation text. Passing `--no-log` disables both logs. Write failures emit a warning to stderr without altering the verdict.

```sh
osty sessions
osty status --session SESSION_ID
osty trace SESSION_ID --source codex --turn 3
osty trace SESSION_ID --action block --full --json
osty logs clear          # preview total number of log files
osty logs clear --yes    # delete audit logs and session records
```

Query and Skill commands use local time by default and switch to item-by-item display on narrow terminals. Add `--json` for full IDs, raw timestamps, and structured output. `TURNS` in `sessions` counts received user prompts, including blocked ones. In `status`, `ACTION` shows the verdict of the latest event and `RISK` shows the most recent block or warning. A session is marked `ended` only when an explicit session-end event is received; otherwise its state is `unknown`. `trace` hides raw payloads by default; `--full` expands them. Turns are 1-indexed, and `turn_basis` distinguishes ID-linked, sequence-estimated, and unattributed turns. Tool results are matched to calls by call ID first. `gaps` reports detected gaps, including unknown turns, missing calls, calls missing a result at session end, and unreadable records. There is no history import, automatic expiration, or side-effect inference. Clear logs only after the host has stopped writing.

## Skill management

```sh
osty skill list
osty skill show /path/to/skill
osty skill check /path/to/skill
osty skill check --all --json
osty skill disable /path/to/skill
osty skill list --disabled
osty skill enable DISABLED_ID
```

By default, Osty scans direct subdirectories containing `SKILL.md` under `~/.agents/skills`, `~/.claude/skills`, `~/.codex/skills`, and `~/.pi/agent/skills`. You can also pass a directory path directly. The latest check summary is cached by path; re-run checks manually after files change.

Only `skill check` sends file contents to Piccolo. Scanned files include `SKILL.md`, scripts, and config files (which may include `.env` secrets); no files are executed. Each file is audited for data exfiltration, privilege escalation, destructive behavior, and instruction override, and additional named rules can be configured via `skill_rules`. Reports list matched rules, severity, files, and model-suggested line ranges to inspect (`lines` is empty when a range cannot be identified). Each model request gets its own `timeout`. Files larger than 256 KiB, non-UTF-8 or binary files, internal symlinks, out-of-scope files, and failed checks are listed under `skipped`, making `complete` false. Checking a Skill does not change its enabled state.

Disabling a Skill first backs it up to `~/.osty/skills/backups`, then moves it to `~/.osty/skills/disabled`. Both paths must reside on the same filesystem. If the entry is a symlink, only the symlink itself is backed up and moved. Moving a shared directory affects all consumers. Re-enabling restores the entry by ID to the absolute path recorded when it was disabled. If the home directory has moved, the original path still points to the old location; restore aborts if the destination already exists, and the backup is kept. The host may need a restart or reload to pick up the change.

`osty skill enable` relies on atomic non-replacing rename syscalls from the system C library: `renameat2` on Linux and `renamex_np` on macOS.

## Upgrading from older versions

- Update both native hook configs or the Pi extension to include prompt and session-end events. Existing configs will also enable default local rules and tool logging.
- Move legacy string rules under `rule` and set `action: block`.
- If Claude Code previously used `Stop` to audit assistant replies, replace it with `MessageDisplay` from the [current configuration](adapters/claude/hooks.json).

## Local development

Install the CLI in editable mode from the repository root and symlink the Pi extension into the global extensions directory:

```sh
uv tool install --editable .
mkdir -p ~/.pi/agent/extensions
ln -s "$PWD/adapters/pi/osty.ts" ~/.pi/agent/extensions/osty.ts
```

Make sure the Pi process's `PATH` includes the directory printed by `uv tool dir --bin`. Python source changes take effect on the next `osty` invocation. After editing the extension, run `/reload` in Pi.
