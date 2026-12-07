"""Fail-closed content intake and durable checkpoint orchestration."""
from __future__ import annotations

from dataclasses import asdict
import hashlib
import json
from typing import Any

from .research import Script, validate_script
from .state import StateStore


class DuplicateContentError(ValueError):
    pass


def script_to_dict(script: Script) -> dict[str, Any]:
    return {
        "id": script.id,
        "title": script.title,
        "questions": [{"question": qa.question, "answer": qa.answer,
                       "claims": [{"text": c.text, "source_ids": list(c.source_ids)} for c in qa.claims]}
                      for qa in script.questions],
        "sources": [{"id": s.id, "kind": s.kind.value, "title": s.title, "url": s.url,
                     "locator": s.locator, "verified": s.verified, "grading": s.grading,
                     "attribution": s.attribution} for s in script.sources],
        "disagreement_note": script.disagreement_note,
    }


class ProductionPipeline:
    """Accept only researcher-verified scripts; later stages resume from persisted checkpoints."""
    def __init__(self, store: StateStore):
        self.store = store

    def accept_script(self, script: Script) -> str:
        job_id = script.id.strip()
        validate_script(script)
        payload = script_to_dict(script)
        fingerprint = hashlib.sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False).encode()).hexdigest()
        content_key = f"long:{fingerprint}"
        if not self.store.create_job(job_id, content_key, "long_video", payload):
            raise DuplicateContentError("This exact script already has a production job")
        self.store.checkpoint(job_id, "research_verified", status="running",
                              output={"research_gate": "passed", "fingerprint": fingerprint})
        return job_id
