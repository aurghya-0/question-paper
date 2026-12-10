"""Claude adapter tests against a fake Anthropic client. Never calls the real API."""

import asyncio
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.config import Settings
from app.llm.base import GenerationError
from app.llm.claude import ClaudeGenerator
from app.models import GenerateRequest

FIXTURE = (Path(__file__).parent / "fixtures" / "sample_paper_bn.json").read_text(encoding="utf-8")

REQUEST = GenerateRequest(
    class_level=10, subject="physical_science", topic="গ্যাসের আচরণ", full_marks=40, duration_minutes=90,
    exam_name="প্রথম পর্যায়ক্রমিক মূল্যায়ন", school_name="নমুনা উচ্চ বিদ্যালয়",
)


def message(text: str, stop_reason: str = "end_turn"):
    return SimpleNamespace(
        model="claude-sonnet-5-5",
        stop_reason=stop_reason,
        content=[SimpleNamespace(type="thinking", thinking=""), SimpleNamespace(type="text", text=text)],
        usage=SimpleNamespace(input_tokens=1000, output_tokens=3000, cache_read_input_tokens=0),
    )


class FakeStream:
    def __init__(self, msg):
        self.msg = msg

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get_final_message(self):
        return self.msg


class FakeClient:
    def __init__(self, *replies):
        self.replies = list(replies)
        self.calls: list[dict] = []
        self.beta = SimpleNamespace(messages=SimpleNamespace(stream=self._stream))

    def _stream(self, **kwargs):
        # Snapshot messages: the generator appends to the same list for the repair turn.
        self.calls.append({**kwargs, "messages": list(kwargs["messages"])})
        return FakeStream(self.replies.pop(0))


def run(gen, req=REQUEST):
    return asyncio.run(gen.generate(req)).paper


def generator(*replies):
    client = FakeClient(*replies)
    return ClaudeGenerator(Settings(anthropic_api_key="test"), client=client), client


def test_valid_reply_becomes_paper():
    gen, client = generator(message(FIXTURE))
    paper = run(gen)
    assert paper.full_marks == 40
    assert paper.language == "bn"
    assert len(client.calls) == 1


def test_request_shape():
    gen, client = generator(message(FIXTURE))
    run(gen)
    call = client.calls[0]
    assert call["model"] == "claude-sonnet-5-5"
    assert call["output_config"]["format"]["type"] == "json_schema"
    assert call["output_config"]["effort"] == "medium"
    assert call["fallbacks"] == "default"
    assert call["system"][0]["cache_control"] == {"type": "ephemeral"}
    for forbidden in ("temperature", "top_p", "thinking"):
        assert forbidden not in call
    prompt = call["messages"][0]["content"]
    assert "ভৌতবিজ্ঞান" in prompt and "full_marks: 40" in prompt


def test_header_comes_from_request_not_model():
    data = json.loads(FIXTURE)
    data.update(school_name="Wrong School", board="WBCHSE", class_level=12, subject="Physics")
    gen, _ = generator(message(json.dumps(data, ensure_ascii=False)))
    paper = run(gen)
    assert paper.school_name == "নমুনা উচ্চ বিদ্যালয়"
    assert (paper.board, paper.class_level, paper.subject) == ("WBBSE", 10, "ভৌতবিজ্ঞান")


def test_repair_after_bad_marks():
    bad = json.loads(FIXTURE)
    bad["sections"][2]["questions"][0]["marks"] = 3  # breaks the total and the OR-marks rule
    first = message(json.dumps(bad, ensure_ascii=False))
    gen, client = generator(first, message(FIXTURE))
    paper = run(gen)
    assert paper.full_marks == 40
    assert len(client.calls) == 2
    repair_msgs = client.calls[1]["messages"]
    assert repair_msgs[1] == {"role": "assistant", "content": first.content}  # echoed unchanged
    assert "failed validation" in repair_msgs[2]["content"]


def test_gives_up_after_one_repair():
    gen, client = generator(message("{}"), message("not json"))
    with pytest.raises(GenerationError, match="did not pass checks"):
        run(gen)
    assert len(client.calls) == 2


def test_code_fences_are_tolerated():
    gen, _ = generator(message(f"```json\n{FIXTURE}\n```"))
    assert run(gen).full_marks == 40


@pytest.mark.parametrize(
    ("stop_reason", "match"), [("refusal", "declined"), ("max_tokens", "too long")]
)
def test_stop_reasons(stop_reason, match):
    gen, _ = generator(message("", stop_reason=stop_reason))
    with pytest.raises(GenerationError, match=match):
        run(gen)


