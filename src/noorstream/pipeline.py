"""Fail-closed content intake, durable checkpoints and local episode production."""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import re
from typing import Any, Sequence

from .research import Script, validate_script
from .state import StateStore


class DuplicateContentError(ValueError):
    pass


class ProductionError(RuntimeError):
    pass


def script_to_dict(script: Script) -> dict[str, Any]:
    return {
        "id": script.id, "title": script.title,
        "questions": [{"question": qa.question, "answer": qa.answer,
                       "claims": [{"text": c.text, "source_ids": list(c.source_ids)} for c in qa.claims]}
                      for qa in script.questions],
        "sources": [{"id": s.id, "kind": s.kind.value, "title": s.title, "url": s.url,
                     "locator": s.locator, "verified": s.verified, "grading": s.grading,
                     "attribution": s.attribution} for s in script.sources],
        "disagreement_note": script.disagreement_note, "hook": script.hook,
        "intro": script.intro, "conclusion": script.conclusion,
    }


def _locate_phrase(words, phrase: str, start_at: int, *, max_error_rate: float = .25) -> tuple[int, int]:
    """Approximate-align a Q&A phrase to the ASR word stream; fail closed if ambiguous/poor."""
    from .subtitles import _normalize
    expected = _normalize(phrase)
    actual = [_normalize(word.text)[0] for word in words if _normalize(word.text)]
    source_to_word = [i for i, word in enumerate(words) if _normalize(word.text)]
    if not expected or start_at >= len(actual):
        raise ProductionError("Could not locate a complete Q&A in the recognized narration")
    source = actual[start_at:]
    # Subsequence edit-distance: free leading ASR words, penalized omissions/insertions/substitutions.
    previous = [0] * (len(source) + 1)
    back: list[list[str]] = []
    for i, token in enumerate(expected, 1):
        row = [i] + [0] * len(source)
        ops = ["I"] + [""] * len(source)
        for j, candidate in enumerate(source, 1):
            options = ((previous[j] + 1, "D"), (row[j-1] + 1, "I"),
                       (previous[j-1] + (token != candidate), "M"))
            row[j], ops[j] = min(options, key=lambda pair: pair[0])
        previous = row
        back.append(ops)
    end = min(range(1, len(previous)), key=lambda j: (previous[j], j))
    errors = previous[end]
    if errors / len(expected) > max_error_rate:
        raise ProductionError("Q&A boundaries do not match the Bengali speech recognition; Shorts are held")
    i, j = len(expected), end
    while i and j:
        op = back[i-1][j]
        if op == "M":
            i -= 1; j -= 1
        elif op == "D":
            i -= 1
        else:
            j -= 1
    first_local = j
    first = start_at + first_local
    last = start_at + end - 1
    return source_to_word[first], source_to_word[last] + 1


