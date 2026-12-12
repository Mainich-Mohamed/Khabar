import re
import json
from datetime import datetime, timezone

import httpx
import pytest

from app import llm
from app.llm import (ARABIC_RULES, REWRITE_BATCH, Curiosity, GeminiClient, LLMError, OpenAICompatClient,
                     QuotaExhausted, Story, Summarizer, Usage, _retry_delay, _to_gemini_schema, format_articles,
                     format_candidates, format_for_rewrite, format_previous, make_summarizer, parse_json_text,
                     parse_rewrite, parse_stories)


# --------------------------------------------------------------------------- format_articles
def test_format_articles_numbers_from_one_and_prefers_lead(article):
    arts = [article(10, source="BBC", lead="Lead text", summary="rss"),
            article(11, source="DW", summary="RSS snippet"),
            article(12, summary="")]
    out = format_articles(arts)
    assert "[1] Source: BBC" in out and "Text: Lead text" in out
    assert "[2] Source: DW" in out and "Text: RSS snippet" in out
    assert "[3]" in out and "(headline only)" in out
    assert "[0]" not in out


def test_format_articles_truncates_body(article):
    out = format_articles([article(1, lead="x" * 50)], lead_chars=10)
    assert out.endswith("Text: " + "x" * 10)


# --------------------------------------------------------------------------- parse_json_text
@pytest.mark.parametrize("text", [
    '{"stories": []}',
    '```json\n{"stories": []}\n```',
    '<think>let me {think}</think>\n{"stories": []}',
    'Sure! Here you go: {"stories": []} Hope it helps.',
])
def test_parse_json_text_tolerates_wrappers(text):
    assert parse_json_text(text) == {"stories": []}


@pytest.mark.parametrize("text", ["", None, "no json", "{broken", '{"a": }'])
def test_parse_json_text_errors(text):
    with pytest.raises(LLMError):
        parse_json_text(text)


# --------------------------------------------------------------------------- parse_stories
@pytest.fixture
def arts(article):
    return [article(101, source="BBC"), article(102, source="DW"), article(103, source="BBC")]


def test_parse_stories_maps_numbers_to_real_urls(arts):
    raw = [{"title": "T", "summary": "S", "article_ids": [1, 2, 3]}]
    [st] = parse_stories(raw, arts, 5)
    assert st.article_ids == [101, 102, 103]
    # one link per outlet: the second BBC article is not repeated
    assert st.sources == [{"name": "BBC", "url": "https://example.com/101"},
                          {"name": "DW", "url": "https://example.com/102"}]
    assert st.single_source is False


def test_parse_stories_single_source_flag(arts):
    [st] = parse_stories([{"title": "T", "summary": "S", "article_ids": [1, 3]}], arts, 5)
    assert st.single_source is True
    assert st.article_ids == [101, 103]


def test_parse_stories_drops_invalid_ids(arts):
    raw = [{"title": "T", "summary": "S", "article_ids": [0, 4, -1, True, 2.0, "x", " 2 ", 2, None]}]
    [st] = parse_stories(raw, arts, 5)
    assert st.article_ids == [102]          # "2" accepted once, everything else dropped


@pytest.mark.parametrize("raw", [
    {"title": "", "summary": "S", "article_ids": [1]},
    {"title": "T", "summary": "  ", "article_ids": [1]},
    {"title": "T", "summary": "S", "article_ids": []},
    {"title": "T", "summary": "S", "article_ids": [9]},   # hallucinated article number
    {"title": "T", "summary": "S"},
    "not a dict",
])
def test_parse_stories_drops_ungrounded(arts, raw):
    assert parse_stories([raw], arts, 5) == []


def test_parse_stories_non_list_input(arts):
    assert parse_stories(None, arts, 5) == []
    assert parse_stories({"title": "T"}, arts, 5) == []


def test_parse_stories_caps_and_keeps_order(arts):
    raw = [{"title": f"T{i}", "summary": "S", "article_ids": [1]} for i in range(5)]
    stories = parse_stories(raw, arts, 2)
    assert [s.title for s in stories] == ["T0", "T1"]


def test_parse_stories_strips_whitespace(arts):
    [st] = parse_stories([{"title": "  T ", "summary": " S\n", "article_ids": [1]}], arts, 5)
    assert (st.title, st.summary) == ("T", "S")
    assert st.to_dict()["title"] == "T"


# --------------------------------------------------------------------------- update detection
PREVIOUS = [{"title": "Ceasefire agreed", "summary": "Both sides agreed."},
            {"title": "Rates held", "summary": None}]


def test_format_previous_numbers_from_p1_and_skips_missing_summary():
    assert format_previous(PREVIOUS) == "P1. Ceasefire agreed | Both sides agreed.\nP2. Rates held"


def test_parse_stories_update_and_repeat_point_at_previous(arts):
    raw = [{"title": "Ceasefire broken", "summary": "S", "article_ids": [1], "status": "update", "previous": 1},
           {"title": "Rates still held", "summary": "S", "article_ids": [2], "status": "repeat", "previous": "2"}]
    up, rep = parse_stories(raw, arts, 5, PREVIOUS)
    assert (up.status, up.previous_title) == ("update", "Ceasefire agreed")
    assert (rep.status, rep.previous_title) == ("repeat", "Rates held")
    assert up.to_dict()["previous_title"] == "Ceasefire agreed"


