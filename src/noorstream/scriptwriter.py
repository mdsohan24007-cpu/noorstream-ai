"""Evidence-constrained Bengali script drafting with an explicit scholar-review hold.

The configured LLM may phrase claims only from retrieved source material and may only
cite IDs in that material. Output is still a draft: retrieval validates references,
not interpretation or the semantic match of every paraphrase. No API is called until
``draft`` is explicitly invoked and a provider/key is configured.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
import json
import os
import re
from typing import Any, Protocol, Sequence

from .providers import ProviderManager
from .research import Claim, QuestionAnswer, ResearchError, Script, Source, SourceKind, validate_script
from .verification import VerifiedHadith, VerifiedQuranPassage


class ScriptGenerationError(RuntimeError):
    pass


class Completer(Protocol):
    def complete(self, prompt: str, **kwargs: Any) -> Any: ...


@dataclass(frozen=True, slots=True)
class ScriptDraft:
    script: Script
    status: str = "review_required"
    reviewer_id: str | None = None
    reviewed_at: str | None = None

    def approve(self, reviewer_id: str) -> "ScriptDraft":
        if not reviewer_id.strip():
            raise ValueError("A reviewer identifier is required")
        trusted = {value.strip().casefold() for value in os.getenv("APPROVED_SCHOLAR_IDS", "").split(",") if value.strip()}
        if not trusted or reviewer_id.strip().casefold() not in trusted:
            raise ResearchError("Reviewer is not in the configured trusted-scholar allowlist")
        validate_script(self.script)
        return ScriptDraft(self.script, "approved", reviewer_id.strip(), datetime.now(timezone.utc).isoformat())

    def require_approved(self) -> Script:
        if self.status != "approved" or not self.reviewer_id or not self.reviewed_at:
            raise ResearchError("Generated script is held until an authorized scholarly reviewer approves it")
        trusted = {value.strip().casefold() for value in os.getenv("APPROVED_SCHOLAR_IDS", "").split(",") if value.strip()}
        if not trusted or self.reviewer_id.strip().casefold() not in trusted:
            raise ResearchError("Script approval is not from a currently configured trusted scholar")
        return self.script


def _source_payload(source: Source, text: str) -> dict[str, Any]:
    return {"id": source.id, "kind": source.kind.value, "title": source.title,
            "url": source.url, "locator": source.locator, "grading": source.grading,
            "verified": source.verified, "attribution": source.attribution, "source_text": text}


def _evidence_items(evidence: Sequence[VerifiedQuranPassage | VerifiedHadith]) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for record in evidence:
        if isinstance(record, VerifiedQuranPassage):
            items.append(_source_payload(record.source,
                f"Arabic: {record.arabic_text}\nVerified Bengali translation: {record.translation_text}"))
        elif isinstance(record, VerifiedHadith):
            if not record.grades:
                continue
            grade_text = "; ".join(f"{grade.grade} ({grade.graded_by})" for grade in record.grades)
            language_text = "\n".join(f"{lang}: {text}" for lang, text in record.language_texts)
            items.append(_source_payload(record.source, f"Hadith texts:\n{language_text}\nSource grades: {grade_text}"))
        else:
            raise TypeError("Only retrieved Quran passages and graded Hadith records are accepted")
    return items


class BengaliScriptWriter:
    def __init__(self, provider: Completer | None = None):
        self.provider = provider or ProviderManager.from_env()

    def draft(self, topic: str, evidence: Sequence[VerifiedQuranPassage | VerifiedHadith], *, script_id: str) -> ScriptDraft:
        if not topic.strip() or not script_id.strip():
            raise ValueError("topic and script_id are required")
        source_records = _evidence_items(evidence)
        if not source_records:
            raise ScriptGenerationError("No retrieved, graded evidence is available; script generation is held")
        source_map = {record["id"]: record for record in source_records}
        if any(record["verified"] is not True for record in source_records):
            raise ScriptGenerationError("At least one evidence record is not verified; script generation is held")
        prompt = (
            "Write a Bengali Islamic educational script draft using ONLY the evidence JSON below. "
            "Never invent a Quran quotation, translation, hadith, grading, narrator, event, or fact. "
            "Do not add a source ID not present in the evidence. If evidence is insufficient for five useful "
            "questions, return an error rather than filling gaps. Produce exactly five interesting Q&A items. "
            "Keep each answer plain Bengali, distinguish disagreements in disagreement_note, and paraphrase "
            "rather than presenting a translation as an exact quotation. All fields must be Bengali except IDs. "
            "Return strict JSON only with keys title, hook, intro, questions, conclusion, disagreement_note. "
            "Each questions item has question, answer, claims; each claim has text and source_ids. "
            "Every question and answer must be supported by one or more evidence source IDs. The result is a "
            "draft requiring human scholarly review.\n"
            f"Topic: {topic}\nEvidence: {json.dumps(source_records, ensure_ascii=False)}"
        )
        try:
            response = self.provider.complete(prompt)
            raw = response.text if hasattr(response, "text") else str(response)
            payload = json.loads(raw.strip())
            if set(payload) - {"title", "hook", "intro", "questions", "conclusion", "disagreement_note"}:
                raise ScriptGenerationError("Generated script contains unexpected top-level fields")
            questions = []
            for item in payload["questions"]:
                claims = tuple(Claim(str(claim["text"]), tuple(str(x) for x in claim["source_ids"]))
                               for claim in item["claims"])
                if any(source_id not in source_map for claim in claims for source_id in claim.source_ids):
                    raise ScriptGenerationError("Generated script cited a source outside the retrieved evidence set")
                questions.append(QuestionAnswer(str(item["question"]), str(item["answer"]), claims))
            script = Script(
                id=script_id, title=str(payload["title"]), questions=tuple(questions),
                sources=tuple(Source(
                    id=item["id"], kind=SourceKind(item["kind"]), title=item["title"], url=item["url"],
                    locator=item["locator"], verified=item["verified"], grading=item.get("grading"),
                    attribution=item.get("attribution")) for item in source_records),
                disagreement_note=payload.get("disagreement_note"), hook=str(payload.get("hook", "")),
                intro=str(payload.get("intro", "")), conclusion=str(payload.get("conclusion", "")))
            validate_script(script)
            return ScriptDraft(script)
        except ScriptGenerationError:
            raise
        except (ValueError, KeyError, TypeError, ResearchError) as exc:
            raise ScriptGenerationError(f"Generated script failed evidence/schema validation ({type(exc).__name__})") from None
        except Exception as exc:
            raise ScriptGenerationError(f"Script provider failed ({type(exc).__name__}); no draft was accepted") from None
