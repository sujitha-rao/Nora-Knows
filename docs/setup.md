# Set up Nora

You need Python 3.12, Node 20 or later, and an OpenAI API key. The [models](setup.md#models) can be changed if your key can't use the usual ones.

1. Install the code.

   ```bash
   python3 -m venv .venv && .venv/bin/pip install -c requirements.lock -e ".[dev]"
   ```

   ```bash
   cd frontend && npm install && npm run build
   ```

2. Copy `.env.example` to `.env` and paste in your key. Git ignores `.env`. If OpenAI reports a regional hostname error, set `OPENAI_BASE_URL` as the example shows.
3. Get the handbook. It isn't in this repo because it is Aetna's document. This downloads it, checks that it is the right edition, and prepares it.

   ```bash
   .venv/bin/python -m nora.handbook.ingest
   ```

   On December 23, 2026, Aetna's site refused downloads by programs, so you will probably need to save the [handbook PDF](https://www.aetnabetterhealth.com/content/dam/aetna/medicaid/illinois/pdf/ABHIL_Member_Handbook.pdf) with your browser. Then give the command its place:

   ```bash
   .venv/bin/python -m nora.handbook.ingest ~/Downloads/ABHIL_Member_Handbook.pdf
   ```

4. Start Nora at <http://localhost:8000>.

   ```bash
   .venv/bin/uvicorn nora.main:app --port 8000
   ```

In VS Code, open this folder and press F5 (or Fn+F5) instead. That starts Nora and opens the browser. If an older copy is still running, it is replaced.

To also see what Nora does at each step, choose **Run Nora with the Phoenix dashboard** instead. See [observability](observability.md).

For frontend work, also run `npm run dev` in `frontend/` and open <http://localhost:5173>.

## Models

Every model is a setting in `.env`. When Nora starts, she checks that your key can use each one. If it can't, the log names the model, what won't work without it, and the setting to change.

| Setting | Usual model | Used for |
| --- | --- | --- |
| `NORA_ANSWER_MODEL` | `gpt-6.2-sol` | Typed answers and appeal letters |
| `NORA_VISION_MODEL` | `gpt-6.2-sol` | Reading photos of letters |
| `NORA_SUPPORT_MODEL` | `gpt-6-luna` | Comparing each sentence with its quote |
| `NORA_LIVE_MODEL` | `gpt-live-1.2` | Voice and camera |
| `NORA_LIVE_BACKEND_MODEL` | `gpt-6-luna` | Choosing tools during a call |
| `NORA_JUDGE_MODEL` | `gpt-6.2-astra` | Reviewing failed accuracy checks only |

Older models work for answers too: options they don't support are left out. With `gpt-4.1` answering, Nora passed 15 of 15 held-out questions in one run.

## Who can sign in

The first start creates `data/users.json` with only the demo account. Git and Docker ignore the file, and it holds salted hashes, never passwords. To add someone, run this and type their password when asked:

```bash
.venv/bin/python -m nora.users add NAME
```

Use `password`, `remove` or `list` in place of `add` to manage them. Changes work at once, and removing someone or changing their password signs them out.

A copy that others can reach is stricter. Nora won't start there while the demo account is open to all, because its password is public: set `NORA_DEMO_ACCOUNT=false`, or a `NORA_ACCESS_CODE` of at least 12 characters. Passwords need 12 characters there too, instead of 4. See [Operations](operations.md#deploy).