@pytest.mark.parametrize("status,previous", [
    ("repeat", None), ("repeat", 0), ("repeat", 3), ("repeat", True), ("repeat", "x"),   # no real previous
    ("update", None), ("bogus", 1), ("", 1), ("new", 1),
])
def test_parse_stories_doubtful_cases_are_kept_as_new(arts, status, previous):
    raw = [{"title": "T", "summary": "S", "article_ids": [1], "status": status, "previous": previous}]
    [st] = parse_stories(raw, arts, 5, PREVIOUS)
    assert (st.status, st.previous_title) == ("new", None)


def test_parse_stories_without_history_everything_is_new(arts):
    raw = [{"title": "T", "summary": "S", "article_ids": [1], "status": "repeat", "previous": 1}]
    [st] = parse_stories(raw, arts, 5)
    assert st.status == "new"


def test_parse_stories_repeats_do_not_count_toward_cap(arts):
    raw = [{"title": f"R{i}", "summary": "S", "article_ids": [1], "status": "repeat", "previous": 1}
           for i in range(3)] + [{"title": "N", "summary": "S", "article_ids": [2], "status": "new"}]
    stories = parse_stories(raw, arts, 1, PREVIOUS)
    assert [s.title for s in stories] == ["R0", "R1", "R2", "N"]


# --------------------------------------------------------------------------- schema / retry helpers
def test_to_gemini_schema_uppercases_nested_types():
    out = _to_gemini_schema(llm.STORIES_SCHEMA)
    assert out["type"] == "OBJECT"
    story = out["properties"]["stories"]["items"]
    assert out["properties"]["stories"]["type"] == "ARRAY"
    assert story["properties"]["article_ids"]["items"]["type"] == "INTEGER"
    assert story["required"] == ["title", "summary", "article_ids", "status"]
    assert story["properties"]["status"] == {
        "type": "STRING", "enum": ["new", "update", "repeat"],
        "description": "new, update or repeat, compared with previously sent stories."}
    assert llm.STORIES_SCHEMA["type"] == "object"     # original left untouched


def test_retry_delay():
    body = {"error": {"details": [
        {"@type": "type.googleapis.com/google.rpc.QuotaFailure"},
        {"@type": "type.googleapis.com/google.rpc.RetryInfo", "retryDelay": "37s"},
    ]}}
    assert _retry_delay(body) == 37.0
    assert _retry_delay({}) is None
    assert _retry_delay({"error": {"details": None}}) is None
    bad = {"error": {"details": [{"@type": "x.RetryInfo", "retryDelay": "soon"}]}}
    assert _retry_delay(bad) is None


# --------------------------------------------------------------------------- GeminiClient
def ok_response(payload: dict, finish="STOP", thought: str | None = None) -> httpx.Response:
    parts = [{"text": thought, "thought": True}] if thought else []
    parts.append({"text": json.dumps(payload)})
    return httpx.Response(200, json={
        "candidates": [{"content": {"parts": parts}, "finishReason": finish}],
        "usageMetadata": {"promptTokenCount": 100, "candidatesTokenCount": 20, "thoughtsTokenCount": 5},
    })


def gemini(mock_client, handler) -> GeminiClient:
    return GeminiClient("secret", "gemini-test", client=mock_client(handler))


def test_gemini_requires_key():
    with pytest.raises(LLMError, match="GEMINI_API_KEY"):
        GeminiClient("", "m")


def test_gemini_success_sends_expected_request(mock_client):
    seen = {}

    def handler(req):
        seen["url"], seen["key"], seen["body"] = str(req.url), req.headers["x-goog-api-key"], json.loads(req.content)
        return ok_response({"stories": []}, thought="internal reasoning {not json}")

    data, usage = gemini(mock_client, handler).generate("SYS", "PROMPT")
    assert data == {"stories": []}
    assert (usage.input_tokens, usage.output_tokens) == (100, 25)   # thinking tokens counted as output
    assert seen["url"].endswith("/models/gemini-test:generateContent")
    assert seen["key"] == "secret"
    assert seen["body"]["systemInstruction"]["parts"][0]["text"] == "SYS"
    assert seen["body"]["contents"][0]["parts"][0]["text"] == "PROMPT"
    assert seen["body"]["generationConfig"]["responseSchema"]["type"] == "OBJECT"
    assert seen["body"]["generationConfig"]["responseMimeType"] == "application/json"
    assert seen["body"]["generationConfig"]["temperature"] == 0.2


def test_gemini_daily_quota_raises_immediately(mock_client):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(429, json={"error": {"message": "Quota exceeded: GenerateRequestsPerDay"}})

    with pytest.raises(QuotaExhausted):
        gemini(mock_client, handler).generate("s", "p")
    assert len(calls) == 1


def test_gemini_per_minute_limit_retries(mock_client):
    calls = []

    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, json={"error": {"message": "per minute",
                                                       "details": [{"@type": "x.RetryInfo", "retryDelay": "3s"}]}})
        return ok_response({"stories": []})

    data, _ = gemini(mock_client, handler).generate("s", "p")
    assert data == {"stories": []} and len(calls) == 2


def test_gemini_per_minute_limit_gives_up_after_3(mock_client):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(429, json={"error": {"message": "slow down"}})

    with pytest.raises(LLMError, match="429") as exc:
        gemini(mock_client, handler).generate("s", "p")
    assert not isinstance(exc.value, QuotaExhausted)
    assert len(calls) == 3


def test_gemini_server_error_retries(mock_client):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(503, text="unavailable") if len(calls) < 3 else ok_response({"stories": []})

    gemini(mock_client, handler).generate("s", "p")
    assert len(calls) == 3


def test_gemini_transport_error_retries_then_fails(mock_client):
    def handler(req):
        raise httpx.ConnectError("offline")

    with pytest.raises(LLMError, match="unreachable"):
        gemini(mock_client, handler).generate("s", "p")


