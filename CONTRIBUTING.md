# Contributing

Thank you for helping. Set Nora up as the [README](README.md#set-up) describes, then work on a branch and open a pull request.

## Before you open a pull request

Run these from the main folder. None of them calls OpenAI.

```bash
.venv/bin/ruff check backend evals scripts && .venv/bin/ruff format --check backend evals scripts && .venv/bin/pytest
```

```bash
cd frontend && npm run build && npx playwright test
```

If you changed a prompt, a model or the quote check, also run `.venv/bin/python evals/run.py`. It costs a few cents. If you changed the voice prompt, run `npm run live-check` in `frontend/` too. Set `NORA_LIVE_PORT` if your own Nora is using port 8000. Say in the pull request how many cases passed before and after.

## House rules

- **Comment every file and function.** Say why, not just what.
- **Test every fix.** Add a test that fails without it. For a wrong answer, add the question to `evals/questions.yaml`.
- **Keep the held-out questions fair.** Never change a prompt because of one in `evals/held_out.yaml` and leave it there. Move it to `questions.yaml` and write a new one, with its answer, before asking Nora.
- **Never let the model work out a date, or show a quote that code hasn't checked.**
- **Keep the agent's hands tied.** Its tools may look up, calculate or draft. Anything that sends, books or saves stays with the member, and drafting waits for their yes.
- **Give every heads-up a page.** Add its exact quote and a case in `evals/proactive.yaml`. Never tune on `proactive_held_out.yaml`.
- **Never commit secrets or personal details.** Keys go in `.env` and sign-ins in `data/users.json`, which Git ignores. Use only made-up letters.
- **Never log what a member says.** Logs and traces hold timings and counts.
- **Keep both sides in step.** If the page and server must change together, raise `API_VERSION` in `backend/nora/main.py` and `frontend/src/lib/api.ts`.
- **Translate fixed sentences.** Add new ones to `frontend/src/lib/phrases.json`, then run `.venv/bin/python scripts/translate.py`. A test fails if you forget.
- **Leave the handbook out.** `data/handbook.pdf` is Aetna's document and isn't covered by our license.

## Where to start

The README lists [where things are](README.md#where-things-are) and the [limitations](README.md#limitations-and-next-steps) most worth fixing.
