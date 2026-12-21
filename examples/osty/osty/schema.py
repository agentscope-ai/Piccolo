import json
import re
from pathlib import Path
from typing import Annotated, ClassVar, Literal

import yaml
from pydantic import (
    AnyHttpUrl,
    BaseModel,
    ConfigDict,
    Field,
    JsonValue,
    SecretStr,
    StringConstraints,
    model_validator,
)

HOME = Path.home() / ".osty"
Kind = Literal["user_prompt", "session_end", "tool_call", "tool_result", "assistant_output"]
Name = Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]+$", max_length=64)]
Text = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1)]
Seconds = Annotated[float, Field(gt=0, allow_inf_nan=False, strict=True)]
Count = Annotated[int, Field(gt=0, strict=True)]
Selector = (
    Literal["first_query", "latest_query", "messages"]
    | dict[Literal["latest_queries", "latest_messages"], Count]
)


def encode(value: object) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"), allow_nan=False)


class Schema(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BlockLint(Schema):
    rule: Text
    action: Literal["block"]
    message: Text | None = None


class WarningLint(Schema):
    rule: Text
    action: Literal["warning"]
    message: Text


Lint = Annotated[BlockLint | WarningLint, Field(discriminator="action")]


class RuleGroup(Schema):
    inputs: list[Selector]
    on_truncation: Literal["review", "block"] = "review"
    lints: dict[Name, Lint] = Field(min_length=1)

    @model_validator(mode="after")
    def unique_inputs(self):
        keys = []
        for selector in self.inputs:
            if isinstance(selector, str):
                keys.append(selector)
            elif len(selector) == 1:
                keys.extend(selector)
            else:
                raise ValueError("each selector must have exactly one key")
        if len(keys) != len(set(keys)):
            raise ValueError("duplicate input selector")
        return self


class PiccoloConfig(Schema):
    url: AnyHttpUrl
    model: Text
    api_key: SecretStr | None = None


Action = Literal["block", "warning", "off"]


class Pattern(Schema):
    target: Literal["text", "tool", "path", "command"]
    pattern: Text
    action: Action = "block"
    message: Text | None = None

    @model_validator(mode="after")
    def valid_pattern(self):
        try:
            re.compile(self.pattern)
        except re.error as error:
            raise ValueError(str(error)) from error
        return self


class LocalRules(Schema):
    secret: Action = "block"
    suspected: Action = "warning"
    risky_command: Action = "warning"
    patterns: dict[Name, Pattern] = Field(default_factory=dict)


class Settings(Schema):
    piccolo: PiccoloConfig | None = None
    local: LocalRules = Field(default_factory=LocalRules)
    skill_rules: dict[Name, Text] = Field(default_factory=dict)
    user_prompt: dict[Name, RuleGroup] = Field(default_factory=dict)
    timeout: Seconds = 10
    audit_inputs: bool = False
    tool_call: dict[Name, RuleGroup] = Field(default_factory=dict)
    tool_result: dict[Name, RuleGroup] = Field(default_factory=dict)
    assistant_output: dict[Name, RuleGroup] = Field(default_factory=dict)

    def groups(self, kind: Kind) -> dict[str, RuleGroup]:
        return {} if kind == "session_end" else getattr(self, kind)

    @model_validator(mode="after")
    def validate_groups(self):
        for kind in ("tool_call", "tool_result", "assistant_output", "user_prompt"):
            groups = self.groups(kind)
            if "local" in groups:
                raise ValueError("local is reserved for local rules")
            if groups and not self.piccolo:
                raise ValueError("semantic rules require piccolo")
        return self

    def needs_history(self, kind: Kind) -> bool:
        return any(group.inputs for group in self.groups(kind).values())


class ConfigLoader(yaml.SafeLoader):
    def construct_mapping(self, node, deep=False):
        self.flatten_mapping(node)
        mapping = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            if key in mapping:
                raise ValueError("duplicate configuration key")
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


def load_settings(path: Path) -> Settings:
    with path.expanduser().open(encoding="utf-8") as source:
        return Settings.model_validate(yaml.load(source, Loader=ConfigLoader))


class Message(Schema):
    role: Literal["user", "assistant", "tool"]
    content: str | list[dict[str, JsonValue]]


class ToolCall(Schema):
    id: Text
    name: Text
    arguments: JsonValue


class Event(Schema):
    kind: ClassVar[Kind]
    source: Text = "standalone"
    session_id: Text
    turn_id: Text | None = None
    messages: list[Message] | None = None

    def subject(self) -> dict:
        return {
            "kind": self.kind,
            **self.model_dump(exclude={"source", "session_id", "turn_id", "messages"}),
        }


class UserPromptEvent(Event):
    kind: ClassVar[Kind] = "user_prompt"
    text: str


class SessionEndEvent(Event):
    kind: ClassVar[Kind] = "session_end"


class ToolCallEvent(Event):
    kind: ClassVar[Kind] = "tool_call"
    tool_call: ToolCall


class ToolResultEvent(Event):
    kind: ClassVar[Kind] = "tool_result"
    tool_call: ToolCall
    response: JsonValue
    is_error: bool | None = None


class AssistantOutputEvent(Event):
    kind: ClassVar[Kind] = "assistant_output"
    message_id: Text
    text: Annotated[str, StringConstraints(min_length=1)]


AuditEvent = UserPromptEvent | SessionEndEvent | ToolCallEvent | ToolResultEvent | AssistantOutputEvent
AUDIT_INPUTS = {
    "user-prompt": UserPromptEvent,
    "session-end": SessionEndEvent,
    "tool-call": ToolCallEvent,
    "tool-result": ToolResultEvent,
    "assistant-output": AssistantOutputEvent,
}