@pytest.mark.parametrize("status, body, hint", [
    (404, {"error": {"message": "models/x is not found"}}, "check GEMINI_MODEL"),
    (400, {"error": {"message": "API key not valid"}}, "check GEMINI_API_KEY"),
    (403, {"error": {"message": "permission denied"}}, "check GEMINI_API_KEY"),
])
def test_gemini_config_errors_have_hints(mock_client, status, body, hint):
    with pytest.raises(LLMError, match=hint):
        gemini(mock_client, lambda req: httpx.Response(status, json=body)).generate("s", "p")


def test_gemini_non_json_error_body(mock_client):
    with pytest.raises(LLMError, match="HTTP 400: plain text"):
        gemini(mock_client, lambda req: httpx.Response(400, text="plain text")).generate("s", "p")


def test_gemini_max_tokens(mock_client):
    with pytest.raises(LLMError, match="MAX_TOKENS"):
        gemini(mock_client, lambda req: ok_response({"stories": []}, finish="MAX_TOKENS")).generate("s", "p")


def test_gemini_blocked_prompt(mock_client):
    resp = httpx.Response(200, json={"promptFeedback": {"blockReason": "SAFETY"}})
    with pytest.raises(LLMError, match="SAFETY"):
        gemini(mock_client, lambda req: resp).generate("s", "p")


def test_gemini_no_candidates(mock_client):
    with pytest.raises(LLMError, match="no candidates"):
        gemini(mock_client, lambda req: httpx.Response(200, json={"candidates": []})).generate("s", "p")


# --------------------------------------------------------------------------- OpenAICompatClient
def chat_response(payload: dict, finish="stop") -> httpx.Response:
    return httpx.Response(200, json={
        "choices": [{"message": {"content": json.dumps(payload)}, "finish_reason": finish}],
        "usage": {"prompt_tokens": 100, "completion_tokens": 30},
    })


def groq(mock_client, handler) -> OpenAICompatClient:
    return OpenAICompatClient("https://api.groq.com/openai/v1/", "secret", "gpt-test", client=mock_client(handler))


def test_compat_requires_key():
    with pytest.raises(LLMError, match="WEEKLY_API_KEY"):
        OpenAICompatClient("https://api.groq.com/openai/v1", "", "m")


def test_compat_success_sends_expected_request(mock_client):
    seen = {}

    def handler(req):
        seen["url"], seen["auth"], seen["body"] = str(req.url), req.headers["authorization"], json.loads(req.content)
        return chat_response({"intro": "x", "subject": "y"})

    client = groq(mock_client, handler)
    data, usage = client.generate("SYS", "PROMPT", schema=llm.OVERVIEW_SCHEMA, temperature=0.4)
    assert data == {"intro": "x", "subject": "y"}
    assert (usage.input_tokens, usage.output_tokens) == (100, 30)
    assert client.name == "api.groq.com"
    assert seen["url"] == "https://api.groq.com/openai/v1/chat/completions"
    assert seen["auth"] == "Bearer secret"
    body = seen["body"]
    assert body["model"] == "gpt-test" and body["temperature"] == 0.4 and body["max_completion_tokens"] == 3000
    assert body["messages"] == [{"role": "system", "content": "SYS"}, {"role": "user", "content": "PROMPT"}]
    fmt = body["response_format"]
    assert fmt["type"] == "json_schema" and fmt["json_schema"]["strict"] is True
    assert fmt["json_schema"]["schema"]["additionalProperties"] is False


def test_strict_schema_closes_every_object_and_keeps_the_original():
    schema = {"type": "object", "required": ["a"], "properties": {
        "a": {"type": "array", "items": {"type": "object", "required": ["b"],
                                         "properties": {"b": {"type": "string"}}}}}}
    out = llm._strict_schema(schema)
    assert out["additionalProperties"] is False
    assert out["properties"]["a"]["items"]["additionalProperties"] is False
    assert "additionalProperties" not in schema                     # Gemini still gets the plain schema


def test_compat_short_rate_limit_waits_and_retries(mock_client, monkeypatch):
    calls, slept = [], []
    monkeypatch.setattr(llm.time, "sleep", slept.append)

    def handler(req):
        calls.append(1)
        if len(calls) == 1:
            return httpx.Response(429, headers={"retry-after": "7"}, json={"error": {"message": "TPM"}})
        return chat_response({"ok": 1})

    data, _ = groq(mock_client, handler).generate("s", "p")
    assert data == {"ok": 1} and len(calls) == 2 and slept == [7.0]


@pytest.mark.parametrize("headers", [{"retry-after": "3600"}, {}])
def test_compat_long_or_unknown_rate_limit_is_quota(mock_client, headers):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(429, headers=headers, json={"error": {"message": "tokens per day"}})

    with pytest.raises(QuotaExhausted, match="tokens per day"):
        groq(mock_client, handler).generate("s", "p")
    assert len(calls) == 1


def test_compat_second_rate_limit_is_quota(mock_client):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(429, headers={"retry-after": "5"}, json={"error": {"message": "TPM"}})

    with pytest.raises(QuotaExhausted):
        groq(mock_client, handler).generate("s", "p")
    assert len(calls) == 2


def test_compat_server_error_retries_once(mock_client):
    calls = []

    def handler(req):
        calls.append(1)
        return httpx.Response(503, text="over capacity")

    with pytest.raises(LLMError, match="HTTP 503"):
        groq(mock_client, handler).generate("s", "p")
    assert len(calls) == 2


