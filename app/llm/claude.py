"""Claude (Anthropic API) provider.

Structured outputs constrain the reply to the Paper JSON schema; our own Pydantic validation then checks the
rules a schema can't express (marks adding up, 4 MCQ options, ...).
"""

import logging

import anthropic
from anthropic import transform_schema

from app.config import Settings
from app.llm.base import Completion, GenerationError, QuestionGenerator, Usage
from app.models import PaperContent

log = logging.getLogger(__name__)

def _all_required(schema):
    """Mark every property required (the model writes null or the default itself) and drop defaults.

    Structured outputs compile the schema into a grammar; each optional property roughly doubles part of it, and
    past an internal size limit the API answers 400 "Schema is too complex" (documented limits: 24 optional and
    16 union-typed parameters per request, plus that internal one). Required fields keep the grammar small.
    Pydantic still fills its defaults when validating, so the models need no change."""
    if isinstance(schema, dict):
        if schema.get("type") == "object" and "properties" in schema:
            schema["required"] = list(schema["properties"])
        schema.pop("default", None)
        for v in schema.values():
            _all_required(v)
    elif isinstance(schema, list):
        for v in schema:
            _all_required(v)
    return schema


# Header facts come from the request, not the model.
PAPER_SCHEMA = _all_required(transform_schema(PaperContent))
FALLBACK_BETA = "server-side-fallback-2026-07-01"


class ClaudeGenerator(QuestionGenerator):
    name = "claude"

    def __init__(self, settings: Settings, client: anthropic.AsyncAnthropic | None = None):
        self.settings = settings
        # With no key in settings the SDK falls back to ANTHROPIC_API_KEY / `ant auth login` credentials.
        self.client = client or anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key or None)

    async def _complete(self, system: str, messages: list[dict]) -> Completion:
        s = self.settings
        extra: dict = {}
        if s.claude_refusal_fallback:
            # On a safety decline the API re-runs the request on a fallback model within the same call.
            extra = {"betas": [FALLBACK_BETA], "fallbacks": "default"}
        try:
            async with self.client.beta.messages.stream(
                model=s.claude_model,
                max_tokens=s.claude_max_tokens,
                system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
                messages=messages,
                output_config={
                    "effort": s.claude_effort,
                    "format": {"type": "json_schema", "schema": PAPER_SCHEMA},
                },
                **extra,
            ) as stream:
                message = await stream.get_final_message()
        except anthropic.AuthenticationError as e:
            log.error("Claude authentication failed: %s", e)
            raise GenerationError("The server's Claude API key is missing or invalid.") from e
        except anthropic.RateLimitError as e:
            raise GenerationError("Claude is busy right now (rate limited). Please try again in a minute.") from e
        except anthropic.APIStatusError as e:
            log.error("Claude API error %s: %s", e.status_code, e)
            raise GenerationError(f"Claude API error ({e.status_code}). Please try again.") from e
        except anthropic.APIConnectionError as e:
            raise GenerationError("Could not reach the Claude API.") from e

        usage = message.usage
        log.info(
            "claude model=%s stop=%s in=%s cache_write=%s cache_read=%s out=%s",
            message.model, message.stop_reason, usage.input_tokens,
            getattr(usage, "cache_creation_input_tokens", None), getattr(usage, "cache_read_input_tokens", None),
            usage.output_tokens,
        )

        if message.stop_reason == "refusal":
            raise GenerationError("Claude declined to write this paper. Try rephrasing the topic.")
        if message.stop_reason == "max_tokens":
            raise GenerationError("The paper was too long to finish. Try fewer marks or a narrower topic.")

        text = "".join(b.text for b in message.content if b.type == "text")
        if not text.strip():
            raise GenerationError("Claude returned an empty reply.")
        # Echo the full content (thinking blocks included, unchanged) if we need a repair turn.
        return Completion(
            text=text,
            assistant_content=message.content,
            usage=Usage(
                input_tokens=usage.input_tokens or 0,
                cache_write_tokens=getattr(usage, "cache_creation_input_tokens", None) or 0,
                cache_read_tokens=getattr(usage, "cache_read_input_tokens", None) or 0,
                output_tokens=usage.output_tokens or 0,
                calls=1,
            ),
        )
