"""Provider-independent generation flow: prompt -> JSON -> validate -> (one repair) -> Paper.

Providers only implement `_complete` (currently just Claude, see claude.py); everything else lives here.
"""

import json
import logging
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any

from pydantic import ValidationError

from app import boards
from app.models import GenerateRequest, Paper
from app.prompts import SYSTEM_PROMPT, build_repair_prompt, build_user_prompt

log = logging.getLogger(__name__)

_FENCE = re.compile(r"^\s*```(?:json)?\s*|\s*```\s*$", re.IGNORECASE)


class GenerationError(Exception):
    """Generation failed; the message is safe to show to the user."""


@dataclass
class Usage:
    """Token counts summed over every API call that went into one paper (repair turns included)."""

    input_tokens: int = 0
    cache_write_tokens: int = 0
    cache_read_tokens: int = 0
    output_tokens: int = 0
    calls: int = 0

    def __iadd__(self, other: "Usage") -> "Usage":
        self.input_tokens += other.input_tokens
        self.cache_write_tokens += other.cache_write_tokens
        self.cache_read_tokens += other.cache_read_tokens
        self.output_tokens += other.output_tokens
        self.calls += other.calls
        return self


@dataclass
class Completion:
    text: str
    # What to append as the assistant turn if we ask for a repair (provider-specific shape).
    assistant_content: Any
    usage: Usage = field(default_factory=Usage)


@dataclass
class GenerationResult:
    paper: Paper
    usage: Usage


class QuestionGenerator(ABC):
    name: str
    max_repairs: int = 1

    @abstractmethod
    async def _complete(self, system: str, messages: list[dict]) -> Completion:
        """Send the conversation, return the model's JSON text. Raise GenerationError on refusal/truncation."""

    async def generate(self, req: GenerateRequest) -> GenerationResult:
        language = req.language or boards.default_language(req.subject)
        messages: list[dict] = [{"role": "user", "content": build_user_prompt(req, language)}]
        usage = Usage()

        for attempt in range(self.max_repairs + 1):
            completion = await self._complete(SYSTEM_PROMPT, messages)
            usage += completion.usage
            try:
                strict = attempt < self.max_repairs   # the last try is kept even if a mixed section is off
                return GenerationResult(self._to_paper(completion.text, req, language, strict), usage)
            except (ValueError, ValidationError) as e:
                errors = _format_errors(e) + _marks_breakdown(completion.text, req)
                log.warning("%s paper failed validation (attempt %d): %s", self.name, attempt + 1, errors)
                if attempt == self.max_repairs:
                    raise GenerationError(
                        "The generated paper did not pass checks (for example, marks not adding up). Please try again."
                    ) from e
                messages += [
                    {"role": "assistant", "content": completion.assistant_content},
                    {"role": "user", "content": build_repair_prompt(errors)},
                ]
        raise AssertionError("unreachable")

    @staticmethod
    def _to_paper(text: str, req: GenerateRequest, language: str, strict: bool = True) -> Paper:
        data = json.loads(_FENCE.sub("", text))
        if not isinstance(data, dict):
            raise ValueError("Top-level JSON must be an object")
        # Header facts come from the request, not the model.
        data.update(
            board=boards.board_for_class(req.class_level),
            class_level=req.class_level,
            subject=boards.subject_name(req.subject, req.class_level, language),
            topic=req.topic or boards.full_syllabus_label(language, req.semester),
            semester=req.semester,
            font=req.font,
            page_size=req.page_size,
            language=language,
            full_marks=req.full_marks,
            duration_minutes=req.duration_minutes,
            exam_name=req.exam_name,
            school_name=req.school_name,
        )
        plan = boards.plan_for(req.class_level, req.full_marks, language, req.semester, req.blueprint)
        if any(p.parts for p in plan):
            _order_mixed_sections(data, plan)
        try:
            paper = Paper.model_validate(data)
        except ValidationError:
            # A valid paper is kept as written (it may follow the teacher's notes rather than the blueprint);
            # only a failing one gets its arithmetic fitted to the blueprint before re-checking.
            if not _fit_to_blueprint(data, plan):
                raise
            paper = Paper.model_validate(data)
        # The teacher asked for an exact mix of question types in a section: hold the model to it (one repair).
        # Likewise the split questions the teacher chose (how many, and the parts' marks).
        problems = boards.mixed_part_problems(plan, data.get("sections") or []) + \
            boards.split_problems(plan, data.get("sections") or [])
        if problems:
            if strict:
                raise ValueError("The paper does not follow the requested breakdown: " + "; ".join(problems))
            log.warning("kept paper that does not follow the breakdown exactly: %s", "; ".join(problems))
        return paper


