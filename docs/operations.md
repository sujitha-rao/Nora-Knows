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
- **Set a spending limit** on the OpenAI project. Nora's own daily cap resets when she restarts, so it is not enough alone.
- **Set `NORA_ACCESS_CODE`** to a long random code. Without one, anyone who finds the site can use it. Each visitor gets five tries a minute. Everyone shares the code, so change it and restart to shut someone out. Sign-ins last 12 hours, are held in memory, and end when Nora restarts.
- **Know the rate limits.** They are per IP address and held in memory, so they reset on restart and don't span several workers. Behind a proxy, start uvicorn with `--proxy-headers` and `--forwarded-allow-ips` set to the proxy's address.

Use `GET /api/health` as the health check. `ready` is false when the key is missing.

## Costs

OpenAI prices on December 23, 2026:

| Part | Price |
| --- | --- |
| Typed answer | Under 1 cent when the handbook is cached, about 6 cents when it isn't |
| Voice | $0.05 a minute, or $0.07 with the camera on |

Live sessions end after five minutes, enforced by the server. Change this with `NORA_LIVE_MAX_SECONDS`.

Nora stops calling OpenAI once the day's estimated spending reaches **$5** for everyone together. Change it with `NORA_DAILY_BUDGET_USD`, or use 0 for no cap. Each voice call counts as a full five minutes with the camera on ($0.35), because its real length isn't known until it ends.

## When the handbook changes

Tests compare the deadline rules in `deadlines.py` and the appeal address in `appeals.py` with the handbook, and fail if a new edition changes them.

1. Save the new PDF as `data/handbook.pdf` yourself, because the download accepts only the edition it knows. Then run `python -m nora.handbook.ingest`.
2. If it stops at a picture page, re-check `data/chart_transcripts.json` against the new PDF by eye, including `rows`, which says where each age is on the chart. Then update its `handbook_sha256`.
3. Run `pytest`. A failing deadline test means a rule or its wording moved. Read the new page before editing `deadlines.py`.
4. Run `python evals/run.py` and update expected answers that really changed.

## When something breaks

Every reply carries an `X-Request-ID` header that matches a log line. Logs hold timings, token counts and error codes, never what a member said.

| Log or message | Meaning |
| --- | --- |
| `openai_error ... code=incorrect_hostname` | The key needs a regional `OPENAI_BASE_URL` |
| `This OpenAI key can't use the model ...` | Shown at the start. Choose another model with the setting it names |
| `option_left_out` | The model doesn't support an option such as reasoning effort, so Nora goes on without it |
| `crisis_help_without_model` | Someone may have been in danger while OpenAI couldn't answer. They were shown 911 and 988 |
| `openai_error ... type=RateLimitError` | Out of credit or over a rate limit |
| `answer_retry` | A draft failed the quote check once |
| `answer_rejected` | It failed twice and was withheld |
| `Nora has reached` in a message | The daily cap is spent. It clears at midnight Chicago time |
| An answer that takes over 30 seconds | It is stopped, and the member is asked to try again. Change with `NORA_OPENAI_TIMEOUT_S` |
| `appeal_words_kept_as_written` | The rewrite of a member's reason added something, so their own words were used, or left out if they may be in danger |
| `cached=0` on most answers | The prompt start is changing between requests, which raises cost |

To see where time and money go, or which answers were withheld, use the [Phoenix dashboard](observability.md).

## Changing Nora's fixed sentences

Due dates, warnings and errors are translated in advance. Add or change a sentence in `frontend/src/lib/phrases.json`, then run `.venv/bin/python scripts/translate.py`. It translates only what is new. Corrections made by hand in `translations.ts` are kept.

## Changing models

Models and reasoning effort are settings in `.env` (see `.env.example`). The README lists [which model does what](../README.md#models). Run the accuracy check before and after any change. `spending.py` knows the prices of the usual models only. Any other is counted at a high price, so the daily cap may be reached early until you add it there.
