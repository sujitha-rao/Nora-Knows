# Nora Knows

Nora is a guide to the Aetna Better Health of Illinois member handbook that you can type to, talk to, or show a letter to. Hold a denial letter up to the camera and Nora reads it, works out your appeal dates, and opens the handbook at the sentence that proves them.

This is an independent demo. It is not run by Aetna, and it is not legal or medical advice.

<!-- DEMO VIDEO: replace the line below with [Watch the demo](your link) once it is recorded. -->
**Demo video:** coming soon.

![Nora reads a made-up denial letter, shows two due dates, and highlights the rule on page 44 of the handbook](docs/images/letter.png)

| Numbered markers point to the exact lines | Charts that are pictures work too |
| --- | --- |
| ![An answer with numbered markers beside the highlighted handbook page](docs/images/answer.png) | ![An answer about an 8 year old with that row of the screening chart highlighted](docs/images/chart.png) |

Nora opens with a sign-in page of her own. **Continue as demo member** is all it takes, and it never asks for a real member ID or password.

<img src="docs/images/sign-in.png" alt="The Nora Knows sign-in page, with a Continue as demo member button and a line saying it is not Aetna's website" width="600">

## What makes it different

- **One conversation, three ways in.** Typing, live voice and camera share the same history and the same answers.
- **Every answer is checked.** Code confirms that each quote exists in the handbook, corrects the page number, and rejects phone numbers, dollar amounts and emails that nothing backs up. An answer that fails twice is withheld.
- **Proof beside each claim.** Small numbered markers open the page at the exact line.
- **From a denial letter to an appeal.** Nora reads the letter, works out the due dates and drafts the appeal. The member edits it and sends it.
- **Point at the page.** Click a sentence, or drag across any words, and ask what they mean, by typing or by voice.
- **Fifteen languages.** Members can write in any language, or pick one for every answer, due date and warning. Quotes stay in the handbook's English, so they can be checked.
- **Help first.** An emergency or a mention of suicide puts 911 and 988 on screen as buttons, even when it comes up by voice or in an appeal, and even when OpenAI can't be reached.

## Try these

Type these, or press **Talk** and say them:

- "How do I get a ride to my doctor?"
- "My contact lenses cost $200. How much would I pay?"
- "What does the chart say about screenings for my 8 year old?"
- "¿Cuántos días tengo para apelar una carta de negación?"
- "My denial letter came last Tuesday. When is my appeal due?" Nora asks for the printed date instead of guessing.
- "I live in Atlanta, Georgia. Can I enroll?"

Then show her a letter. Save this [made-up denial letter](docs/images/sample-denial-letter.jpg) and choose **Upload a photo**, or hold it up to the camera. It is dated December 18, 2026, so its due dates will pass. For a copy dated five days ago, run:

```bash
.venv/bin/python evals/letters.py letter.jpg
```

After that, ask "Can I keep my therapy while I appeal?", correct the date on the card, or press **Write my appeal letter**.

## Design decisions

- **No vector database.** The handbook is about 24,000 tokens, so the model reads all of it for every question, and prompt caching keeps that cheap. A search step could miss the right page. This one can't. A much larger set of documents would need search.
- **No agent framework.** There is one fixed handbook and three tools, so the steps are known in advance: draft, check, and try once more. Plain functions are easier to test and to follow than an agent that decides its own steps.
- **Code works out the dates, not the model.** A wrong deadline can cost someone their appeal. The model reads the letter, and the six rules in [`deadlines.py`](backend/nora/deadlines.py) do the counting. A test ties each rule to its sentence in the handbook.
- **The model's quotes are not trusted.** Code looks up each one in the handbook before showing it.
- **The voice model only talks.** For facts it calls the same checked answers that typing uses, so both give the same result. The checked wording is what stays on screen.
- **Fixed sentences are translated in advance.** Due dates and warnings must work even when OpenAI doesn't, so their translations are part of the code.
- **Every step can be seen.** An optional [Arize Phoenix dashboard](docs/observability.md) shows the time, cost and result of each step, without recording what members say.