def test_english_subject_defaults_to_english():
    gen, client = generator(message(FIXTURE))  # reply content doesn't matter here, only the prompt and header
    req = GenerateRequest(class_level=10, subject="english", topic="Tense", full_marks=40, duration_minutes=90)
    paper = run(gen, req)
    assert paper.language == "en" and paper.subject == "English"
    assert "language: en" in client.calls[0]["messages"][0]["content"]


def test_full_syllabus_paper():
    gen, client = generator(message(FIXTURE))
    req = GenerateRequest(class_level=10, subject="physical_science", scope="syllabus", topic="ignored",
                          full_marks=40, duration_minutes=90)
    paper = run(gen, req)
    assert paper.topic == "সম্পূর্ণ পাঠ্যক্রম"
    prompt = client.calls[0]["messages"][0]["content"]
    assert "full-syllabus paper" in prompt and "topic: সম্পূর্ণ পাঠ্যক্রম" in prompt
    assert "ignored" not in prompt


def test_topic_required_unless_full_syllabus():
    from pydantic import ValidationError

    with pytest.raises(ValidationError, match="topic is required"):
        GenerateRequest(class_level=10, subject="physical_science", topic="  ")
    GenerateRequest(class_level=10, subject="physical_science", scope="syllabus")


def test_usage_is_summed_over_repair_turns_and_priced():
    from app.pricing import estimate_cost

    bad = json.loads(FIXTURE)
    bad["sections"][0]["questions"][0]["options"] = ["a", "b"]
    gen, _ = generator(message(json.dumps(bad, ensure_ascii=False)), message(FIXTURE))
    result = asyncio.run(gen.generate(REQUEST))
    u = result.usage
    assert (u.calls, u.input_tokens, u.output_tokens) == (2, 2000, 6000)
    cost = estimate_cost(u, Settings(usd_to_inr=100))
    # 2000 input × $2/M + 6000 output × $10/M = $0.064
    assert cost["usd"] == pytest.approx(0.064)
    assert cost["inr"] == pytest.approx(6.4)


def test_font_choice_reaches_the_paper():
    gen, _ = generator(message(FIXTURE))
    req = GenerateRequest(class_level=10, subject="physical_science", topic="গ্যাস", font="serif")
    assert run(gen, req).font == "serif"
    gen, _ = generator(message(FIXTURE))
    assert run(gen, REQUEST).font is None   # no choice: the template picks by language


def test_page_size_reaches_the_paper():
    gen, _ = generator(message(FIXTURE))
    req = GenerateRequest(class_level=10, subject="physical_science", topic="গ্যাস", page_size="a5")
    assert run(gen, req).page_size == "a5"
    gen, _ = generator(message(FIXTURE))
    assert run(gen, REQUEST).page_size == "a4"


def test_schema_sent_to_claude_stays_small():
    """Anthropic rejects structured-output schemas that are "too complex" (a 400): it happened when the Paper schema
    grew a `font` field and again with the question `diagram` field. Documented limits: 24 optional and 16
    union-typed parameters per request, plus an internal grammar-size limit that optional fields inflate most.
    So: header facts stay out (they come from the request), every field is required (claude._all_required), and
    nullable fields stay few. With the diagram field: 4089 chars, 11 unions; with question parts: 4650 chars,
    11 unions (parts hold only required, non-null fields); all required - the live API accepted both."""
    import json as _json

    from app.llm.claude import PAPER_SCHEMA

    assert set(PAPER_SCHEMA["properties"]) == {"general_instructions", "sections"}
    text = _json.dumps(PAPER_SCHEMA)
    for header_field in ("board", "class_level", "full_marks", "school_name", "semester", "font", "page_size"):
        assert f'"{header_field}"' not in text

    def objects(node):
        if isinstance(node, dict):
            if node.get("type") == "object" and "properties" in node:
                yield node
            for v in node.values():
                yield from objects(v)
        elif isinstance(node, list):
            for v in node:
                yield from objects(v)

    for obj in objects(PAPER_SCHEMA):
        assert set(obj["required"]) == set(obj["properties"]), "an optional field makes the grammar much bigger"
    assert text.count('"anyOf"') <= 12, "union-typed (nullable) fields: the API allows 16; keep headroom"
    assert len(text) < 5000, f"schema grew to {len(text)} chars; check it is still accepted by the API"