def _format_errors(e: Exception) -> str:
    if isinstance(e, ValidationError):
        return "\n".join(
            f"- {'.'.join(str(p) for p in err['loc']) or 'paper'}: {err['msg']}" for err in e.errors()[:20]
        )
    return f"- {e}"


def _order_mixed_sections(data: dict, plan: list[boards.SectionPlan]) -> None:
    """Put a mixed section's questions in the planned type order (e.g. all MCQs first), keeping the numbers in
    sequence: the questions move, the numbers stay where they were."""
    sections = data.get("sections")
    if not isinstance(sections, list) or len(sections) != len(plan):
        return
    for s, p in zip(sections, plan):
        qs = s.get("questions") if isinstance(s, dict) else None
        if not p.parts or not isinstance(qs, list) or not all(isinstance(q, dict) for q in qs):
            continue
        rank = {t: i for i, (kind, _) in enumerate(p.parts) for t in boards.TYPES_FOR_KIND[kind]}
        ordered = sorted(qs, key=lambda q: rank.get(q.get("type"), len(p.parts)))   # stable
        if ordered != qs:
            numbers = [q.get("number") for q in qs]
            for q, n in zip(ordered, numbers):
                q["number"] = n
            s["questions"] = ordered


def _fit_to_blueprint(data: dict, plan: list[boards.SectionPlan]) -> bool:
    """Fix arithmetic the model got wrong, in place, when its sections line up with the blueprint.

    Sets each question's marks to the planned value, sets "attempt" for answer-any-N sections and drops surplus
    questions from the end. Missing questions or bad content are left for validation and the repair turn.
    """
    sections = data.get("sections")
    if not isinstance(sections, list) or len(sections) != len(plan):
        return False
    changes = []
    for s, p in zip(sections, plan):
        qs = s.get("questions")
        if not isinstance(s, dict) or not isinstance(qs, list) or not all(isinstance(q, dict) for q in qs):
            return False
        for q in qs:
            for item in (q, q.get("or_question")):
                if isinstance(item, dict) and item.get("marks") != p.marks_each:
                    changes.append(f"{item.get('number')}: marks {item.get('marks')}→{p.marks_each}")
                    item["marks"] = p.marks_each
        if p.extra:
            want = min(p.count, len(qs))
            if s.get("attempt") != want:
                changes.append(f"{p.title}: attempt {s.get('attempt')}→{want}")
                s["attempt"] = want
        else:
            if s.get("attempt") is not None:
                changes.append(f"{p.title}: attempt {s.get('attempt')}→none")
                s["attempt"] = None
            if len(qs) > p.count:
                changes.append(f"{p.title}: dropped {len(qs) - p.count} surplus question(s)")
                del qs[p.count:]
    if changes:
        log.info("fitted paper to blueprint: %s", "; ".join(changes))
    return bool(changes)


def _marks_breakdown(text: str, req: GenerateRequest) -> str:
    """Per-section counted marks of a failed reply, so the model can see where the total went wrong."""
    try:
        data = json.loads(_FENCE.sub("", text))
        rows, total = [], 0
        for s in data["sections"]:
            qs = s.get("questions") or []
            attempt = s.get("attempt")
            if attempt:
                counted = attempt * (qs[0].get("marks", 0) if qs else 0)
                how = f"attempt {attempt} × {qs[0].get('marks') if qs else '?'} marks"
            else:
                counted = sum(q.get("marks", 0) for q in qs)
                how = f"{len(qs)} questions"
            total += counted
            rows.append(f"  - {s.get('title', '?')}: {how} = {counted}")
    except (ValueError, KeyError, TypeError, AttributeError, IndexError):
        return ""
    return (
        f"\nCounted marks in your paper: {total} (required: {req.full_marks})\n" + "\n".join(rows)
        + "\nAdd or remove questions so the counted marks match the blueprint exactly."
    )
