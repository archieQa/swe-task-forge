"""Language registry. A task's language is decided by the test files its commit touched."""

from __future__ import annotations

from forge.languages.base import Language, TestCommand
from forge.languages.golang import Go
from forge.languages.python import Python

REGISTRY: dict[str, Language] = {lang.name: lang for lang in (Python(), Go())}


def get(name: str) -> Language:
    try:
        return REGISTRY[name]
    except KeyError:
        raise ValueError(f"unknown language {name!r}; known: {sorted(REGISTRY)}") from None


def detect(paths: list[str]) -> Language | None:
    """The language that owns the most test files among `paths`."""
    counts = {
        lang: sum(1 for p in paths if lang.owns(p) and lang.is_test_file(p))
        for lang in REGISTRY.values()
    }
    best = max(counts, key=lambda lang: counts[lang])
    return best if counts[best] else None


__all__ = ["REGISTRY", "Language", "TestCommand", "detect", "get"]
