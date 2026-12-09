# NoorStream AI

NoorStream AI is a safety-first Bengali Islamic video production system under active development. It is not production-ready. Islamic source fidelity and trusted human review take precedence over automation speed.

## Current capabilities

The Python package includes Quran Foundation and Sunnah.com retrieval adapters, an evidence-limited Bengali script drafter that remains held for review, a trusted-reviewer approval gate, Commons image retrieval with license/provenance manifests and a separate human approval gate, Bengali-first Edge TTS, optional local Bengali word-timed subtitles, FFmpeg audio normalization, a Full HD landscape renderer, vertical Q&A clip generation, thumbnails, Bengali metadata checks, YouTube and Facebook Page upload adapters, and a Dhaka-time scheduler. SQLite stores jobs, stage checkpoints and confirmed publication results. YouTube and Page Reels have separate guarded adapters; platform attempts can be isolated.

`ProductionPipeline.produce_approved_episode()` is a local media build path for a pre-approved script and license-reviewed Commons images. It enforces narration duration, subtitle agreement, long-video geometry/duration and Short aspect ratio/duration. It does not publish. It requires a pre-downloaded local faster-whisper model and configured TTS. No true full 5–7 minute narration/render or credentialed platform upload acceptance test has been run in this workspace.

## Important limits

A Quran API lookup confirms the requested verse key and translation record; it does not validate a script's religious interpretation. Sunnah lookup retains returned grading labels but does not reconcile scholarly grading disagreement. All generated scripts remain held for scholarly review. Approval depends on protected `APPROVED_SCHOLAR_IDS` configuration; this package has no authenticated reviewer dashboard, so configuring an allowlist alone is not identity verification.

Commons support currently retrieves **images only**. A reviewer must check source/license metadata and subject context and explicitly approve each asset. There is no free stock video provider integration. Edge TTS is an external service; sending narration to it may disclose script text to that provider. The optional subtitle aligner runs locally and requires an already downloaded model directory.

The daily scheduler can plan slots and execute a supplied callable, but no production worker, GitHub Actions schedule, mobile management app, credentials bootstrap, or automatic retry/resume across media stages is configured. YouTube OAuth acquisition is not implemented. Facebook Reels use Meta's three-phase upload flow, but resumable Reels transfer recovery and scheduled Reels are not implemented. Do not turn on publishing until the owner authorizes both platforms, supplies credentials, and approves a controlled test on each platform.

## Quick start

```bash
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -e '.[test,voice,asr]'
noorstream check-config
python -m unittest discover -s tests -v
```

FFmpeg/FFprobe and a Bengali-capable Noto font are required for media rendering. Download a compatible multilingual faster-whisper model separately and configure its local directory; the subtitle code never downloads it automatically. Check `docs/configuration.md` for external API and reviewer settings. `.env.example` is a variable-name template; the application reads process environment variables and does not load `.env` files automatically.

Use `noorstream validate-script path/to/script.json` to apply the five-Q&A evidence structure. `verified: true` is not proof by itself. See [the script data contract](docs/script-format.md), [configuration and security](docs/configuration.md), [implementation status](docs/implementation-status.md), and [API research notes](docs/research-sources.md).

## Safety defaults

- Upload adapters require both an explicit feature flag and independent owner authorization; both default to false.
- Never commit API keys, OAuth tokens, page access tokens or client JSON. Keep them in a secret manager or protected runtime environment.
- Never ingest YouTube videos as footage. Image manifests preserve source/license/attribution and a checksum.
- Do not portray illustrative images as real historical documentation. Add a truthful context review note for every approved asset.
- Do not claim a feature is production-ready until its real integration and acceptance tests pass.

## Development

The initial implementation was merged to `main` in PR #1. Operational follow-up is on the pushed branch `feature/noorstream-ops-recovery`; [open a pull request](https://github.com/mdsohan24007-cpu/noorstream-ai/pull/new/feature/noorstream-ops-recovery) to review it. CI runs tests only. Automatic publishing and scheduled GitHub Actions execution are not enabled.
