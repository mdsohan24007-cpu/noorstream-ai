"""Command-line operations for NoorStream."""
from __future__ import annotations

import argparse
import json
from pathlib import Path
import shutil
import sys

from .config import Settings
from .research import Claim, QuestionAnswer, Script, Source, SourceKind, ResearchError, validate_script
from .state import StateStore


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
                  disagreement_note=data.get("disagreement_note"))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="noorstream", description="NoorStream production tools")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("check-config", help="validate runtime configuration and show tool availability")
    validate = sub.add_parser("validate-script", help="apply the fail-closed five-Q&A evidence gate")
    validate.add_argument("script", type=Path)
    status = sub.add_parser("status", help="list recent production jobs")
    status.add_argument("--limit", type=int, default=30)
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
        return 0
    except (ValueError, RuntimeError, OSError, KeyError, json.JSONDecodeError) as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
