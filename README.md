# Nora Knows

Nora is a guide to the Aetna Better Health of Illinois member handbook that you can type to, talk to, or show a letter to. Hold a denial letter up to the camera and Nora reads it, works out your appeal dates, and opens the handbook at the sentence that proves them.

This is an independent demo. It is not run by Aetna, and it is not legal or medical advice.

## What makes it different

- **One conversation, three ways in.** Typing, live voice and camera share the same history and the same answers.
- **Point at the page.** Scroll the handbook or jump to a section, then click a sentence or drag across any words and ask Nora what they mean. The highlight works in typed and spoken questions.
- **Fifteen languages.** Members can write in any language, or pick one for every answer and for translating a highlight. Quotes stay in the handbook's English, so they can be checked.
- **From a denial letter to an appeal.** Nora drafts the appeal letter. Code fills in the dates and address, and the model only tidies the member's own reason. The member edits it and sends it.
- **Every answer is checked.** Code confirms that each quote exists in the handbook, corrects the page number, and rejects phone numbers, dollar amounts and emails the handbook doesn't contain. An answer that fails twice is withheld.
- **The AI never calculates dates.** Deadlines come from five rules in [`deadlines.py`](backend/nora/deadlines.py), each tied by a test to its sentence in the handbook.
- **No vector database.** The handbook is about 24,000 tokens, so the model reads all of it every time and prompt caching keeps that cheap. Nothing is lost to a bad search.

## Compared with general PDF chat tools

Checked on December 23, 2026 against the public pages of Adobe Acrobat AI Assistant, ChatPDF, SciSpace, Lumin, AskYourPDF and FlipLink.

| Feature | Nora |
| --- | --- |
| Clickable citations beside the PDF | Yes, and code checks that each quote is real |
| Summaries | The whole handbook, or any section |
| Explain highlighted text and charts | Yes |
| Several languages and translation | 15 languages, plus any language a member types in |
| Find a word in the PDF | Yes |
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
| Code quality | Ruff, TypeScript strict mode, GitHub Actions |
| Deployment | Docker |

There is no agent framework or vector database. The handbook fits in one prompt, and three tools are few enough to run directly.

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

The live model only talks. When it needs a fact it asks for one of three tools (`ask_handbook`, `read_letter`, `calculate_deadlines`), and the browser runs that tool through the same API that typed questions use. For `read_letter`, the browser takes a sharp still from the camera, because live video can misread small print.

## Set up

You need Python 3.12, Node 20 or later, and an OpenAI API key with access to `gpt-6.2-sol`, `gpt-6-luna` and `gpt-live-1.2`.

1. Install the code.

   ```bash
   python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"
   ```

   ```bash
   cd frontend && npm install && npm run build
   ```

2. Copy `.env.example` to `.env` and paste in your key. Git ignores `.env`. If OpenAI reports a regional hostname error, set `OPENAI_BASE_URL` as the example shows.
3. Download the [handbook PDF](https://www.aetnabetterhealth.com/content/dam/aetna/medicaid/illinois/pdf/ABHIL_Member_Handbook.pdf) in a browser and save it as `data/handbook.pdf`. It isn't in this repo because it is Aetna's document.
4. Build the structured handbook, then start Nora at <http://localhost:8000>.

   ```bash
   .venv/bin/python -m nora.handbook.ingest
   ```

   ```bash
   .venv/bin/uvicorn nora.main:app --port 8000
   ```

In VS Code, open this folder and press F5 (or Fn+F5) instead. That starts Nora and opens the browser. If an older copy is still running, it is replaced.

For frontend work, also run `npm run dev` in `frontend/` and open <http://localhost:5173>.

## Tests

| What | Command | Calls OpenAI |
| --- | --- | --- |
| Unit and integration | `.venv/bin/pytest` | No |
| Frontend unit | `npm test` in `frontend/` | No |
| Browser, end to end | `npm run e2e` in `frontend/` | No |
| Answer and letter accuracy | `.venv/bin/python evals/run.py` | Yes |
| Real voice and camera (macOS) | `npm run live-check` in `frontend/` | Yes |

On December 23, 2026, the accuracy check passed 45 of 45 questions, 10 of them about highlighted passages or whole sections, and 9 of 9 made-up letters. Answers vary a little: the run before it passed 44, when one Spanish answer about glasses left out the $100 allowance. The questions were also used to tune the prompt, so treat that as a regression check, not an independent score.

## Where things are

| Folder | Holds |
| --- | --- |
| `backend/nora/handbook` | PDF to structured pages |
| `backend/nora/answers` | Prompt, model call, quote check |
| `backend/nora/letters` | Reading a photographed letter |
| `backend/nora/live` | Voice and camera sessions |
| `backend/nora/deadlines.py` | The five deadline rules |
| `backend/nora/appeals.py` | The drafted appeal letter |
| `frontend/src` | React app |
| `evals` | Accuracy cases and made-up letters |

See [Operations](docs/operations.md) for deployment and maintenance, and [Privacy and security](docs/privacy-and-security.md) for how data is handled.