## Compared with general PDF chat tools

Checked on December 23, 2026 against the public pages of Adobe Acrobat AI Assistant, ChatPDF, SciSpace, Lumin, AskYourPDF and FlipLink.

| Feature | Nora |
| --- | --- |
| Clickable citations beside the PDF | Yes, down to the line, and code checks that each quote is real |
| Summaries | The whole handbook, or any section |
| Explain highlighted text and charts | Yes |
| Several languages and translation | 15 languages, plus any language a member types in |
| Find a word in the PDF | Yes, in the picture charts too |
| Simpler or longer answers | Yes |
| Read aloud | Yes, with voices stored on the device |
| Copy, print or save a conversation | Yes |
| Drafting | An appeal letter |
| Talk by voice, or show a letter to the camera | Yes |
| Upload or compare other PDFs | No. Nora covers one handbook, which is what lets her check every quote. |
| Edit or sign the PDF | No. It is Aetna's document. |
| Share links, saved chats, website widget | No. These need stored conversations or public hosting. |

## Tech stack

| Part | Built with |
| --- | --- |
| Answers and letter photos | OpenAI GPT-6.2 Sol, through the Responses API with structured outputs |
| Live voice and camera | OpenAI GPT-Live-1.2 over WebRTC, with GPT-6 Luna choosing the tools |
| Backend | Python 3.12, FastAPI, Uvicorn, Pydantic |
| Reading the PDF | pdfplumber |
| Cleaning photos | Pillow |
| Frontend | React 19, TypeScript, Vite |
| Showing the PDF | PDF.js |
| Tests | pytest, Playwright |
| Observability | Arize Phoenix on your own computer, through OpenTelemetry |
| Code quality | Ruff, TypeScript strict mode, GitHub Actions |
| Deployment | Docker |

## How it works

```mermaid
flowchart LR
  subgraph Browser
    T[Type] --> C[Conversation]
    P[Letter photo] --> C
    V[Voice and camera]
  end
  C --> API[FastAPI]
  V <-->|WebRTC| L[GPT-Live-1.2]
  L -->|asks for a tool| C
  API --> A[Answer engine] --> S[GPT-6.2 Sol]
  A --> K[Quote check]
  API --> R[Letter reader] --> S
  API --> D[Deadline rules]
```

The live model only talks. When it needs a fact it asks for one of three tools (`ask_handbook`, `read_letter`, `calculate_deadlines`), and the browser runs that tool through the same API that typed questions use. For `read_letter`, the browser takes a sharp still from the camera, because live video can misread small print. Her answer appears once, as she starts to say it.

## Set up