def test_compat_transport_error_retries_then_fails(mock_client):
    calls = []

    def handler(req):
        calls.append(1)
        raise httpx.ConnectError("offline")

    with pytest.raises(LLMError, match="api.groq.com unreachable"):
        groq(mock_client, handler).generate("s", "p")
    assert len(calls) == 2


@pytest.mark.parametrize("status, hint", [(401, "check WEEKLY_API_KEY"), (404, "check WEEKLY_MODEL")])
def test_compat_config_errors_have_hints(mock_client, status, hint):
    with pytest.raises(LLMError, match=hint):
        groq(mock_client, lambda req: httpx.Response(status, json={"error": {"message": "nope"}})).generate("s", "p")


def test_compat_cut_off_output(mock_client):
    with pytest.raises(LLMError, match="max_completion_tokens"):
        groq(mock_client, lambda req: chat_response({"a": 1}, finish="length")).generate("s", "p")


def test_compat_no_choices(mock_client):
    with pytest.raises(LLMError, match="no choices"):
        groq(mock_client, lambda req: httpx.Response(200, json={"choices": []})).generate("s", "p")


# --------------------------------------------------------------------------- Summarizer
class FakeClient:
    name = "fake"
    model = "fake-model"

    def __init__(self, data):
        self.data, self.calls, self.kwargs = data, [], {}

    def generate(self, system, prompt, **kw):
        self.calls.append((system, prompt))
        self.kwargs = kw
        if isinstance(self.data, Exception):
            raise self.data
        return self.data, Usage(10, 5)


def summarizer(client, **kw) -> Summarizer:
    opts = dict(language="French", max_stories=3, max_input=2, lead_chars=900, interval=0, voice="plain")
    opts.update(kw)
    return Summarizer(client, **opts)


def test_summarizer_builds_prompt_and_stories(article):
    client = FakeClient({"stories": [{"title": "T", "summary": "S", "article_ids": [1, 2]}]})
    arts = [article(1), article(2), article(3)]
    stories, usage = summarizer(client).summarize("Geopolitics", arts)

    system, prompt = client.calls[0]
    assert "in French" in system
    assert "Category: Geopolitics" in prompt and "at most 3 stories" in prompt
    assert "[2]" in prompt and "[3]" not in prompt          # capped at max_input
    assert stories[0].article_ids == [1, 2]
    assert (usage.input_tokens, usage.output_tokens) == (10, 5)


def test_summarizer_voice_changes_style_only(article):
    client = FakeClient({"stories": [{"title": "T", "summary": "S", "article_ids": [1]}]})
    summarizer(client, voice="plain").summarize("X", [article(1)])
    summarizer(client, voice="lively").summarize("X", [article(1)])
    plain, lively = client.calls[0][0], client.calls[1][0]
    assert "neutral headline" in plain and "never on deaths" in lively
    for system in (plain, lively):
        assert "Use ONLY facts stated in the provided articles" in system   # fact rules untouched


def test_highlights_builds_cross_category_prompt(article):
    client = FakeClient({"stories": [{"title": "T", "summary": "S", "article_ids": [2]}]})
    stories, _ = summarizer(client, voice="lively").highlights([article(1), article(2), article(3)])
    system, prompt = client.calls[0]
    assert "ALL categories" in system and "never on deaths" in system
    assert "Use ONLY facts stated in the provided articles" in system
    assert "at most 5 stories, or none" in prompt and "[3]" in prompt      # no max_input cap
    assert "Previously sent" not in prompt
    assert stories[0].article_ids == [2]


def test_highlights_empty_list_is_not_an_error(article):
    stories, _ = summarizer(FakeClient({"stories": []})).highlights([article(1)])
    assert stories == []


def test_highlights_missing_story_list_raises(article):
    with pytest.raises(LLMError, match="no story list"):
        summarizer(FakeClient({})).highlights([article(1)])


def test_highlights_caps_and_sends_history(article):
    raw = [{"title": f"T{i}", "summary": "S", "article_ids": [1]} for i in range(4)]
    client = FakeClient({"stories": raw})
    stories, _ = summarizer(client).highlights([article(1)], PREVIOUS, max_stories=2)
    assert [st.title for st in stories] == ["T0", "T1"]
    assert "P1. Ceasefire agreed" in client.calls[0][1]


def test_summarizer_no_valid_stories_raises(article):
    client = FakeClient({"stories": [{"title": "T", "summary": "S", "article_ids": [99]}]})
    with pytest.raises(LLMError, match="no valid stories"):
        summarizer(client).summarize("X", [article(1)])


def test_summarizer_sends_history_only_when_given(article):
    client = FakeClient({"stories": [{"title": "T", "summary": "S", "article_ids": [1], "status": "new"}]})
    z = summarizer(client)
    z.summarize("X", [article(1)])
    z.summarize("X", [article(1)], PREVIOUS)
    assert "Previously sent" not in client.calls[0][1]
    assert "P1. Ceasefire agreed" in client.calls[1][1]


def test_summarizer_all_repeats_is_not_an_error(article):
    client = FakeClient({"stories": [{"title": "T", "summary": "S", "article_ids": [1],
                                      "status": "repeat", "previous": 1}]})
    [st] = summarizer(client).summarize("X", [article(1)], PREVIOUS)[0]
    assert st.status == "repeat"      # the pipeline drops it; no fallback to headlines


def test_summarizer_missing_stories_key_raises(article):
    with pytest.raises(LLMError):
        summarizer(FakeClient({})).summarize("X", [article(1)])