class ProductionPipeline:
    """Accept evidence-approved scripts and produce local media without publishing."""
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

    def produce_approved_episode(self, draft, *, asset_manifests: Sequence[str | Path],
                                 output_dir: str | Path, subtitle_aligner,
                                 voice_config=None, shorts_count: int = 2) -> dict[str, Any]:
        """Build one fully-reviewed episode package. Publishing is intentionally separate.

        Requires a ScriptDraft approved by an allowlisted scholar and Commons manifests
        approved by allowlisted footage reviewers. Any stage failure leaves the job failed
        with completed artifacts/checkpoints retained. Queue-level retry/resume is not implied.
        """
        from .audio import normalize_voice
        from .cinematic import CinematicConfig, render
        from .footage import FootageError
        from .media import audio_duration, probe, validate_long, validate_short
        from .scriptwriter import ScriptDraft
        from .seo import build_metadata
        from .shorts import QASegment, create as create_short
        from .subtitles import TimedWord, words_to_srt
        from .thumbnails import generate as generate_thumbnail
        from .voice import VoiceConfig, synthesize

        if not isinstance(draft, ScriptDraft):
            raise ProductionError("Only an approved ScriptDraft may enter production")
        script = draft.require_approved()
        validate_script(script)
        if not 0 <= shorts_count <= 5:
            raise ValueError("shorts_count must be between 0 and 5")
        if len(asset_manifests) < 1:
            raise ProductionError("At least one individually reviewed Commons asset is required")
        visuals: list[Path] = []
        for manifest_path in asset_manifests:
            manifest_file = Path(manifest_path)
            try:
                manifest = json.loads(manifest_file.read_text(encoding="utf-8"))
                image = manifest_file.parent / manifest["local_file"]
                digest = hashlib.sha256(image.read_bytes()).hexdigest()
                trusted_footage_reviewers = {value.strip().casefold() for value in
                    os.getenv("FOOTAGE_APPROVER_IDS", "").split(",") if value.strip()}
                if (manifest.get("review_state") != "approved_for_video" or
                    manifest.get("may_use_in_video") is not True or
                    manifest.get("source_provider") != "Wikimedia Commons" or
                    not manifest.get("review_note", "").strip() or
                    str(manifest.get("reviewed_by", "")).casefold() not in trusted_footage_reviewers or
                    digest != manifest.get("sha256")):
                    raise ProductionError("A visual asset is not approved or its license checksum has changed")
                visuals.append(image)
            except ProductionError:
                raise
            except (OSError, ValueError, KeyError, TypeError):
                raise ProductionError("A Commons license manifest is invalid or its image is missing") from None

        job_id = self.accept_script(script)
        root = Path(output_dir) / job_id
        stage = "narration"
        try:
            root.mkdir(parents=True, exist_ok=True)
            narration_text = "\n".join([script.hook, script.intro] +
                [f"প্রশ্ন: {qa.question}\nউত্তর: {qa.answer}" for qa in script.questions] + [script.conclusion])
            narration_text = "\n".join(line for line in narration_text.splitlines() if line.strip())
            voice_path = synthesize(narration_text, root / "narration.mp3", config=voice_config or VoiceConfig())
            self.store.checkpoint(job_id, "voice_synthesized", output={"voice": str(voice_path)})
            stage = "audio_normalization"
            normalized = normalize_voice(voice_path, root / "narration.wav")
            duration = audio_duration(normalized)
            if not 300 <= duration <= 420:
                raise ProductionError(f"Narration is {duration:.1f}s; approved script must produce 300–420s without padding")
            self.store.checkpoint(job_id, "voice_duration_validated", output={"voice_duration_seconds": duration})
            stage = "subtitles"
            expected_text = narration_text
            aligned = subtitle_aligner.transcribe_words(normalized, expected_text)
            subtitle_path = root / "subtitles.srt"
            subtitle_path.write_text(words_to_srt(aligned.words), encoding="utf-8")
            self.store.checkpoint(job_id, "subtitles_aligned", output={"subtitles": str(subtitle_path),
                                  "recognized_script_wer": aligned.word_error_rate})
            stage = "metadata_and_thumbnail"
            cited_sources = {source.id: source for source in script.sources}
            referenced_ids = {source_id for qa in script.questions for claim in qa.claims for source_id in claim.source_ids}
            citations = [cited_sources[source_id] for source_id in sorted(referenced_ids)]
            description = ("এই ভিডিওতে পাঁচটি ইসলামি প্রশ্নের উত্তর দেওয়া হয়েছে।\n\nতথ্যসূত্র:\n" +
                           "\n".join(f"{source.title} — {source.locator or 'সূত্র'}: {source.url}" for source in citations))
            metadata = build_metadata(script.title, description,
                ("ইসলাম", "বাংলা ইসলাম", "ইসলামি শিক্ষা", "প্রশ্নোত্তর"))
            thumbnail = generate_thumbnail(visuals[0], script.title, root / "thumbnail.jpg")
            self.store.checkpoint(job_id, "metadata_and_thumbnail_ready", output={"thumbnail": str(thumbnail)})
            stage = "long_render"
            long_video = root / "long-video.mp4"
            render(visuals, normalized, subtitle_path, long_video, duration=duration,
                   config=CinematicConfig(title=script.title))
            validate_long(probe(long_video))
            self.store.checkpoint(job_id, "long_video_rendered", output={"long_video": str(long_video)})

            shorts: list[str] = []
            if shorts_count:
                stage = "shorts"
                recognized_words = [word for word in aligned.words if re.search(r"[\w\u0980-\u09FF]", word.text)]
                cursor = 0
                located = []
                for qa in script.questions:
                    left, right = _locate_phrase(recognized_words, qa.question + " " + qa.answer, cursor)
                    cursor = right
                    start_time, end_time = recognized_words[left].start, recognized_words[right - 1].end
                    if 3 <= end_time - start_time <= 90:
                        located.append((qa, left, right, start_time, end_time))
                selected = sorted(located, key=lambda row: (row[4] - row[3], row[0].question), reverse=True)[:shorts_count]
                if len(selected) < shorts_count:
                    raise ProductionError(f"Only {len(selected)} complete Q&A segments fit the 3–90s Reel duration")
                source_map = {source.id: source for source in script.sources}
                for index, (qa, left, right, start_time, end_time) in enumerate(selected, 1):
                    local_words = [TimedWord(word.text, max(0, word.start - start_time), word.end - start_time)
                                   for word in recognized_words[left:right]]
                    short_subtitles = root / f"short-{index}.srt"
                    short_subtitles.write_text(words_to_srt(local_words), encoding="utf-8")
                    q_sources = sorted({sid for claim in qa.claims for sid in claim.source_ids})
                    sources_text = "\n".join(f"সূত্র: {source_map[sid].title} {source_map[sid].locator} {source_map[sid].url}"
                                               for sid in q_sources)
                    short_meta = build_metadata(qa.question[:95], qa.answer + "\n\n" + sources_text,
                        ("ইসলাম", "বাংলা ইসলাম", "ইসলামি প্রশ্ন"))
                    short_path = root / f"short-{index}.mp4"
                    segment = QASegment(start_time, end_time, qa.question, qa.answer, short_meta.title,
                                        short_meta.description, "; ".join(source_map[sid].url for sid in q_sources))
                    create_short(long_video, segment, short_subtitles, short_path)
                    validate_short(probe(short_path), min_seconds=3, max_seconds=90)
                    shorts.append(str(short_path))
            self.store.checkpoint(job_id, "episode_media_complete", status="complete",
                                  output={"shorts": shorts, "metadata": {"title": metadata.title,
                                          "description": metadata.description, "tags": list(metadata.tags)},
                                          "reviewed_visuals": [str(p) for p in visuals], "publishing": "not_attempted"})
            return {"job_id": job_id, "long_video": str(long_video), "shorts": shorts,
                    "thumbnail": str(thumbnail), "subtitles": str(subtitle_path), "metadata": metadata}
        except Exception as exc:
            self.store.fail(job_id, stage, f"Production error ({type(exc).__name__})")
            raise