You need Python 3.12, Node 20 or later, and an OpenAI API key. The [models](#models) can be changed if your key can't use the usual ones.

1. Install the code.

   ```bash
   python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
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

To also see what Nora does at each step, choose **Run Nora with the Phoenix dashboard** instead. See [observability](docs/observability.md).

For frontend work, also run `npm run dev` in `frontend/` and open <http://localhost:5173>.

### Models

Every model is a setting in `.env`. When Nora starts, she checks that your key can use each one. If it can't, the log names the model, what won't work without it, and the setting to change.

| Setting | Usual model | Used for |
| --- | --- | --- |
| `NORA_ANSWER_MODEL` | `gpt-6.2-sol` | Typed answers and appeal letters |
| `NORA_VISION_MODEL` | `gpt-6.2-sol` | Reading photos of letters |
| `NORA_LIVE_MODEL` | `gpt-live-1.2` | Voice and camera |
| `NORA_LIVE_BACKEND_MODEL` | `gpt-6-luna` | Choosing tools during a call |
| `NORA_JUDGE_MODEL` | `gpt-6.2-astra` | Reviewing failed accuracy checks only |

Older models work for answers too: options they don't support are left out. With `gpt-4.1` answering, Nora passed 15 of 15 held-out questions in one run.

### Access code

To let only people you choose use your copy, set `NORA_ACCESS_CODE` in `.env`. The sign-in page then asks for it, and the server refuses everything else without it. Do this on any copy that others can reach.

## Tests

| What | Command | Calls OpenAI |
| --- | --- | --- |
| Unit and integration | `.venv/bin/pytest` | No |
| Frontend unit | `npm test` in `frontend/` | No |
| Browser, end to end | `npm run e2e` in `frontend/` | No |
| Answer and letter accuracy | `.venv/bin/python evals/run.py` | Yes |
| Real voice and camera (macOS) | `npm run live-check` in `frontend/` | Yes |

### Accuracy

Results on December 23, 2026:

| Suite | What it is | First run | Latest run |
| --- | --- | --- | --- |
| `held_out` | 15 questions written before Nora was asked any of them, and never used for tuning | 14 of 15 | 15 of 15 |
| `questions` | 63 questions also used to tune the prompt, so this only shows that nothing broke | Not kept | 63 of 63 |
| `letters` | 21 photos of made-up letters of seven kinds | Not kept | 21 of 21 |
| `judge` | 9 failures whose right ruling is known, to check the judge itself | 9 of 9 | 9 of 9 |

The held-out miss was wording: Nora wrote "online" where the check wanted "digital", and the judge accepted it. Answers vary a little from run to run, and 15 questions is a small sample. To run one suite, add its name, such as `.venv/bin/python evals/run.py held_out`.

**The AI judge.** When a check fails, a second model compares the answer with the expected answer and the handbook, and rules it a real mistake, acceptable wording or a bad test, with a reason. It can never excuse a wrong date, amount, phone number or quote, because code has the last word on those. The two scores are printed separately.

**Keeping it fair.** If a held-out question leads to a fix, it moves to `questions.yaml` and a new one takes its place.

## Limitations and next steps

- **One handbook, one edition.** Nora covers the 2026 handbook only. [Operations](docs/operations.md) explains how to change editions.
- **A real quote can still be misread.** The check proves that the words are in the handbook, not that the answer understood them.
- **Speech can differ from the screen.** Nora may paraphrase aloud. What she said is kept under the answer so it can be compared.
- **Machine translation.** No native speaker has checked the 14 translations. Buttons and menus outside the due date card are in English.
- **No real accounts.** There is one made-up member, and one access code for everyone. Real members would need real sign-in.
- **Not ready for real health records.** That needs the legal steps in [Privacy and security](docs/privacy-and-security.md).
- **Not tested yet:** the Docker image, the GitHub checks, Safari, a real phone, and a screen reader. Voice and camera were tested with recordings, not in a noisy room.

## Where things are

| Folder | Holds |
| --- | --- |
| `backend/nora/handbook` | PDF to structured pages |
| `backend/nora/answers` | Prompt, model call, quote check |
| `backend/nora/letters` | Reading a photographed letter |
| `backend/nora/live` | Voice and camera sessions |
| `backend/nora/deadlines.py` | The six deadline rules |
| `backend/nora/appeals.py` | The drafted appeal letter |
| `backend/nora/sessions.py` | Signing in and the access code |
| `backend/nora/crisis.py` | Spotting danger when OpenAI can't be reached |
| `backend/nora/spending.py` | The daily spending cap |
| `backend/nora/tracing.py` | What is recorded for the dashboard |
| `backend/nora/dashboard.py` | Starts Phoenix |
| `frontend/src` | React app |
| `evals` | Accuracy cases, the AI judge and made-up letters |
| `scripts` | Translates the fixed sentences |

See [Operations](docs/operations.md) for deployment and maintenance, and [Privacy and security](docs/privacy-and-security.md) for how data is handled. To help with the code, read [Contributing](CONTRIBUTING.md).

## License

The code is under the [MIT License](LICENSE). That does not cover Aetna's member handbook, including the parts visible in the screenshots, or the chart text in `data/chart_transcripts.json`. Those belong to Aetna.