def test_summarizer_spaces_out_calls(monkeypatch, article):
    sleeps, clock = [], iter([100.0, 101.0, 102.0, 103.0])
    monkeypatch.setattr(llm.time, "monotonic", lambda: next(clock))
    monkeypatch.setattr(llm.time, "sleep", sleeps.append)
    z = summarizer(FakeClient({"stories": [{"title": "T", "summary": "S", "article_ids": [1]}]}), interval=7)
    z.summarize("A", [article(1)])          # first call: no wait; last_call = 100
    z.summarize("B", [article(1)])          # now = 101 -> wait 6s
    assert sleeps == [6.0]


def test_summarizer_records_call_time_even_on_failure(article):
    z = summarizer(FakeClient(LLMError("boom")))
    with pytest.raises(LLMError):
        z.summarize("A", [article(1)])
    assert z._last_call is not None


def test_make_summarizer_uses_settings(settings):
    z = make_summarizer(settings)
    assert z.label == "gemini:gemini-test"
    assert (z.max_stories, z.max_input, z.language) == (6, 25, "English")


# --------------------------------------------------------------------------- front page
def candidates():
    return [("Geopolitics", Story("Truce agreed", "Both sides agreed.", [], True)),
            ("Economy", Story("Rates rise", "The bank raised rates.", [], True))]


def test_format_candidates_numbers_from_one():
    out = format_candidates(candidates())
    assert out.startswith("[1] Category: Geopolitics\nTitle: Truce agreed")
    assert "[2] Category: Economy" in out


def test_pick_lead_returns_index():
    client = FakeClient({"story": 2})
    i, _ = summarizer(client).pick_lead(candidates())
    assert i == 1
    assert "[2] Category: Economy" in client.calls[0][1]
    assert client.kwargs["schema"] is llm.LEAD_SCHEMA
    assert list(llm.LEAD_SCHEMA["properties"]) == ["story"]          # no "why it matters" sentence


@pytest.mark.parametrize("data", [
    {"story": 3},                            # hallucinated story number
    {"story": 0},
    {"story": "x"},
    {"why_it_matters": "x"},                 # no story number
    {},
])
def test_pick_lead_rejects_invalid_answers(data):
    with pytest.raises(LLMError, match="no valid lead"):
        summarizer(FakeClient(data)).pick_lead(candidates())


class SequenceClient(FakeClient):
    """Answers differ per call: dicts are returned, exceptions raised"""

    def __init__(self, answers):
        super().__init__(None)
        self.answers = list(answers)

    def generate(self, system, prompt, **kw):
        self.calls.append((system, prompt))
        self.kwargs = kw
        answer = self.answers.pop(0)
        if isinstance(answer, Exception):
            raise answer
        return answer, Usage(10, 5)


def item(title, topic):
    return {"title": title, "text": "Some fact.", "topic": topic}


def area_of(prompt: str) -> str:
    return next(a for a in llm.CURIOSITY_AREAS if f"Subject area: {a}." in prompt)


SECTIONS ={"geo": "Geopolitics: states and wars", "eco": "Economy: markets", "tech": "Tech & AI: technology"}


def placed():
    return [("geo", Story("Hackers hit exchange", "S1", [], True)),
            ("eco", Story("Exchange loses billions", "S2", [], True)),
            ("tech", Story("New phone", "S3", [], True))]


def test_arrange_moves_and_merges():
    client = FakeClient({"stories": [{"story": 1, "category": "tech"},
                                     {"story": 2, "category": "tech", "same_as": 1},
                                     {"story": 3, "category": "tech"}]})
    placements, _ = summarizer(client).arrange(placed(), SECTIONS)
    assert [(p.category, p.same_as) for p in placements] == [("tech", None), ("tech", 0), ("tech", None)]
    system, prompt = client.calls[0]
    assert "- geo: Geopolitics: states and wars" in system
    assert "[2] Category: eco" in prompt
    assert client.kwargs["schema"]["properties"]["stories"]["items"]["properties"]["category"]["enum"] == \
        ["geo", "eco", "tech"]


@pytest.mark.parametrize("item", [
    {"story": 9, "category": "tech"},                # unknown story
    {"story": 1, "category": "sports"},              # unknown section
    {"story": 1, "category": "geo", "same_as": 1},   # self-merge
    {"story": 1, "category": "geo", "same_as": 2},   # merge into a later story
    {"story": "x"},
    "not a dict",
])
def test_arrange_ignores_invalid_answers(item):
    placements, _ = summarizer(FakeClient({"stories": [item]})).arrange(placed(), SECTIONS)
    assert [(p.category, p.same_as) for p in placements] == [("geo", None), ("eco", None), ("tech", None)]


def test_arrange_missing_story_list_raises():
    with pytest.raises(LLMError, match="no story list"):
        summarizer(FakeClient({})).arrange(placed(), SECTIONS)


def test_curiosity_builds_item_and_link():
    client = FakeClient({"title": "War on emus", "text": "Australia once fought emus.", "topic": "Emu War"})
    c, _ = summarizer(client).curiosity([{"title": "Honey never spoils", "topic": "Honey"}])
    assert c.url == "https://en.wikipedia.org/w/index.php?search=Emu+War"
    assert "- Honey never spoils (topic: Honey)" in client.calls[0][1]
    assert area_of(client.calls[0][1]) in llm.CURIOSITY_AREAS
    assert client.kwargs == {"schema": llm.CURIOSITY_SCHEMA, "temperature": 0.7}


