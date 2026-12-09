"""Returns the question generator. Claude is the only provider; the QuestionGenerator interface in base.py keeps
the door open for another one later."""

from app.config import get_settings
from app.llm.base import QuestionGenerator

_generator: QuestionGenerator | None = None


def get_generator() -> QuestionGenerator:
    global _generator
    if _generator is None:
        from app.llm.claude import ClaudeGenerator

        _generator = ClaudeGenerator(get_settings())
    return _generator
