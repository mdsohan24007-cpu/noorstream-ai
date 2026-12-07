# NoorStream AI

Safety-first Bengali Islamic video-production automation. The project starts from a small repository and is being built in independently testable modules. Islamic accuracy and explicit publishing authorization take precedence over throughput.

## Current implementation

This branch currently contains a Python 3.11+ package with environment configuration, a fail-closed evidence model for exactly five Bengali Q&A pairs, SQLite job/checkpoint storage and content fingerprint duplicate prevention, configurable OpenAI-compatible provider/key failover, FFprobe-based long/Short output validation, a CLI, unit tests, and a GitHub Actions test workflow.

This is an **in-progress foundation**, not yet a complete video-production or publishing system. It does not currently generate verified Islamic research, Bengali speech, footage, subtitles, thumbnails, finished videos, or uploads. No authorized YouTube or Facebook account has been connected or tested. Publishing remains disabled by default and must not be enabled until the account owner authorizes it and a controlled test is approved.

## Quick start

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e .
noorstream check-config
python -m unittest discover -s tests -v
```

`.env.example` is a reference template only; the current package reads variables from the process environment and does not automatically load `.env` files.

Use `noorstream validate-script path/to/script.json` to run the evidence gate. The required JSON shape is described in `docs/script-format.md`. Do not treat a `verified: true` flag as proof on its own: a qualified reviewer or a trustworthy verification integration must establish that status and preserve its source records.

## Safety defaults

- Publishing is off by default. `PUBLISHING_ENABLED=true` is rejected unless `PUBLISHING_AUTHORIZED=true` is also set. This software guard is not a substitute for the user's explicit authorization or platform OAuth consent.
- Credentials are read from environment variables at point of use; never add secrets to Git, sample files, issue text, logs, or artifacts.
- Failed or incomplete citations block script acceptance; hadith sources require an explicit authenticity grading and source locator.
- Never use YouTube as a footage source. Footage ingestion and license review are not implemented yet.
- Do not claim a module works end-to-end before its real integration test has passed.

## Development

See [configuration and security](docs/configuration.md), [script data contract](docs/script-format.md), and [implementation status](docs/implementation-status.md). Tests use Python's standard `unittest`; CI runs them on push and pull requests.
