# Operations

## Deploy

Nora is one container: FastAPI serves both the API and the built web app.

```bash
docker build -t nora .
```

```bash
docker run -p 8000:8000 --env-file .env \
  --read-only --tmpfs /tmp:size=64m \
  --cap-drop ALL --security-opt no-new-privileges \
  --memory 2g --cpus 2 --pids-limit 200 \
  -v "$PWD/data/handbook.pdf:/app/data/handbook.pdf:ro" -v nora-users:/app/users nora
```

This is the locked-down way to run her, and the one to use wherever others can reach her:

| Option | What it does |
| --- | --- |
| `--read-only`, `--tmpfs /tmp:size=64m` | Nothing in the container can be changed, apart from the list of users and a small scratch folder that is lost when it stops |
| `--cap-drop ALL`, `--security-opt no-new-privileges` | Takes away every special right of Linux, and any way to get one back. Nora also runs as an ordinary user, not as root |
| `--memory 2g`, `--cpus 2`, `--pids-limit 200` | A file made to use up the computer can take only this much of it |

It doesn't close the container's way out to the network, because Nora needs it to reach OpenAI. To limit that too, allow only your OpenAI address in the host's firewall, and the official websites if web search is on.

If it says `refused_to_start`, see **Close the demo account** below. To try the image on your own computer only, change `-p 8000:8000` to `-p 127.0.0.1:8000:8000` and add `-e NORA_HOSTED=false`.

The `nora-users` volume keeps who may sign in when the container is replaced.

`scripts/check_image.sh` builds the image, then checks that it refuses unsafe settings, starts with the same locked-down options, serves the page and lets the right person in. It uses a made-up handbook and needs no key. GitHub runs it for every pull request, so look there to see if the newest version passed.

On a public host:

