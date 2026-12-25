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


# ---------- retries on transient API errors ----------

from google.genai import errors as genai_errors  # noqa: E402


def api_error(code: int) -> genai_errors.APIError:
    status = {429: "RESOURCE_EXHAUSTED", 500: "INTERNAL", 502: "BAD_GATEWAY", 503: "UNAVAILABLE",
              504: "DEADLINE_EXCEEDED", 400: "INVALID_ARGUMENT", 404: "NOT_FOUND"}[code]
    cls = genai_errors.ServerError if code >= 500 else genai_errors.ClientError
    return cls(code, {"error": {"code": code, "message": "x", "status": status}})


class FlakyModels:
    """Each call takes the next step: an exception raised when the call is made, or a
    list of chunks where an exception item is raised mid-stream."""

    def __init__(self, *steps):
        self.steps, self.calls = list(steps), 0

    async def generate_content(self, **kwargs):
        self.calls += 1
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step
        return step

    async def generate_content_stream(self, **kwargs):
        self.calls += 1
        step = self.steps.pop(0)
        if isinstance(step, Exception):
            raise step

        async def gen():
            for c in step:
                if isinstance(c, Exception):
                    raise c
                yield c
        return gen()


@pytest.fixture
def no_backoff(monkeypatch):
    sleeps = []

    async def fake_sleep(s):
        sleeps.append(s)
    monkeypatch.setattr(gemini, "RETRY_DELAYS", (1.0, 2.0))
    monkeypatch.setattr(gemini.anyio, "sleep", fake_sleep)
    return sleeps


async def collect(gen):
    return [x async for x in gen]


def call_part(name):
    return types.Part(function_call=types.FunctionCall(name=name, args={}))


@pytest.mark.parametrize("code", [429, 500, 502, 503, 504])
async def test_stream_retries_transient_errors_with_backoff(configured, no_backoff, code):
    ok = [response([types.Part(text="Hi")], prompt=10, visible=2, total=12)]
    models = FlakyModels(api_error(code), api_error(code), ok)
    out = await collect(gemini.stream("hi", client=FakeClient(models)))
    assert out[0] == "Hi" and out[-1].text == "Hi"
    assert models.calls == 3 and no_backoff == [1.0, 2.0]


async def test_failed_attempt_tokens_and_parts_are_not_counted(configured, no_backoff):
    # attempt 1 streams a function call (no text) with usage, then dies mid-stream
    first = [response([call_part("view_cart")], prompt=500, visible=50, total=550), api_error(503)]
    second = [response([call_part("get_profile")], prompt=100, visible=7, total=107)]
    out = await collect(gemini.stream("hi", client=FakeClient(FlakyModels(first, second))))
    reply = out[-1]
    assert [c.name for c in reply.function_calls] == ["get_profile"]
    assert len(reply.content.parts) == 1
    assert (reply.usage.input_tokens, reply.usage.output_tokens) == (100, 7)


async def test_no_retry_after_text_was_streamed(configured, no_backoff):
    models = FlakyModels([response([types.Part(text="Hel")]), api_error(503)],
                         [response([types.Part(text="never")])])
    got = []
    with pytest.raises(gemini.LLMUnavailable):
        async for x in gemini.stream("hi", client=FakeClient(models)):
            got.append(x)
    assert got == ["Hel"] and models.calls == 1 and no_backoff == []


async def test_gives_up_after_three_tries(configured, no_backoff):
    models = FlakyModels(api_error(503), api_error(503), api_error(503), [])
    with pytest.raises(gemini.LLMUnavailable, match="503"):
        await collect(gemini.stream("hi", client=FakeClient(models)))
    assert models.calls == 3 and no_backoff == [1.0, 2.0]


async def test_other_api_errors_are_not_retried(configured, no_backoff):
    models = FlakyModels(api_error(400), [])
    with pytest.raises(genai_errors.ClientError):
        await collect(gemini.stream("hi", client=FakeClient(models)))
    assert models.calls == 1 and no_backoff == []


