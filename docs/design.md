# How Nora is built, and why

## How it works

The [README](../README.md#how-it-works) has the overview: three paths, one server and the same checks for all. This page has the detail.

### How an answer is checked

```mermaid
flowchart TB
  Q(["A question"]) --> M["GPT-6.2 Sol<br/>drafts an answer<br/>with quotes"]
  M --> C{"Code: is every<br/>quote real?"}
  C -->|yes| S{"GPT-6 Luna:<br/>does it back up<br/>the sentence?"}
  S -->|yes| A(["Answer, with its proof"])
  C -->|"no, once"| M
  S -->|"no, once"| M
  classDef member fill:#4a2560,stroke:#8b7a99,color:#ffffff
  classDef model fill:#e6daf0,stroke:#653283,color:#2a1838
  classDef code fill:#f7f4fa,stroke:#8b7a99,color:#2a1838
  class Q,A member
  class M,S model
  class C code
```

What happens when the second try fails too is under [Design decisions](#design-decisions).

### The parts around it

| Part | What it does |
| --- | --- |
| Letter reader | GPT-6.2 Sol reads a photo of a letter, or drawings of a PDF's pages, and its facts go to the deadline rules |
| Deadline rules | Plain code works out the due dates, for the page and for the agent |
| Heads-up rules | Plain code adds one useful thing from the handbook, such as when to book a ride |
| [Agent](agent.md) | Runs appeals and appointments, and waits for a yes before it drafts a letter |
| PDF reader | Opens each PDF in a process of its own, before the upload engine sees any words or the letter reader any page |
| Scan reader | GPT-6.2 Sol copies the words of scanned pages from drawings that the PDF reader makes, and puts jumbled pages in order |
| Page search | For a very long PDF, finds the pages that fit the question, by its words and with OpenAI's `text-embedding-3-small` |
| Official websites | Searched only when the handbook has no answer and the member taps the button |
| [Claude or ChatGPT](ai-apps.md) | Can ask the answer engine through MCP, and get the same checked answer |

### Voice and camera

The browser talks to GPT-Live-1.2 over WebRTC. The live model only talks. When it needs something it asks for one of four tools (`ask_handbook`, `read_letter`, `calculate_deadlines`, `start_job`), and the browser runs that tool through the same API that typed questions use. For `read_letter`, the browser takes a sharp still from the camera, because live video can misread small print. Her answer appears once, as she starts to say it. A job started by voice stops for the same press of Yes on the screen.

## Design decisions

- **No vector database.** The handbook is about 24,000 tokens, so the model reads all of it for every question, and prompt caching keeps that cheap. A search step could miss the right page. This one can't. A much larger set of documents would need search.
- **The handbook is loaded before the first question.** When someone signs in or opens the page again, Nora asks OpenAI to load the handbook, without writing anything. The first question would have paid for that load anyway. Nothing is sent if the handbook was used in the last 25 minutes, so many sign-ins cost one load.
- **Uploaded PDFs work the same way, up to a size.** The whole PDF is read for every question, so one design serves both modes. At the largest size allowed, the first answer took 3 seconds and about 21 cents, and later ones 2 seconds and about 1 cent. Above about 100,000 tokens and up to 500 pages, only the likeliest pages are read: some 15 pages at first, and about 75 more before she says that she didn't find it. That costs about 4 cents for an answer and up to 20 for a "didn't find it". The search is in [`search.py`](../backend/nora/documents/search.py), and the PDF's numbers for it stay in memory, so no database is needed. The page says how many pages were read.
- **The two modes can't mix.** Uploads have their own routes, engine and prompt, which are never given the handbook. The handbook's engine is never given an upload. Tests check both by looking at what is sent to OpenAI.
- **Scans are copied out once, then treated as text.** A page that is only a picture is drawn in the same separate process, and a model copies its words, line by line, with the place of each line. Every later step is the one that text pages use, so a quote from a scan is still checked by code and marked on the page. The answer model could have looked at the pictures itself, but then code would have nothing to check a quote against.
- **A stranger's PDF is not trusted.** Each is read in a process of its own that has no key and is stopped after 20 seconds, because a PDF of 364 bytes was enough to hang the PDF library. Its text is marked as material to read, print too small to see is dropped, and its links and phone numbers can't be tapped.
- **One agent, only where the steps aren't known in advance.** A question always needs the same steps (draft, check, try once more), so plain code runs them in one call. Fighting a denial or planning for an appointment depends on what the member has and what they answer, so there an agent chooses the next step. It is a [LangGraph](agent.md) graph: LangGraph suits work with steps, loops and a pause, and plain code suits the rest. Nora has no document search, so LangChain's tools for that aren't used.
- **The agent can't act alone.** Its tools only look up, calculate or draft. The only path to a draft goes through a step that waits until the member presses Yes, and it can't send, book or call. It has at most 8 turns, and its reply passes the same checks as any answer.
- **No team of agents.** There is one handbook and two jobs. More agents would add waiting, cost and places to go wrong, with nothing for a second one to know that the first doesn't.
- **Code picks the heads-up, not the model.** The model only reports what happened, such as "appointment, January 12". A fixed table in [`headsups.py`](../backend/nora/headsups.py) picks the message, and a test ties each one to its page. It adds no extra model call.
- **The web stays separate.** A search runs only when the handbook has no answer and the member taps the button. It covers the plan's Illinois pages, HFS and ABE, is labeled "Not from your handbook", and never changes a due date.
- **Code works out the dates, not the model.** A wrong deadline can cost someone their appeal. The model reads the letter, and the six rules in [`deadlines.py`](../backend/nora/deadlines.py) do the counting. A test ties each rule to its sentence in the handbook.
- **The model's quotes are not trusted.** Code looks up each one in the handbook before showing it.
- **A second model reads, but code decides.** Code can prove that a quote is real, not that it backs up the sentence, so a small model judges that and nothing else. Fixed code rules decide whether to try again or withhold. If that model can't be reached after a second try, an answer about a deadline, a cost, coverage, who qualifies or an approval gives way to the handbook's own words, with their pages. Any other answer comes with a notice that it wasn't double-checked. The idea of comparing sentences comes from the [IncarnaMind](https://github.com/IncarnaMind/IncarnaMind) project. None of its code was copied.
- **Chats stay out of the server.** They can hold health details, so they live in the browser tab. Keeping them on the device is off until the member turns it on, is never offered on the shared demo account, lasts 30 days, and is undone with one switch.
- **Yellow means proof.** Apart from the logo and the word "proof" on the first page, that color is used only for words taken from the handbook, so members learn what it stands for. Movement shows what Nora is doing, such as a highlighter crossing the quote. It never holds up an answer, and all of it stops for anyone whose device asks for less.
- **The voice model only talks.** For facts it calls the same checked answers that typing uses, so both give the same result. The checked wording is what stays on screen.
- **Fixed sentences are translated in advance.** Due dates and warnings must work even when OpenAI doesn't, so their translations are part of the code.
- **Every step can be seen.** An optional [Arize Phoenix dashboard](observability.md) shows the time, cost and result of each step, without recording what members say.

## Tech stack

| Part | Built with |
| --- | --- |
| Answers and letters | OpenAI GPT-6.2 Sol, through the Responses API with structured outputs |
| Comparing each sentence with its quote | OpenAI GPT-6 Luna |
| Answering other AI apps | Model Context Protocol (MCP), with its official Python SDK |
| Appeal and appointment jobs | LangGraph 1.3, one agent, calling OpenAI directly, with LangSmith tracing switched off |
| Checking official websites | OpenAI web search, limited to three sites |
| Live voice and camera | OpenAI GPT-Live-1.2 over WebRTC, with GPT-6 Luna choosing the tools |
| Backend | Python 3.12, FastAPI, Uvicorn, Pydantic |
| Reading the PDF | pdfplumber |
| Cleaning photos | Pillow |
| Frontend | React 19, TypeScript, Vite |
| Showing the PDF | PDF.js |
| Fonts | Bricolage Grotesque and Figtree, served by Nora herself |
| Tests | pytest, Playwright |
| Observability | Arize Phoenix on your own computer, through OpenTelemetry |
| Code quality | Ruff, TypeScript strict mode, GitHub Actions, Gitleaks |
| Deployment | Docker |

## Where things are

| Folder | Holds |
| --- | --- |
| `backend/nora/handbook` | PDF to structured pages |
| `backend/nora/answers` | Prompt, model call, quote check, sentence check |
| `backend/nora/letters` | Reading a letter from a photo or a PDF |
| `backend/nora/documents` | Uploaded PDFs: safe reading, limits, memory, prompt and answers |
| `backend/nora/live` | Voice and camera sessions |
| `backend/nora/deadlines.py` | The six deadline rules |
| `backend/nora/appeals.py` | The drafted appeal letter |
| `backend/nora/agent` | The agent for appeals and appointments: graph, tools, prompt, pause and limits |
| `backend/nora/headsups.py` | The heads-up rules |
| `backend/nora/appointments.py` | The dates before an appointment |
| `backend/nora/websearch.py` | The limited web search and its checks |
| `backend/nora/users.py` | Who may sign in, and the command to manage them |
| `backend/nora/sessions.py` | Signing in and the access code |
| `backend/nora/crisis.py` | Spotting danger when OpenAI can't be reached |
| `backend/nora/spending.py` | The daily spending cap |
| `backend/nora/mcp_server.py` | Lets Claude, ChatGPT and other AI apps ask Nora |
| `backend/nora/tracing.py` | What is recorded for the dashboard |
| `backend/nora/dashboard.py` | Starts Phoenix |
| `frontend/src` | React app |
| `evals` | Accuracy cases, the AI judge and made-up letters |
| `scripts` | Translates the fixed sentences, and checks the Docker image |
