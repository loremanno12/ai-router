"""Percorso di import mantenuto per compatibilità."""

from .domain.text import (
    ABOUT_SPELLING,
    COMMON_WORDS,
    MAX_PROMPT_LENGTH,
    PROTECTED,
    check_prompt,
    detect_language,
    is_shouting,
    looks_like_code,
    tidy,
)

__all__ = [
    "ABOUT_SPELLING",
    "COMMON_WORDS",
    "MAX_PROMPT_LENGTH",
    "PROTECTED",
    "check_prompt",
    "detect_language",
    "is_shouting",
    "looks_like_code",
    "tidy",
]