async def test_generate_retries_too(configured, no_backoff):
    ok = response([types.Part(text="Hi")], prompt=3, visible=1, total=4)
    models = FlakyModels(api_error(429), ok)
    reply = await gemini.generate("hi", client=FakeClient(models))
    assert reply.text == "Hi" and reply.usage.input_tokens == 3 and models.calls == 2
    with pytest.raises(gemini.LLMUnavailable):
        await gemini.generate("hi", client=FakeClient(FlakyModels(*[api_error(500)] * 3)))


# ---------- network errors (connect failures, timeouts, dropped connections) ----------

import httpx  # noqa: E402
import httpx2  # noqa: E402

REQ = httpx.Request("POST", "https://generativelanguage.example/v1")
NETWORK_ERRORS = [
    httpx.ConnectError("connection refused", request=REQ),
    httpx.ReadTimeout("timed out", request=REQ),
    httpx.RemoteProtocolError("peer closed connection", request=REQ),
    httpx2.ConnectError("connection refused"),
    httpx2.ReadTimeout("timed out"),
]


@pytest.mark.parametrize("err", NETWORK_ERRORS, ids=lambda e: f"{type(e).__module__}.{type(e).__name__}")
async def test_stream_retries_network_errors(configured, no_backoff, err):
    ok = [response([types.Part(text="Hi")], prompt=5, visible=1, total=6)]
    models = FlakyModels(err, ok)
    out = await collect(gemini.stream("hi", client=FakeClient(models)))
    assert out[-1].text == "Hi" and models.calls == 2 and no_backoff == [1.0]


async def test_network_error_mid_stream_before_text_is_retried(configured, no_backoff):
    first = [response([call_part("view_cart")], prompt=500, visible=50, total=550), NETWORK_ERRORS[1]]
    second = [response([types.Part(text="Hi")], prompt=10, visible=1, total=11)]
    out = await collect(gemini.stream("hi", client=FakeClient(FlakyModels(first, second))))
    assert out[-1].text == "Hi" and out[-1].usage.input_tokens == 10   # failed attempt not counted


async def test_network_error_after_text_is_not_retried(configured, no_backoff):
    models = FlakyModels([response([types.Part(text="Hel")]), NETWORK_ERRORS[2]],
                         [response([types.Part(text="never")])])
    got = []
    with pytest.raises(gemini.LLMUnavailable, match="unreachable"):
        async for x in gemini.stream("hi", client=FakeClient(models)):
            got.append(x)
    assert got == ["Hel"] and models.calls == 1 and no_backoff == []


async def test_gives_up_after_three_network_errors(configured, no_backoff):
    models = FlakyModels(*NETWORK_ERRORS[:3], [])
    with pytest.raises(gemini.LLMUnavailable, match=r"unreachable \(RemoteProtocolError\)"):
        await collect(gemini.stream("hi", client=FakeClient(models)))
    assert models.calls == 3 and no_backoff == [1.0, 2.0]


async def test_generate_retries_network_errors_and_502_504(configured, no_backoff):
    ok = response([types.Part(text="Hi")], prompt=3, visible=1, total=4)
    models = FlakyModels(NETWORK_ERRORS[0], api_error(504), ok)
    assert (await gemini.generate("hi", client=FakeClient(models))).text == "Hi"
    assert models.calls == 3
    with pytest.raises(gemini.LLMUnavailable, match="502"):
        await gemini.generate("hi", client=FakeClient(FlakyModels(*[api_error(502)] * 3)))


@pytest.mark.parametrize("err", [api_error(404), ValueError("bad response"), httpx.InvalidURL("bad url")],
                         ids=["404", "ValueError", "InvalidURL"])
async def test_non_transient_errors_are_not_retried(configured, no_backoff, err):
    models = FlakyModels(err, [])
    with pytest.raises(type(err)):
        await collect(gemini.stream("hi", client=FakeClient(models)))
    assert models.calls == 1 and no_backoff == []


async def test_unreachable_message_never_contains_the_key(configured, no_backoff):
    models = FlakyModels(*[httpx.ConnectError(f"refused key={FAKE_KEY}", request=REQ)] * 3)
    with pytest.raises(gemini.LLMUnavailable) as e:
        await collect(gemini.stream("hi", client=FakeClient(models)))
    assert FAKE_KEY not in str(e.value)