- **Use HTTPS.** Browsers allow the microphone and camera only on HTTPS or localhost.
- **Set `NORA_ALLOWED_ORIGINS`** to your site, for example `["https://nora.example.com"]`. Other origins are refused.
- **Put the key in the host's secret store** as `OPENAI_API_KEY`, never in the image.
- **Set a spending limit** on the OpenAI project. Nora's own daily cap resets when she restarts, so it is not enough alone.
- **Close the demo account.** Its password is public, so anyone who finds the site could use it and spend your credit. Set `NORA_DEMO_ACCOUNT=false`, or set `NORA_ACCESS_CODE` to a long random code, of at least 12 characters, that everyone must also type. A hosted copy with neither does not start.
- **Say that it is hosted.** The Docker image does this itself. Without Docker, set `NORA_HOSTED=true`. A web address other than localhost in `NORA_ALLOWED_ORIGINS` counts too.
- **Uploads are off.** A hosted copy doesn't take people's own PDFs unless you set `NORA_UPLOADS=true`. Before you do, read [Uploaded PDFs](#uploaded-pdfs).
- **Use long passwords.** They need at least 12 characters on a hosted copy. A shorter one, set on your own computer, stops working there, and the log says `password_too_short_for_hosting`.
- **Know the sign-in limits.** Each visitor gets five tries a minute, and so does each name. Nobody is locked out for longer than that. Sign-ins last 12 hours, are held in memory, and end when Nora restarts.
- **Run one worker.** Sign-ins and jobs waiting for a yes are held in memory, so a second worker wouldn't know about them.
- **Know the rate limits.** They are per IP address and held in memory, so they reset on restart and don't span several workers. Behind a proxy, start uvicorn with `--proxy-headers` and `--forwarded-allow-ips` set to the proxy's address.

### Who may sign in

```bash
.venv/bin/python -m nora.users add NAME
```

It asks for the password without showing it. `password NAME`, `remove NAME` and `list` work the same way. Changes count at once, and end the sessions of anyone removed or given a new password. In Docker, run it inside the container with `docker exec -it CONTAINER python -m nora.users add NAME`.

The names and salted scrypt hashes are in `data/users.json`, or wherever `NORA_USERS_FILE` says. Back it up privately, and never commit it. If it is lost, Nora makes a new one with only the demo account. If it is damaged, nobody can sign in until it is repaired or removed.

Use `GET /api/health` as the health check. `ready` is false when the key is missing.

## Costs

OpenAI prices on December 23, 2026:

| Part | Price |
| --- | --- |
| Typed answer | Under 1 cent when the handbook is cached, about 6 cents when it isn't |
| Question about an uploaded PDF | About a quarter of a cent for a few pages. Just under 100,000 tokens, 21 cents for the first and 1 cent for each one soon after. Above that, about 4 cents, and up to 20 when she looks twice |
| Getting a very long PDF ready to search, once | About 1 cent for 500 pages |
| Reading a letter | About 1 cent for a photo or a page of a PDF. A PDF of 12 pages cost 8 cents and took 4 seconds |
| Reading a scanned or jumbled page of an upload, once | 1 to 3 cents |
| Comparing its sentences with their quotes | Under a tenth of a cent |
| Appeal or appointment job | About 2 cents, for several calls |
| Checking official websites | About 3 cents, including OpenAI's 1 cent search fee |
| Voice | $0.05 a minute, or $0.07 with the camera on |

Loading the handbook costs about 7 cents. It happens at sign-in, or when a signed-in page is opened again, if nobody has used the handbook for 25 minutes. The first question then costs under 1 cent instead of paying for the load itself, so the 7 cents are extra only when nobody asks anything. `NORA_LOAD_EARLY=false` turns it off.

Live sessions end after five minutes, enforced by the server. Change this with `NORA_LIVE_MAX_SECONDS`.

Nora stops calling OpenAI once the day's estimated spending reaches **$5** for everyone together. Change it with `NORA_DAILY_BUDGET_USD`, or use 0 for no cap. Each voice call counts as a full five minutes with the camera on ($0.35), because its real length isn't known until it ends.

## Speed

Measured on December 27, 2026, on a busy computer, with the versions compared taking turns:

| | Without | With |
| --- | --- | --- |
| Handbook loaded early: wait for the first word of a first question, 10 pairs | 0.6 to 2.9 seconds. 4 of 10 took over 1.7 | 0.5 to 0.8 seconds |
| Fast mode: whole answer, 72 pairs | 4.0 seconds for half of them, 0.8 cents each | 3.4 seconds for half of them, 1.5 to 1.9 cents each |

- **Loading early is on.** It removes a wait of 1 to 2 seconds that some first questions have. Later questions are as fast as before.
- **Fast mode is off.** It is OpenAI's quicker service at twice the price. Compared question by question it saved 0.3 seconds on average, give or take 0.3, and the slowest answers stayed slow. `NORA_FAST_MODE=true` turns it on for typed answers and the check of each sentence. The daily limit counts the higher price, but Phoenix doesn't.
- **OpenAI can keep the handbook for 12 hours** instead of 30 minutes, for twice the price of a load. Nora doesn't use that, because loading at sign-in gives the same first answer for less. A question after a break of more than 30 minutes on an open page may wait for a new load.

## Updating packages

`requirements.lock` holds the exact version of every Python package, so each install and Docker build gets the same ones. The command at the top of the file updates it. Run the tests after that.

## When the handbook changes

Tests compare the deadline rules in `deadlines.py` and the appeal address in `appeals.py` with the handbook, and fail if a new edition changes them.

1. Save the new PDF as `data/handbook.pdf` yourself, because the download accepts only the edition it knows. Then run `python -m nora.handbook.ingest`.
2. If it stops at a picture page, re-check `data/chart_transcripts.json` against the new PDF by eye, including `rows`, which says where each age is on the chart. `pictures` says where each picture is, and `lines` must hold only words printed in it, because members can be shown them as quotes. Then update its `handbook_sha256`.
3. Run `pytest`. A failing deadline test means a rule or its wording moved. Read the new page before editing `deadlines.py`.
4. Run `python evals/run.py` and update expected answers that really changed.

## When something breaks

Every reply carries an `X-Request-ID` header that matches a log line. Logs hold timings, token counts and error codes, never what a member said.

| Log or message | Meaning |
| --- | --- |
| `openai_error ... code=incorrect_hostname` | The key needs a regional `OPENAI_BASE_URL` |
| `This OpenAI key can't use the model ...` | Shown at the start. Choose another model with the setting it names |
| `option_left_out` | The model doesn't support an option such as reasoning effort, so Nora goes on without it |
| `handbook_loaded` | OpenAI has the handbook ready for the next question |
| `prompt_not_loaded` | That failed. Nobody was waiting, and the next sign-in tries again |
| `crisis_help_without_model` | Someone may have been in danger while OpenAI couldn't answer. They were shown 911 and 988 |
| `openai_error ... type=RateLimitError` | Out of credit or over a rate limit |
| `users_file_unreadable` | `data/users.json` is damaged or can't be written, so nobody can sign in |
| `refused_to_start reason=demo_account_is_public` | Others can reach this copy, and it has the public demo account open without an access code of at least 12 characters |
| `password_too_short_for_hosting` | Someone's password is right but under 12 characters. Give them a new one with `python -m nora.users password NAME` |
| `job_failed`, `job_crashed` | The agent stopped because of an error. The member was asked to try again |
| `job_retry`, `job_answer_rejected` | The agent's reply failed the checks once, or twice and was withheld |
| `web_search_dropped` | OpenAI searched other words than the member approved, so the result was thrown away |
| "no longer waiting" in a message | More than 15 minutes passed before the member said yes, or Nora restarted |
| `answer_retry` | A draft failed the quote check once |
| `answer_rejected` | It failed twice and was withheld |
| `support_check wrong=1` | The small model found a sentence that its quote doesn't back up, so the draft was sent back |
| `first_draft_kept` | A second try said something wrong, but the first draft only had a small doubt, so the first was shown |
| `rewrite_dropped_a_fact` | A second try fixed a small doubt but lost a date, amount or time limit, so the first draft was shown |
| `disputed_items_left_out` | One line of a list was still wrong after the second try. That line was left out and the rest was shown |
| `support_check_failed attempt=1` | The small model failed or took over 6 seconds. It gets one more try |
| `answer_not_compared shown=quotes_only` | Both tries failed, and the answer was risky. The handbook's own words were shown instead |
| `answer_not_compared shown=unchecked` | Both tries failed, but nothing in the answer was risky. It was shown with a notice |
| `document_refused reason=...` | An uploaded PDF, or a letter that is one, couldn't be used: `not_a_pdf`, `locked`, `damaged`, `no_words`, `too_many_scans`, `garbled`, `too_slow`, `too_many_pages` or `too_long`. The person was told why |
| `document_answer_retry`, `document_answer_rejected` | An answer about an uploaded PDF failed its checks once, or twice and was withheld |
| "limit for uploaded PDFs" in a message | Uploads have used their half of the daily cap. The handbook still works |
| `claims_not_named` | Nobody could say what kinds of fact that answer stated, so it counted as risky |
| `Nora has reached` in a message | The daily cap is spent. It clears at midnight Chicago time |
| An answer that takes over 30 seconds | It is stopped, and the member is asked to try again. Change with `NORA_OPENAI_TIMEOUT_S` |
| `appeal_words_kept_as_written` | The rewrite of a member's reason added something, so their own words were used, or left out if they may be in danger |
| `cached=0` on most answers | The prompt start is changing between requests, which raises cost |

To see where time and money go, or which answers were withheld, use the [Phoenix dashboard](observability.md).

## Uploaded PDFs

Everything about them is in `backend/nora/documents`. They are on when Nora runs on your own computer, and **off on a hosted copy**, because the library that reads PDFs has [known flaws without a fix](privacy-and-security.md#known-gaps). `NORA_UPLOADS=true` or `false` decides it either way. If you turn them on for others, use the locked-down command above, and let in only people you know.

The limits are settings too, in `config.py`: `NORA_MAX_PDF_PAGES`, `NORA_MAX_PDF_CHARACTERS`, `NORA_MAX_PDF_BYTES`, `NORA_WHOLE_PDF_CHARACTERS`, `NORA_FIRST_LOOK_CHARACTERS`, `NORA_SECOND_LOOK_CHARACTERS`, `NORA_PDF_SECONDS` for a page, `NORA_PDF_ALL_SECONDS`, `NORA_PDF_IDLE_S`, `NORA_MAX_SCANNED_PAGES`, `NORA_SCAN_TIMEOUT_S`, `NORA_UPLOADS_PER_HOUR` and `NORA_UPLOADS_BUDGET_SHARE`. For a letter that is a PDF they are `NORA_MAX_LETTER_PAGES` and `NORA_MAX_LETTER_PDF_BYTES`, and it counts against the limit for letters, not uploads. If you change the most pages, bytes, scanned pages or bytes of a letter, change `frontend/src/lib/pdf.ts` as well, which tells people the limits.

Characters are counted as English letters. Digits, Chinese and some other scripts count for more, because they cost more to read. Before raising `NORA_WHOLE_PDF_CHARACTERS`, run `.venv/bin/python evals/uploads.py --size`: a slow first answer is stopped after 30 seconds, and over 272,000 tokens OpenAI charges double. After changing the prompt or the reader, run `.venv/bin/python evals/uploads.py`, and `.venv/bin/python evals/readers.py` to see how much of each hard PDF is still read whole.

**Scanned pages.** A page that is only a picture is drawn in the separate process, and the drawing goes to `NORA_VISION_MODEL` to be copied out, up to 20 pages for each PDF. This is slower and costs more than reading text. If one page fails, the whole upload fails, so nobody asks about a PDF with a hole in it. `scans.py` holds the prompt.

**Jumbled pages.** `layout.py` counts sentences that the plain reading breaks inside a cell or column. The worst pages take the places that scans leave free, and are read again the same way. If a reading fails or has other words than the PDF, the plain text stays, and Nora names the page. `jumbled_pages found=3 put_right=2` in the log says how it went.

**Very long PDFs.** Above `NORA_WHOLE_PDF_CHARACTERS`, `search.py` picks the pages for each question. `long_document_asked pages_read=15 looks=1` is an answer from the first look, and `looks=2` means more pages were needed. `search_by_words_only` means that `NORA_SEARCH_MODEL` could not be used: the search still works, but less well across languages. After changing any of it, run `.venv/bin/python evals/long_pdfs.py --pages` (under 5 cents), and without `--pages` to check the answers too (about $3.50).

Watch for new versions of `pdfplumber`, `pdfminer.six` and `pypdfium2`, which read files from strangers. The texts are held in memory, so they are gone after a restart. The page then sends the PDF again by itself, if its tab is still open.

## Changing what Nora does unasked

Heads-ups are rows in `headsups.py`, and appointment dates are rows in `appointments.py`. Each has its page and exact quote, and a test fails if a quote isn't on that page. Add a case to `evals/proactive.yaml` for a new one. To stop offering web searches, set `NORA_WEB_SEARCH=false`. To change the sites, edit `websearch.py` and the list in `WebCheck.tsx` together.

## The check of each sentence

`answers/support.py` asks a small model whether the cited pages back up each sentence. Change the model with `NORA_SUPPORT_MODEL`, or switch the check off with `NORA_SUPPORT_CHECK=false`. After changing its prompt or model, run `.venv/bin/python evals/run.py support`. It tries right sentences and their wrong twins from `evals/support.yaml`. When you see a mistake that got through, add it there with its right twin.

The check gets two tries of 6 seconds each (`NORA_SUPPORT_TIMEOUT_S`). If both fail, the model that writes answers names the kinds of fact in this one. Code treats deadlines, costs, coverage, who qualifies and approvals as risky, and shows the handbook's own words instead. The list is `RISKY` in `support.py`. An answer whose kinds can't be named is risky too. What a job says is always risky, unless it is a question to the member.

The check starts as soon as the answer is written, while the model still writes its follow-up questions (`answers/early.py`). An early result counts only if the final answer, quotes and facts are exactly the same. If not, the check runs again. To always wait for the whole reply, set `NORA_EARLY_CHECK=false`.

## What answers leave out

No check in code can tell that a fact is missing, so the prompt asks for it and `evals/completeness.py` measures it. After changing the answer prompt or model, run `.venv/bin/python evals/completeness.py tuning 3`. Its answers cost about 40 cents, and grading them a little more. Use `held_out` only for a final result, and never change the prompt because of a question there.

## Changing Nora's fixed sentences

Due dates, warnings and errors are translated in advance. Add or change a sentence in `frontend/src/lib/phrases.json`, then run `.venv/bin/python scripts/translate.py`. It translates only what is new. Corrections made by hand in `translations.ts` are kept.

## Changing models

Models and reasoning effort are settings in `.env` (see `.env.example`). The README lists [which model does what](../README.md#models). Run the accuracy check before and after any change. `spending.py` knows the prices of the usual models only. Any other is counted at a high price, so the daily cap may be reached early until you add it there.
