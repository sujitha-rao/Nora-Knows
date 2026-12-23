# Operations

## Deploy

Nora is one container: FastAPI serves both the API and the built web app.

```bash
docker build -t nora .
```

```bash
docker run -p 8000:8000 --env-file .env -v "$PWD/data/handbook.pdf:/app/data/handbook.pdf:ro" nora
```

The Dockerfile has not been built yet: Docker was not available where this was written.

On a public host:

- **Use HTTPS.** Browsers allow the microphone and camera only on HTTPS or localhost.
- **Set `NORA_ALLOWED_ORIGINS`** to your site, for example `["https://nora.example.com"]`. Other origins are refused.
- **Put the key in the host's secret store** as `OPENAI_API_KEY`, never in the image.
- **Set a spending limit** on the OpenAI project.
- **Add sign-in** before sharing the link widely. Rate limits are per IP address and held in memory, so they reset on restart and don't span several workers. Behind a proxy, start uvicorn with `--proxy-headers` and `--forwarded-allow-ips` set to the proxy's address.

Use `GET /api/health` as the health check. `ready` is false when the key is missing.

## Costs

OpenAI prices on December 23, 2026:

| Part | Price |
| --- | --- |
| Typed answer | Under 1 cent when the handbook is cached, about 6 cents when it isn't |
| Voice | $0.05 a minute, or $0.07 with the camera on |

Live sessions end after five minutes, enforced by the server. Change this with `NORA_LIVE_MAX_SECONDS`.

## When the handbook changes

Tests compare the deadline rules in `deadlines.py` and the appeal address in `appeals.py` with the handbook, and fail if a new edition changes them.

1. Replace `data/handbook.pdf` and run `python -m nora.handbook.ingest`.
2. If it stops at a picture page, re-check `data/chart_transcripts.json` against the new PDF by eye, then update its `handbook_sha256`.
3. Run `pytest`. A failing deadline test means a rule or its wording moved. Read the new page before editing `deadlines.py`.
4. Run `python evals/run.py` and update expected answers that really changed.

## When something breaks

Every reply carries an `X-Request-ID` header that matches a log line. Logs hold timings, token counts and error codes, never what a member said.

| Log or message | Meaning |
| --- | --- |
| `openai_error ... code=incorrect_hostname` | The key needs a regional `OPENAI_BASE_URL` |
| `openai_error ... type=RateLimitError` | Out of credit or over a rate limit |
| `answer_retry` | A draft failed the quote check once |
| `answer_rejected` | It failed twice and was withheld |
| `cached=0` on most answers | The prompt start is changing between requests, which raises cost |

## Changing models

Models and reasoning effort are settings in `.env` (see `.env.example`). Run the accuracy check before and after any change.
