"""app.llm.gemini with the SDK mocked: no network, no real key. Responses are real
google-genai types, so parsing is tested against the SDK's own classes."""
import pytest
from fastapi.testclient import TestClient
from google.genai import types

from app.llm import gemini

pytestmark = pytest.mark.anyio

FAKE_KEY = "fake-key-do-not-leak-123"


@pytest.fixture
def anyio_backend():
    return "asyncio"


@pytest.fixture
def configured(settings_env):
    return settings_env(GEMINI_API=FAKE_KEY, GEMINI_MODEL="some-model")


def response(parts, *, prompt=0, visible=0, thoughts=0, total=0) -> types.GenerateContentResponse:
    return types.GenerateContentResponse(
        candidates=[types.Candidate(content=types.Content(role="model", parts=parts))],
        usage_metadata=types.GenerateContentResponseUsageMetadata(
            prompt_token_count=prompt, candidates_token_count=visible,
            thoughts_token_count=thoughts, total_token_count=total),
    )


class FakeModels:
    def __init__(self, reply=None, chunks=()):
        self.reply, self.chunks, self.calls = reply, list(chunks), []

    async def generate_content(self, **kwargs):
        self.calls.append(kwargs)
        return self.reply

    async def generate_content_stream(self, **kwargs):
        self.calls.append(kwargs)

        async def gen():
            for c in self.chunks:
                yield c
        return gen()


class FakeClient:
    def __init__(self, models: FakeModels):
        self.aio = type("Aio", (), {"models": models})()


# ---------- not configured ----------

@pytest.mark.parametrize("env,missing", [
    ({"GEMINI_API": "", "GEMINI_MODEL": ""}, "GEMINI_API, GEMINI_MODEL"),
    ({"GEMINI_API": "", "GEMINI_MODEL": "some-model"}, "GEMINI_API"),
    ({"GEMINI_API": FAKE_KEY, "GEMINI_MODEL": "  "}, "GEMINI_MODEL"),
])
async def test_missing_settings_give_a_clear_error(settings_env, env, missing):
    settings_env(**env)
    with pytest.raises(gemini.LLMNotConfigured) as e:
        gemini.get_client()
    assert "Set GEMINI_API / GEMINI_MODEL in backend/.env" in str(e.value)
    assert f"missing: {missing}" in str(e.value)
    assert FAKE_KEY not in str(e.value)  # never echo the key
    with pytest.raises(gemini.LLMNotConfigured):
        await gemini.generate("hi", client=FakeClient(FakeModels()))


def test_app_starts_without_gemini_settings(test_db, settings_env):
    from app.main import create_app

    settings_env(GEMINI_API="", GEMINI_MODEL="")
    with TestClient(create_app()) as c:
        assert c.get("/health").json() == {"status": "ok"}


def test_get_client_passes_key_without_network(configured, monkeypatch):
    seen = {}

    class RecordingClient:
        def __init__(self, **kwargs):
            seen.update(kwargs)

    monkeypatch.setattr(gemini.genai, "Client", RecordingClient)
    assert isinstance(gemini.get_client(), RecordingClient)
    assert seen == {"api_key": FAKE_KEY}


# ---------- generate ----------

async def test_generate_parses_text_function_calls_and_usage(configured):
    reply = response([
        types.Part(text="hidden reasoning", thought=True),
        types.Part(text="Let me check your cart."),
        types.Part(function_call=types.FunctionCall(id="call-1", name="add_to_cart",
                                                    args={"dish_id": "D0001", "qty": 2})),
    ], prompt=120, visible=15, thoughts=40, total=175)
    models = FakeModels(reply=reply)

    out = await gemini.generate("add two dosas", client=FakeClient(models))

    assert out.text == "Let me check your cart."  # thought parts excluded
    assert out.function_calls == [gemini.FunctionCall(name="add_to_cart",
                                                      args={"dish_id": "D0001", "qty": 2}, id="call-1")]
    assert out.usage == gemini.Usage(input_tokens=120, output_tokens=55, thinking_tokens=40, total_tokens=175)
    assert out.content.role == "model" and len(out.content.parts) == 3  # raw, for replay


async def test_generate_sends_model_tools_system_and_disables_auto_calls(configured):
    models = FakeModels(reply=response([types.Part(text="hi")]))
    tools = [{"name": "view_cart", "description": "Show the cart",
              "parameters": {"type": "object", "properties": {}}},
             {"name": "get_menu", "description": "A menu",
              "parameters": {"type": "object", "properties": {"restaurant_id": {"type": "string"}},
                             "required": ["restaurant_id"]}}]

    await gemini.generate("hello", tools=tools, system="You are Genie.", client=FakeClient(models))

    call = models.calls[0]
    assert call["model"] == "some-model" and call["contents"] == "hello"
    cfg: types.GenerateContentConfig = call["config"]
    assert cfg.system_instruction == "You are Genie."
    assert cfg.automatic_function_calling.disable is True
    decls = cfg.tools[0].function_declarations
    assert [d.name for d in decls] == ["view_cart", "get_menu"]
    assert decls[1].parameters_json_schema["required"] == ["restaurant_id"]


async def test_generate_without_tools_and_empty_response(configured):
    models = FakeModels(reply=types.GenerateContentResponse(candidates=[]))
    out = await gemini.generate("hi", client=FakeClient(models))
    assert out == gemini.LLMReply()
    assert out.content is None
    assert models.calls[0]["config"].tools is None


# ---------- stream ----------

async def test_stream_yields_chunks_then_final_reply(configured):
    chunks = [
        response([types.Part(text="Hel")]),
        response([types.Part(text="lo! ")]),
        response([types.Part(function_call=types.FunctionCall(name="view_cart", args={}))],
                 prompt=50, visible=8, thoughts=2, total=60),
    ]
    models = FakeModels(chunks=chunks)

    events = [e async for e in gemini.stream("hi", client=FakeClient(models))]

    assert events[:2] == ["Hel", "lo! "]
    final = events[-1]
    assert isinstance(final, gemini.LLMReply) and len(events) == 3
    assert final.text == "Hello! "
    assert final.function_calls == [gemini.FunctionCall(name="view_cart", args={})]
    assert final.usage == gemini.Usage(input_tokens=50, output_tokens=10, thinking_tokens=2, total_tokens=60)
    assert [p.text or p.function_call.name for p in final.content.parts] == ["Hel", "lo! ", "view_cart"]
    assert models.calls[0]["config"].automatic_function_calling.disable is True


async def test_stream_not_configured(settings_env):
    settings_env(GEMINI_API="", GEMINI_MODEL="")
    with pytest.raises(gemini.LLMNotConfigured):
        async for _ in gemini.stream("hi", client=FakeClient(FakeModels())):
            pass
