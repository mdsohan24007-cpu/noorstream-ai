"""Evidence structures and fail-closed content validation.

This module validates supplied references; it does not independently establish that a
reference is authentic. Verification must be performed by a qualified researcher or a
trusted source integration and explicitly recorded before release.
"""
from __future__ import annotations

from dataclasses import dataclass
from enum import StrEnum
import re


class ResearchError(ValueError):
    """Raised when an educational script cannot pass the evidence gate."""


class SourceKind(StrEnum):
    QURAN = "quran"
    TAFSIR = "tafsir"
    HADITH = "hadith"
    HISTORY = "history"
    OTHER = "other"


@dataclass(frozen=True, slots=True)
class Source:
    id: str
    kind: SourceKind
    title: str
    url: str
    locator: str
    verified: bool
    grading: str | None = None
    attribution: str | None = None


@dataclass(frozen=True, slots=True)
class Claim:
    text: str
    source_ids: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class QuestionAnswer:
    question: str
    answer: str
    claims: tuple[Claim, ...]


@dataclass(frozen=True, slots=True)
class Script:
    id: str
    title: str
    questions: tuple[QuestionAnswer, ...]
    sources: tuple[Source, ...]
    disagreement_note: str | None = None
    hook: str = ""
    intro: str = ""
    conclusion: str = ""


_BENGALI_LETTERS = re.compile(r"[\u0980-\u09FF]")


def validate_script(script: Script) -> None:
    """Fail closed unless there are exactly five Bengali Q&As with verified citations."""
    errors: list[str] = []
    if not script.id.strip():
        errors.append("script id is required")
    if len(script.questions) != 5:
        errors.append(f"exactly five question/answer pairs are required (got {len(script.questions)})")
    source_map = {source.id: source for source in script.sources}
    if len(source_map) != len(script.sources):
        errors.append("source IDs must be unique")
    for field, text in [("title", script.title)]:
        if not text.strip() or not _BENGALI_LETTERS.search(text):
            errors.append(f"{field} must contain Bengali text")
    for field, text in (("hook", script.hook), ("intro", script.intro), ("conclusion", script.conclusion)):
        if text and not _BENGALI_LETTERS.search(text):
            errors.append(f"{field} must contain Bengali text")
    for index, qa in enumerate(script.questions, start=1):
        if not qa.question.strip() or not _BENGALI_LETTERS.search(qa.question):
            errors.append(f"question {index} must contain Bengali text")
        elif not qa.question.rstrip().endswith(("?", "？")):
            errors.append(f"question {index} must be a complete question ending in a question mark")
        if not qa.answer.strip() or not _BENGALI_LETTERS.search(qa.answer):
            errors.append(f"answer {index} must contain Bengali text")
        elif not qa.answer.rstrip().endswith((".", "!", "?", "।", "…")):
            errors.append(f"answer {index} must be a complete sentence")
        if not qa.claims:
            errors.append(f"question {index} has no source-backed factual claims")
        for claim in qa.claims:
            if not claim.text.strip():
                errors.append(f"question {index} contains an empty claim")
            if not claim.source_ids:
                errors.append(f"question {index} contains an uncited claim")
            for source_id in claim.source_ids:
                source = source_map.get(source_id)
                if source is None:
                    errors.append(f"question {index} cites unknown source {source_id}")
                elif source.verified is not True:
                    errors.append(f"question {index} cites unverified source {source_id}")
                elif source.kind == SourceKind.HADITH and not (source.grading or "").strip():
                    errors.append(f"Hadith source {source_id} must include an authenticity grading")
                elif source.kind in {SourceKind.QURAN, SourceKind.HADITH} and not source.locator.strip():
                    errors.append(f"scriptural source {source_id} must include a surah/ayah or collection reference")
    for source in script.sources:
        if not source.id.strip() or not source.title.strip() or not source.url.startswith(("https://", "http://")):
            errors.append(f"source {source.id!r} needs an ID, title, and absolute HTTP(S) URL")
    if errors:
        raise ResearchError("Script blocked by research gate: " + "; ".join(errors))