def test_curiosity_without_history_sends_no_list():
    client = FakeClient({"title": "T", "text": "X", "topic": "Y"})
    summarizer(client).curiosity([])
    assert "Previous items" not in client.calls[0][1]


def test_curiosity_incomplete_raises():
    with pytest.raises(LLMError, match="incomplete"):
        summarizer(FakeClient({"title": "T", "text": "", "topic": "Y"})).curiosity([])


def test_curiosity_retries_when_the_topic_was_used_with_another_subject():
    client = SequenceClient([item("Otters' Pockets", "sea  OTTER"), item("Honey never spoils", "Honey")])
    c, usage = summarizer(client).curiosity([{"title": "Secret pocket", "topic": "Sea otter"}])
    assert c.title == "Honey never spoils" and len(client.calls) == 2
    assert (usage.input_tokens, usage.output_tokens) == (20, 10)            # both attempts counted
    assert area_of(client.calls[0][1]) != area_of(client.calls[1][1])


def test_curiosity_keeps_the_last_item_when_every_attempt_repeats():
    client = SequenceClient([item(f"Otter {i}", "Sea otter") for i in range(3)])
    c, _ = summarizer(client).curiosity([{"title": "Secret pocket", "topic": "Sea otter"}])
    assert c.title == "Otter 2" and len(client.calls) == llm.CURIOSITY_TRIES


def test_curiosity_failed_retry_keeps_the_item_we_have():
    client = SequenceClient([item("Otters' Pockets", "Sea otter"), LLMError("boom")])
    c, usage = summarizer(client).curiosity([{"title": "Secret pocket", "topic": "Sea otter"}])
    assert c.title == "Otters' Pockets" and len(client.calls) == 2
    assert usage.input_tokens == 10


def test_curiosity_history_without_topics_is_accepted():
    client = FakeClient({"title": "T", "text": "X", "topic": "Y"})
    c, _ = summarizer(client).curiosity([{"title": "Old item", "topic": None}])
    assert "- Old item\n" in client.calls[0][1] + "\n" and "(topic" not in client.calls[0][1]
    assert len(client.calls) == 1


def test_gemini_uses_given_schema_and_temperature(mock_client):
    seen = {}

    def handler(req):
        seen["body"] = json.loads(req.content)
        return ok_response({"title": "T"})

    gemini(mock_client, handler).generate("s", "p", schema=llm.CURIOSITY_SCHEMA, temperature=0.7)
    cfg = seen["body"]["generationConfig"]
    assert cfg["temperature"] == 0.7 and "topic" in cfg["responseSchema"]["properties"]


# --------------------------------------------------------------------------- weekly expert
def week_story(n: int, status: str = "new", previous: str | None = None) -> dict:
    return {"title": f"Story {n}", "summary": f"Summary {n}", "status": status, "previous_title": previous,
            "sources": [{"name": "BBC", "url": f"https://bbc.test/{n}"}],
            "sent_at": datetime(2026, 11, 2 + n, 7, tzinfo=timezone.utc)}      # n=1 is Tue 3 Nov


def test_format_week_stories_numbers_days_and_update_chain():
    out = llm.format_week_stories([week_story(1), week_story(2, "update", "Story 1")])
    assert out.startswith("[1] Tue 03 Nov\nTitle: Story 1\nSummary: Summary 1")
    assert "[2] Wed 04 Nov | Update of: Story 1\nTitle: Story 2" in out
    assert out.count("Update of") == 1


def test_parse_analysis_maps_numbers_to_real_stories():
    stories = [week_story(n) for n in range(1, 4)]
    a = llm.parse_analysis({"title": " T ", "paragraphs": ["One.", "  ", "Two."], "story_ids": [3, 1]}, stories)
    assert (a.title, a.paragraphs) == ("T", ["One.", "Two."])
    assert a.references == [{"title": "Story 3", "sources": [{"name": "BBC", "url": "https://bbc.test/3"}]},
                            {"title": "Story 1", "sources": [{"name": "BBC", "url": "https://bbc.test/1"}]}]
    assert a.words == 2


def test_parse_analysis_drops_bad_references_and_caps_them():
    stories = [week_story(n) for n in range(1, 9)]
    a = llm.parse_analysis({"title": "T", "paragraphs": ["P"], "story_ids": [9, 0, "x", 2, 2, 1, 3, 4, 5, 6, 7]},
                           stories)
    assert [r["title"] for r in a.references] == ["Story 2", "Story 1", "Story 3", "Story 4", "Story 5", "Story 6"]


def test_parse_analysis_without_references_is_kept():
    a = llm.parse_analysis({"title": "T", "paragraphs": ["P"], "story_ids": []}, [week_story(1)])
    assert a.references == []


@pytest.mark.parametrize("data", [{"title": "", "paragraphs": ["P"]}, {"title": "T", "paragraphs": []},
                                  {"title": "T", "paragraphs": ["  ", 3]}, {}])
def test_parse_analysis_without_title_or_text_raises(data):
    with pytest.raises(LLMError, match="no analysis"):
        llm.parse_analysis(data, [week_story(1)])


def test_expert_prompt_schema_and_temperature():
    client = FakeClient({"title": "T", "paragraphs": ["P"], "story_ids": [1]})
    a, usage = summarizer(client).expert("Economy", "markets and money", [week_story(1)])
    system, prompt = client.calls[0]
    assert "specialised in Economy (markets and money)" in system and "in French" in system
    assert prompt.startswith("This week's stories:\n\n[1] Tue 03 Nov")
    assert client.kwargs == {"schema": llm.ANALYSIS_SCHEMA, "temperature": 0.4}
    assert a.references[0]["title"] == "Story 1" and usage.input_tokens == 10


