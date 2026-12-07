# Configuration and security

## Runtime configuration

Start from `.env.example`, but keep populated environment files out of version control. The application currently reads:

| Variable | Default | Purpose |
|---|---:|---|
| `DAILY_LONG_VIDEO_TARGET` | `3` | Accepted range is 3–5. |
| `SHORTS_PER_LONG` | `2` | Number of Shorts targeted per long video; must be non-negative. |
| `STATE_DB` | `state/noorstream.sqlite3` | SQLite production history and checkpoints. |
| `OUTPUT_DIR` | `output` | Reserved output root for production stages. |
| `PUBLISHING_ENABLED` | `false` | Must remain false until authorized integrations exist and are approved. |
| `PUBLISHING_AUTHORIZED` | `false` | Explicit second safety check; enabling publishing without it is rejected. |
| `AI_PROVIDERS_JSON` | `[]` | Non-secret registry for OpenAI-compatible providers and key environment variable names. |

Provider registry example:

```json
[
  {
    "name": "groq",
    "base_url": "https://api.groq.com/openai/v1",
    "model": "MODEL_ID_CONFIRMED_FOR_YOUR_ACCOUNT",
    "key_envs": ["GROQ_API_KEY_1", "GROQ_API_KEY_2"],
    "enabled": true
  }
]
```

Use only models confirmed to be available for that provider/account; the registry intentionally does not assume model interchangeability. Key value env vars (for example, `GROQ_API_KEY_1`) belong only in GitHub Actions Secrets or a secure runtime secret manager. Provider failover currently supports the OpenAI-compatible chat-completions request contract; providers requiring a different protocol need their own adapter before use. Provider usage logging/quotas are not persisted yet.

## Secrets

Never commit API keys, OAuth access/refresh tokens, Facebook page tokens, or private client JSON. Avoid printing environment values, enabling shell tracing around secrets, or writing full provider exception/body text to logs. Rotate credentials exposed accidentally and review Git history. The current package resolves AI keys per request and redacts provider error details; video upload adapters are not implemented and do not consume upload credentials.

## Publishing boundary

Code-level publishing is disabled and no platform upload module is implemented in this branch. Do not set either publishing flag to true until YouTube/Meta account authorization is explicitly provided, least-privilege scopes have been reviewed, each platform adapter is implemented, and the owner approves a controlled test. An unsuccessful platform must eventually be isolated from the other platform, but this behavior has not yet been built or tested.

## GitHub Actions

The checked-in CI workflow requires only read access and runs unit tests. Add secret variables only when a later implementation actually needs them. Do not grant write permissions to the CI workflow by default.
