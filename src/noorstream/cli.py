"""Command-line operations for NoorStream."""
from __future__ import annotations

import argparse
from datetime import date, datetime, timedelta, timezone
import json
import os
from pathlib import Path
import shutil
import sys
from zoneinfo import ZoneInfo

from .config import Settings
from .research import Claim, QuestionAnswer, Script, Source, SourceKind, ResearchError, validate_script
from .state import StateStore
from .scheduling import DailyScheduler


def load_script(path: Path) -> Script:
    data = json.loads(path.read_text(encoding="utf-8"))
    sources_list = []
    for item in data["sources"]:
        if not isinstance(item.get("verified"), bool):
            raise ValueError(f"Source {item.get('id', '<unknown>')} must use true/false for verified")
        sources_list.append(Source(id=item["id"], kind=SourceKind(item["kind"]), title=item["title"],
                                   url=item["url"], locator=item["locator"], verified=item["verified"],
                                   grading=item.get("grading"), attribution=item.get("attribution")))
    sources = tuple(sources_list)
    questions = tuple(QuestionAnswer(
        question=item["question"], answer=item["answer"],
        claims=tuple(Claim(text=claim["text"], source_ids=tuple(claim["source_ids"]))
                     for claim in item["claims"])) for item in data["questions"])
    return Script(id=data["id"], title=data["title"], questions=questions, sources=sources,
                  disagreement_note=data.get("disagreement_note"), hook=data.get("hook", ""),
                  intro=data.get("intro", ""), conclusion=data.get("conclusion", ""))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="noorstream", description="NoorStream production tools")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check-config", help="validate runtime configuration and show tool availability")
    validate = sub.add_parser("validate-script", help="apply the fail-closed five-Q&A evidence gate")
    validate.add_argument("script", type=Path)
    status = sub.add_parser("status", help="list recent production jobs")
    status.add_argument("--limit", type=int, default=30)
    plan = sub.add_parser("plan-day", help="enqueue idempotent production slots for one local calendar day")
    plan.add_argument("--date", type=date.fromisoformat)
    recover = sub.add_parser("recover-stale", help="block stale scheduled jobs; never retries them automatically")
    recover.add_argument("--kind", choices=("scheduled_long_video",), required=True)
    recover.add_argument("--older-than-minutes", type=int, required=True)
    requeue = sub.add_parser("requeue-job", help="make a blocked job retryable after inspecting its artifacts")
    requeue.add_argument("job_id")
    requeue.add_argument("--confirm-manual-review", action="store_true", required=True)
    requeue.add_argument("--max-attempts", type=int, default=3)
    build = sub.add_parser("build-episode", help="build local media for a scholar-approved script; never publishes")
    build.add_argument("script", type=Path)
    build.add_argument("--reviewer-id", required=True)
    build.add_argument("--asset-manifest", action="append", required=True, help="approved Commons license manifest; repeat per image")
    build.add_argument("--asr-model", type=Path, help="pre-downloaded local faster-whisper model directory")
    args = parser.parse_args(argv)
    try:
        if args.command == "check-config":
            settings = Settings.from_env()
            print(json.dumps({"valid": True, "daily_target": settings.daily_long_video_target,
                              "shorts_per_long": settings.shorts_per_long,
                              "publishing_enabled": settings.publishing_enabled,
                              "ffmpeg": bool(shutil.which("ffmpeg")),
                              "ffprobe": bool(shutil.which("ffprobe"))}, indent=2))
        elif args.command == "validate-script":
            validate_script(load_script(args.script))
            print("PASS: five Bengali Q&A pairs and verified source records are present.")
        elif args.command == "status":
            settings = Settings.from_env()
            print(json.dumps(StateStore(settings.state_db).list_jobs(args.limit), ensure_ascii=False, indent=2))
        elif args.command == "plan-day":
            settings = Settings.from_env()
            zone_name = os.getenv("PRODUCTION_TIMEZONE", "Asia/Dhaka")
            scheduler = DailyScheduler(target=settings.daily_long_video_target, timezone_name=zone_name)
            plan_date = args.date or datetime.now(ZoneInfo(zone_name)).date()
            slots = scheduler.enqueue_day(StateStore(settings.state_db), plan_date)
            print(json.dumps([{"slot_id": s.slot_id, "local_time": s.local_time,
                               "timezone": s.timezone_name, "scheduled_at_utc": s.scheduled_at_utc}
                              for s in slots], ensure_ascii=False, indent=2))
        elif args.command == "recover-stale":
            if args.older_than_minutes < 1:
                raise ValueError("older-than-minutes must be positive")
            settings = Settings.from_env()
            cutoff = datetime.now(timezone.utc) - timedelta(minutes=args.older_than_minutes)
            job_ids = StateStore(settings.state_db).recover_stale_jobs(cutoff, kind=args.kind)
            print(json.dumps({"blocked_job_ids": job_ids}, ensure_ascii=False, indent=2))
        elif args.command == "requeue-job":
            settings = Settings.from_env()
            changed = StateStore(settings.state_db).requeue_blocked_job(
                args.job_id, operator_confirmed=args.confirm_manual_review,
                max_attempts=args.max_attempts)
            print(json.dumps({"job_id": args.job_id, "requeued": changed}, ensure_ascii=False))
        elif args.command == "build-episode":
            from .pipeline import ProductionPipeline
            from .scriptwriter import ScriptDraft
            from .subtitles import BengaliSubtitleAligner
            settings = Settings.from_env()
            script = load_script(args.script)
            draft = ScriptDraft(script).approve(args.reviewer_id)
            model_dir = args.asr_model or (Path(os.environ["BENGALI_ASR_MODEL_DIR"])
                                           if os.getenv("BENGALI_ASR_MODEL_DIR") else None)
            if model_dir is None:
                raise ValueError("Specify --asr-model or BENGALI_ASR_MODEL_DIR with a pre-downloaded local model")
            result = ProductionPipeline(StateStore(settings.state_db)).produce_approved_episode(
                draft, asset_manifests=args.asset_manifest, output_dir=settings.output_dir,
                subtitle_aligner=BengaliSubtitleAligner(model_path=model_dir),
                shorts_count=settings.shorts_per_long)
            print(json.dumps({"job_id": result["job_id"], "long_video": result["long_video"],
                              "shorts": result["shorts"], "thumbnail": result["thumbnail"],
                              "subtitles": result["subtitles"], "metadata": {
                                  "title": result["metadata"].title, "description": result["metadata"].description,
                                  "tags": list(result["metadata"].tags)}}, ensure_ascii=False, indent=2))
        return 0
    except (ValueError, RuntimeError, OSError, KeyError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