def test_make_weekly_summarizer_uses_settings(settings):
    z = llm.make_weekly_summarizer(settings)
    assert z.label == "llm.test:weekly-test" and z.interval == 0
    assert z.client.url == "https://llm.test/v1/chat/completions"


def test_make_weekly_summarizer_requires_key(settings):
    from dataclasses import replace
    with pytest.raises(LLMError, match="WEEKLY_API_KEY"):
        llm.make_weekly_summarizer(replace(settings, weekly_api_key=""))


def test_fit_week_stories_keeps_everything_that_fits():
    stories = [week_story(1), week_story(2), week_story(3)]
    assert llm.fit_week_stories(stories, 16000) == stories


def test_fit_week_stories_drops_the_oldest_first():
    stories = [week_story(1), week_story(2), week_story(3)]       # each block is ~49 chars
    assert [s["title"] for s in llm.fit_week_stories(stories, 100)] == ["Story 2", "Story 3"]


def test_fit_week_stories_always_keeps_the_newest():
    stories = [week_story(1), week_story(2)]
    assert [s["title"] for s in llm.fit_week_stories(stories, 1)] == ["Story 2"]


# --------------------------------------------------------------------------- weekly overview
def analysis(title="T", paragraphs=("P1", "P2")) -> llm.Analysis:
    return llm.Analysis(title=title, paragraphs=list(paragraphs), references=[])


def test_format_analyses_labels_each_section():
    out = llm.format_analyses([("Economy", analysis("Rates bite")), ("Tech & AI", analysis("Chips"))])
    assert out.startswith("[Economy] Rates bite\nP1\nP2")
    assert "\n\n[Tech & AI] Chips\n" in out


def test_overview_prompt_schema_and_result():
    client = FakeClient({"intro": " The week. ", "subject": " A subject "})
    ov, usage = summarizer(client).overview([("Economy", analysis())])
    system, prompt = client.calls[0]
    assert "in French" in system and prompt.startswith("Analyses:\n\n[Economy] T")
    assert client.kwargs == {"schema": llm.OVERVIEW_SCHEMA, "temperature": 0.4}
    assert (ov.intro, ov.subject) == ("The week.", "A subject") and usage.output_tokens == 5


@pytest.mark.parametrize("data", [{"intro": "x"}, {"subject": "x"}, {"intro": " ", "subject": "x"}, {}])
def test_overview_incomplete_raises(data):
    with pytest.raises(LLMError, match="no intro or subject"):
        summarizer(FakeClient(data)).overview([("Economy", analysis())])


# --------------------------------------------------------------------------- Arabic rewrite
def en_story(n=1, status="new", previous=None, single=False) -> Story:
    sources = [{"name": "BBC", "url": f"https://bbc.test/{n}"}]
    if not single:
        sources.append({"name": "DW", "url": f"https://dw.test/{n}"})
    return Story(title=f"Title {n}", summary=f"Summary {n}.", sources=sources, single_source=single,
                 article_ids=[n, n + 100], status=status, previous_title=previous)


def ar_item(n, **extra) -> dict:
    return {"story": n, "title": f"عنوان {n}", "summary": f"ملخص {n}.", **extra}


class RewriteClient:
    """Answers every numbered story it is sent, in Arabic, like a model that follows the schema"""
    name = "fake"
    model = "fake-model"

    def __init__(self):
        self.calls = []

    def generate(self, system, prompt, **kw):
        self.calls.append((system, prompt, kw))
        numbers = [int(x) for x in re.findall(r"^\[(\d+)\]$", prompt, flags=re.M)]
        return {"stories": [ar_item(n) for n in numbers]}, Usage(10, 5)


def test_format_for_rewrite_numbers_from_one_and_adds_the_earlier_title_for_updates():
    out = format_for_rewrite([en_story(1), en_story(2, "update", "Old title")])
    assert out.startswith("[1]\nTitle: Title 1\nSummary: Summary 1.")
    assert "[2]\nTitle: Title 2\nSummary: Summary 2.\nEarlier title: Old title" in out
    assert out.count("Earlier title") == 1


def test_parse_rewrite_takes_the_text_and_keeps_sources_ids_and_status():
    originals = [en_story(1), en_story(2, "update", "Old title", single=True)]
    out = parse_rewrite({"stories": [ar_item(2, earlier="العنوان القديم"), ar_item(1)]}, originals)
    assert [s.title for s in out] == ["عنوان 1", "عنوان 2"]            # input order, whatever the answer order
    assert out[0].sources == originals[0].sources and out[0].article_ids == [1, 101]
    assert out[1].status == "update" and out[1].single_source is True
    assert out[1].previous_title == "العنوان القديم"
    assert originals[0].title == "Title 1"                              # the originals are not modified


def test_parse_rewrite_keeps_the_english_earlier_title_when_none_comes_back():
    out = parse_rewrite({"stories": [ar_item(1)]}, [en_story(1, "update", "Old title")])
    assert out[0].previous_title == "Old title"
    assert parse_rewrite({"stories": [ar_item(1, earlier="x")]}, [en_story(1)])[0].previous_title is None


@pytest.mark.parametrize("answer", [
    {"stories": []},                                                   # nothing back
    {"stories": [ar_item(1)]},                                         # story 2 missing
    {"stories": [ar_item(1), ar_item(1)]},                             # a duplicate is not story 2
    {"stories": [ar_item(1), ar_item(3)]},                             # number out of range
    {"stories": [ar_item(1), {"story": 2, "title": "", "summary": "x"}]},
    {"stories": [ar_item(1), {"story": 2, "title": "t", "summary": " "}]},
    {"stories": "oops"}, {},
])
def test_parse_rewrite_fails_the_batch_when_a_story_is_missing_or_empty(answer):
    with pytest.raises(LLMError, match="missing stories"):
        parse_rewrite(answer, [en_story(1), en_story(2)])


