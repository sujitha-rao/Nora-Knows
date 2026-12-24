# Observability

Nora can record each step she takes and show it in [Arize Phoenix](https://arize.com/docs/phoenix), running on your own computer. It is optional and off by default.

## Open the dashboard

In VS Code, choose **Run Nora with the Phoenix dashboard** in the Run and Debug panel, then press the green arrow. Or run:

```bash
.venv/bin/python -m nora --trace
```

Nora opens at <http://localhost:8000> and Phoenix at <http://localhost:6006>. The first run installs Phoenix into `.phoenix/`, which takes about a minute and 800 MB. Both stop together.

To look at earlier traces without starting Nora:

```bash
.venv/bin/python -m nora.dashboard
```

## What to look at

Open **Tracing**, then **nora-knows**.

| To see | Go to |
| --- | --- |
| Every step of one answer, with time, tokens and cost | Click any **Answer a question** |
| One person's whole conversation, typed and spoken | **Sessions** |
| Cost, speed and errors over time | **Metrics** |
| Withheld answers | Filter by `attributes['nora']['withheld'] == True` |
| Answers that needed a second try | Filter by `attributes['nora']['attempts'] == 2` |
| Anything that failed | Filter by `status_code == 'ERROR'` |
| The log line for a step | Match `nora.request_id` with `id=` in Nora's log |

## What is recorded

| Step | What it shows |
| --- | --- |
| Answer a question | Outcome, number of tries, citations, whether it was withheld |
| Draft an answer, Fix the draft | Model, tokens, cached tokens, cost |
| Check quotes and details | How many problems the check found. Red if any |
| Read a letter, Read the photo | Whether it was readable, the kind of letter, and whether the member won |
| Work out due dates | Time only |
| Write an appeal letter | Whether the member's own words were kept because the rewrite added a number, and whether they may be in danger |
| Voice call | Length, camera time, how it ended, tools used, estimated voice cost |

Voice and camera go straight from the browser to OpenAI, so Nora's server can't see inside a call. When a call ends, the browser sends the numbers above and nothing that was said. If the browser crashes, that report is lost.

Phoenix prices tokens, not minutes. The cost of voice is therefore on the call itself, as `nora.estimated_voice_cost_usd`, and is not in Phoenix's totals.

## Privacy

- **No words by default.** Questions, answers, letters, dates and error messages are left out. Only facts named in `FACTS` in [`tracing.py`](../backend/nora/tracing.py) can be recorded, and a test sends a secret through every route to prove that none of it is kept.
- **Made-up test data.** `NORA_TRACE_CONTENT=true` also records the words. It works only when Phoenix is on the same computer. Photos are never recorded.
- **Local only.** Phoenix listens on this computer, with telemetry and outside requests switched off. Traces older than 7 days are deleted once a week.
- **Delete everything** by closing Phoenix and deleting `.phoenix/data`.

## Trace the accuracy check

With the dashboard running, this records every test question under **nora-evals**. The questions are made up, so it is safe to include their words.

```bash
NORA_TRACING=true NORA_TRACE_CONTENT=true .venv/bin/python evals/run.py
```

When a case fails, its **Judge a failed case** step shows the AI judge's ruling and reason.

## Add a step

```python
with step("Name of the step", "TOOL") as trace:
    result = do_the_work()
    trace.note(problems=len(result.problems))
```

New facts must be added to `FACTS` first. Never add one that could hold something a member said.

## Why Phoenix

It runs on one computer without Docker or an account, and it understands model calls, tokens and prices. LangSmith's usual setup sends traces to LangChain's cloud. Nora sends standard OpenTelemetry data, so another tool can replace Phoenix by changing `NORA_TRACE_URL`. Phoenix's licence, Elastic License 2.0, is free for this use but does not allow selling Phoenix itself as a hosted service.
