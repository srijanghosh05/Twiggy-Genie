"""Thin wrapper around Google's Gen AI SDK (google-genai) for the Genie agent.

- Settings are checked only when the client is used, so the API and MCP server
  run without GEMINI_API / GEMINI_MODEL.
- Automatic function calling is disabled: Genie executes tool calls itself,
  through the same guardrailed domain code as REST and MCP.
- Token usage is returned with every reply so the M6 eval can report cost.
  Thinking tokens are billed as output, so output_tokens includes them.
- The API key is never logged, printed or put in an error message.
"""
from collections.abc import AsyncIterator, Sequence
from dataclasses import dataclass, field
from typing import Any

from google import genai
from google.genai import types

from app.config import get_settings

NOT_CONFIGURED = "Set GEMINI_API / GEMINI_MODEL in backend/.env"


class LLMNotConfigured(RuntimeError):
    pass


@dataclass
class FunctionCall:
    name: str
    args: dict[str, Any]
    id: str | None = None


@dataclass
class Usage:
    input_tokens: int = 0
    output_tokens: int = 0     # visible output + thinking tokens (both billed as output)
    thinking_tokens: int = 0
    total_tokens: int = 0


@dataclass
class LLMReply:
    text: str = ""
    function_calls: list[FunctionCall] = field(default_factory=list)
    usage: Usage = field(default_factory=Usage)
    # The raw model message. Replay it as-is in later requests: thinking models attach
    # thought signatures to function calls that must be sent back unchanged.
    content: types.Content | None = None


def _require_settings() -> tuple[str, str]:
    s = get_settings()
    missing = [name for name, value in (("GEMINI_API", s.gemini_api), ("GEMINI_MODEL", s.gemini_model))
               if not value.strip()]
    if missing:
        raise LLMNotConfigured(f"{NOT_CONFIGURED} (missing: {', '.join(missing)})")
    return s.gemini_api.strip(), s.gemini_model.strip()


def get_client() -> genai.Client:
    api_key, _ = _require_settings()
    return genai.Client(api_key=api_key)


def model_name() -> str:
    return _require_settings()[1]


def _config(tools: Sequence[dict] | None, system: str | None) -> types.GenerateContentConfig:
    """tools: [{"name", "description", "parameters": <JSON schema>}], e.g. MCP input schemas."""
    declarations = [
        types.FunctionDeclaration(
            name=t["name"], description=t.get("description", ""),
            parameters_json_schema=t.get("parameters") or {"type": "object", "properties": {}},
        )
        for t in tools or []
    ]
    return types.GenerateContentConfig(
        system_instruction=system,
        tools=[types.Tool(function_declarations=declarations)] if declarations else None,
        automatic_function_calling=types.AutomaticFunctionCallingConfig(disable=True),
    )


def _usage(meta: types.GenerateContentResponseUsageMetadata | None) -> Usage:
    if meta is None:
        return Usage()
    visible = meta.candidates_token_count or 0
    thinking = meta.thoughts_token_count or 0
    return Usage(
        input_tokens=meta.prompt_token_count or 0,
        output_tokens=visible + thinking,
        thinking_tokens=thinking,
        total_tokens=meta.total_token_count or 0,
    )


def _parts(response: types.GenerateContentResponse) -> list[types.Part]:
    if not response.candidates or not response.candidates[0].content:
        return []
    return list(response.candidates[0].content.parts or [])


def _text(parts: list[types.Part]) -> str:
    # Skip thought summaries; read parts directly to avoid response.text warnings
    # when a reply mixes text and function calls.
    return "".join(p.text for p in parts if p.text and not p.thought)


def _calls(parts: list[types.Part]) -> list[FunctionCall]:
    return [FunctionCall(name=p.function_call.name or "", args=dict(p.function_call.args or {}),
                         id=p.function_call.id)
            for p in parts if p.function_call]


def parse_response(response: types.GenerateContentResponse) -> LLMReply:
    parts = _parts(response)
    content = types.Content(role="model", parts=parts) if parts else None
    return LLMReply(text=_text(parts), function_calls=_calls(parts),
                    usage=_usage(response.usage_metadata), content=content)


async def generate(
    contents: Any, *, tools: Sequence[dict] | None = None, system: str | None = None,
    client: genai.Client | None = None,
) -> LLMReply:
    """One request. `contents` is the SDK's own format (str, Content, or a list of them)."""
    model = model_name()
    client = client or get_client()
    response = await client.aio.models.generate_content(
        model=model, contents=contents, config=_config(tools, system))
    return parse_response(response)


async def stream(
    contents: Any, *, tools: Sequence[dict] | None = None, system: str | None = None,
    client: genai.Client | None = None,
) -> AsyncIterator[str | LLMReply]:
    """Yield text chunks (str) as they arrive, then one final LLMReply with the full
    text, every function call and the token usage."""
    model = model_name()
    client = client or get_client()
    text, calls, usage, all_parts = [], [], Usage(), []
    chunks = await client.aio.models.generate_content_stream(
        model=model, contents=contents, config=_config(tools, system))
    async for chunk in chunks:
        parts = _parts(chunk)
        all_parts.extend(parts)
        piece = _text(parts)
        if piece:
            text.append(piece)
            yield piece
        calls.extend(_calls(parts))
        if chunk.usage_metadata is not None:
            usage = _usage(chunk.usage_metadata)  # cumulative; the last chunk has the totals
    content = types.Content(role="model", parts=all_parts) if all_parts else None
    yield LLMReply(text="".join(text), function_calls=calls, usage=usage, content=content)