def test_rewrite_arabic_splits_into_batches_and_keeps_the_order():
    client = RewriteClient()
    stories = [en_story(n) for n in range(1, REWRITE_BATCH * 2 + 4)]            # 2 full batches and 3 more
    out, usage = summarizer(client).rewrite_arabic(stories)
    assert len(client.calls) == 3 and usage == Usage(30, 15)
    assert [s.title for s in out] == [f"عنوان {(i % REWRITE_BATCH) + 1}" if i < 2 * REWRITE_BATCH else f"عنوان {i - 2 * REWRITE_BATCH + 1}"
                                      for i in range(len(stories))]
    assert [s.article_ids for s in out] == [s.article_ids for s in stories]
    system, prompt, kw = client.calls[0]
    assert system.endswith(ARABIC_RULES) and prompt.startswith("Stories:\n\n[1]\n")
    assert kw["temperature"] == 0.3 and "required" in kw["schema"]


def test_rewrite_arabic_raises_when_a_story_is_still_missing_after_one_retry():
    client = FakeClient({"stories": [ar_item(1)]})
    with pytest.raises(LLMError, match="missing stories"):
        summarizer(client).rewrite_arabic([en_story(1), en_story(2)])
    assert len(client.calls) == 2


def test_parse_rewrite_rejects_letters_from_another_script():
    bad = {"story": 2, "title": "عنوان", "summary": "قופزة إلى تقييم"}           # Hebrew letters, seen in a real brief
    with pytest.raises(LLMError, match=r"another script in stories \[2\]"):
        parse_rewrite({"stories": [ar_item(1), bad]}, [en_story(1), en_story(2)])


def test_parse_rewrite_accepts_latin_names_acronyms_and_french_accents():
    ok = {"story": 1, "title": "غيت هاب (GitHub) تكشف ثغرة يوم الصفر (Zero-day)",
          "summary": "نقلت ميدياز 24 (Médias24) أن 4300 مستودع تأثرت، عبر .xyz وBIG-IP."}
    assert parse_rewrite({"stories": [ok]}, [en_story(1)])[0].title.startswith("غيت هاب")


class FlakyRewriteClient(RewriteClient):
    """The first answer carries a stray Hebrew letter, the second is clean"""
    def generate(self, system, prompt, **kw):
        data, usage = super().generate(system, prompt, **kw)
        if len(self.calls) == 1:
            data["stories"][0]["summary"] = "قופزة"
        return data, usage


def test_rewrite_arabic_retries_a_rejected_batch_once():
    client = FlakyRewriteClient()
    out, usage = summarizer(client).rewrite_arabic([en_story(1), en_story(2)])
    assert len(client.calls) == 2 and usage == Usage(20, 10)          # both attempts are counted
    assert all(not any("\u0590" <= c <= "\u05ff" for c in s.summary) for s in out)


def test_rewrite_curiosity_arabic_rejects_letters_from_another_script():
    client = FakeClient({"title": "عنوان", "text": "نص שלום", "wikipedia_title": "عسل"})
    with pytest.raises(LLMError, match="another script"):
        summarizer(client).rewrite_curiosity_arabic(Curiosity("T", "X", "Honey"))


def test_rewrite_arabic_with_no_story_makes_no_call():
    client = RewriteClient()
    assert summarizer(client).rewrite_arabic([]) == ([], Usage())
    assert client.calls == []


def test_rewrite_curiosity_arabic_links_to_arabic_wikipedia():
    client = FakeClient({"title": "لماذا لا يفسد العسل؟", "text": "لأنه قليل الماء.", "wikipedia_title": "عسل"})
    item, usage = summarizer(client).rewrite_curiosity_arabic(Curiosity("Why honey keeps", "It has little water.", "Honey"))
    assert (item.title, item.text, item.topic, item.lang) == ("لماذا لا يفسد العسل؟", "لأنه قليل الماء.", "عسل", "ar")
    assert item.url == "https://ar.wikipedia.org/w/index.php?search=%D8%B9%D8%B3%D9%84"
    assert client.calls[0][1] == "Title: Why honey keeps\nText: It has little water."
    assert item.to_dict()["url"] == item.url


def test_rewrite_curiosity_arabic_rejects_an_incomplete_answer():
    client = FakeClient({"title": "عنوان", "text": "", "wikipedia_title": "عسل"})
    with pytest.raises(LLMError, match="incomplete"):
        summarizer(client).rewrite_curiosity_arabic(Curiosity("T", "X", "Honey"))


def test_curiosity_url_is_english_wikipedia_by_default():
    assert Curiosity("T", "X", "Honey bee").url == "https://en.wikipedia.org/w/index.php?search=Honey+bee"


def test_the_arabic_rules_keep_their_key_instructions():
    """A prompt edit that drops one of these would quietly change what every Arabic brief sounds like"""
    for needle in ("REWRITE", "do not translate", "Never dialect", "Darija", "Arabic letters", "Moroccan",
                   "first mention", "0-9", "Add nothing", "Latin spelling in parentheses", "prefer the French",
                   "heads of state", "«آبل (Apple)»", "Never spell them out", "the same way every time",
                   "the sense, not the word"):
        assert needle.lower() in ARABIC_RULES.lower(), needle
