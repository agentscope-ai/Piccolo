import { spawn } from "node:child_process";
import { randomUUID } from "node:crypto";
import type { ExtensionAPI, ExtensionContext } from "@earendil-works/pi-coding-agent";

const command = "osty";
const configArgs: string[] = []; // Optional: ["--config", "/path/to/config.yaml"]

type Kind = "user_prompt" | "session_end" | "tool_call" | "tool_result" | "assistant_output";
type Settings = {
  events: Record<Kind, { enabled: boolean; history: boolean }>;
};
type Verdict = {
  action: "allow" | "block" | "warning";
  reason: string | null;
  lints: Record<string, Record<string, string>>;
  blocks: Record<string, string>;
  warnings: Record<string, string>;
};
/** Run the Osty CLI and decode its JSON result. */
function invoke<T>(subcommand: string[], input?: unknown): Promise<T> {
  return new Promise((resolve, reject) => {
    const child = spawn(command, [...configArgs, ...subcommand], {
      stdio: ["pipe", "pipe", "inherit"],
    });
    let output = "";
    child.stdout.setEncoding("utf8").on("data", (chunk) => { output += chunk; });
    // Startup and stdin failures can prevent the CLI from producing a result.
    child.stdin.on("error", reject);
    child.on("error", reject);
    // Wait for close so stdout has delivered the entire JSON response.
    child.on("close", (code) => {
      if (code !== 0) {
        reject(new Error("Osty: audit process failed"));
        return;
      }
      try {
        resolve(JSON.parse(output));
      } catch (error) {
        reject(error);
      }
    });
    child.stdin.end(input === undefined ? undefined : JSON.stringify(input));
  });
}

function history(ctx: ExtensionContext, currentCallId?: string) {
  return ctx.sessionManager.getBranch().flatMap((entry) => {
    if (entry.type !== "message") return [];
    const message = entry.message;
    if (message.role !== "user" && message.role !== "assistant" && message.role !== "toolResult") {
      return [];
    }
    let content = message.content;
    if (message.role === "assistant" && currentCallId !== undefined) {
      // Pi may already have recorded this call. Keep sibling calls in history
      // while sending the current one only in the event under review.
      content = message.content.filter(block => block.type !== "toolCall" || block.id !== currentCallId);
      if (!content.length && message.content.length) return [];
    }
    return [{ role: message.role === "toolResult" ? "tool" : message.role, content }];
  });
}

function reason(result: Verdict): string {
  const hasMessages = Object.keys(result.blocks).length > 0;
  // Warning violations never explain a denial. With custom block messages,
  // fill gaps only for blocking violations. Otherwise include missing context
  // in the generic explanation because it can itself cause a denial.
  const rules = Object.entries(result.lints).flatMap(([group, lints]) =>
    Object.entries(lints)
      .filter(([, verdict]) => verdict === "violation" || (!hasMessages && verdict === "insufficient_context"))
      .map(([lint]) => `${group}.${lint}`)
      .filter((lint) => !(lint in result.warnings)),
  );
  if (hasMessages) {
    const messages = rules.map(rule => result.blocks[rule] ?? `Osty: violation (${rule})`);
    return [...new Set(messages)].join("\n\n");
  }
  return `Osty: ${result.reason}${rules.length ? ` (${rules.join(", ")})` : ""}`;
}

/** Gate Pi tool calls, tool results, and finalized assistant messages. */
export default function osty(pi: ExtensionAPI) {
  // Share one CLI lookup across events, including concurrent tool calls.
  // Reset on session and agent starts so the next run picks up config edits.
  let turnId: string | undefined;
  let options: Promise<Settings> | undefined;

  function settings() {
    return options ??= invoke<Settings>(["event-settings"]);
  }

  async function audit(kind: Kind, ctx: ExtensionContext, input: object, currentCallId?: string) {
    try {
      const policy = (await settings()).events[kind];
      if (!policy.enabled) return {};
      const result = await invoke<Verdict>(["audit", kind.replaceAll("_", "-")], {
        source: "pi",
        turn_id: turnId,
        session_id: ctx.sessionManager.getSessionId(),
        messages: policy.history ? history(ctx, currentCallId) : null,
        ...input,
      });
      if (result.action === "block") return { blocked: reason(result) };
      if (result.action === "warning") {
        return { warning: [...new Set(Object.values(result.warnings))].join("\n\n") };
      }
      return {};
    } catch {
      return { blocked: "Osty: audit execution failed" };
    }
  }

  pi.on("before_agent_start", () => { options = undefined; });
  pi.on("session_start", () => { options = undefined; turnId = undefined; });
  pi.on("input", async (event, ctx) => {
    options = undefined;
    const id = randomUUID();
    const { blocked, warning } = await audit("user_prompt", ctx, { text: event.text, turn_id: id });
    if (blocked) {
      ctx.ui.notify(blocked, "error");
      return { action: "handled" };
    }
    if (warning) ctx.ui.notify(warning, "warning");
    // Queued or steering messages do not establish an unambiguous active turn.
    turnId = event.streamingBehavior ? undefined : id;
  });
  pi.on("session_shutdown", async (event, ctx) => {
    if (event.reason !== "reload") await audit("session_end", ctx, {});
  });

  pi.on("tool_call", async (event, ctx) => {
    const { blocked, warning } = await audit("tool_call", ctx, {
      tool_call: { id: event.toolCallId, name: event.toolName, arguments: event.input },
    }, event.toolCallId);
    if (blocked) return { block: true, reason: blocked };
    if (warning) ctx.ui.notify(warning, "warning");
  });

  pi.on("tool_result", async (event, ctx) => {
    const structuredContent = "structuredContent" in event ? event.structuredContent : undefined;
    const { blocked, warning } = await audit("tool_result", ctx, {
      tool_call: { id: event.toolCallId, name: event.toolName, arguments: event.input },
      response: {
        content: event.content,
        details: event.details,
        structured_content: structuredContent,
      },
      is_error: event.isError,
    });
    if (blocked) return { content: [{ type: "text", text: blocked }], details: {}, isError: true };
    if (warning) return {
      content: [...event.content, { type: "text", text: `\n\n${warning}` }],
      structuredContent,
    };
  });

  pi.on("message_end", async (event, ctx) => {
    const message = event.message;
    if (message.role !== "assistant") return;
    const text = message.content.map((block) => block.type === "text" ? block.text : "").join("");
    if (!text.trim()) return;
    // Pi persists the current message after this hook, so history excludes it.
    const { blocked, warning } = await audit("assistant_output", ctx, { message_id: randomUUID(), text });
    if (!blocked && !warning) return;
    return {
      message: blocked ? {
        ...message,
        content: [{ type: "text", text: blocked }],
        // The replacement removes all tool calls, so Pi has no tool work to resume.
        stopReason: message.stopReason === "toolUse" ? "stop" : message.stopReason,
      } : {
        ...message,
        content: [...message.content, { type: "text", text: `\n\n${warning}` }],
      },
    };
  });
}
