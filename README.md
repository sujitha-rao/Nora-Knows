# Nora Knows

Nora is an AI assistant that answers questions about the Aetna Better Health of Illinois member handbook. Type, talk or show her a letter, and she answers in plain words and opens the handbook at the sentence that proves it.

This is an independent demo. It is not run by Aetna, and it is not legal or medical advice.

<!-- DEMO VIDEO: replace the line below with [Watch the demo](your link) once it is recorded. -->
**Demo video:** coming soon.

![Clip: the sign-in page plays a question, the page behind it and the answer. After Try the demo, someone asks how to get a ride to the doctor. Nora's answer appears with two numbered markers while the same sentences are highlighted on page 34 of the handbook beside it](docs/images/ask.gif)

These clips show the real app with made-up details. Only the waiting is cut short: most answers take a few seconds, and an appeal can take about 20.

| Numbered markers point to the exact lines | Charts that are pictures work too |
| --- | --- |
| ![An answer with numbered markers beside the highlighted handbook page](docs/images/answer.png) | ![An answer about an 8 year old with that row of the screening chart highlighted](docs/images/chart.png) |

Pictures in the handbook can be opened too. Click one to enlarge it, then ask Nora about it:

![The sample member ID card from page 8, enlarged, with a button to ask Nora about it](docs/images/picture.png)

Show her a denial letter, and she works out the due dates and opens the rule behind them. Ask her to help fight it, and she stops for a yes before she drafts anything:

![Clip: Nora reads a made-up denial letter, shows two due dates and highlights the rule on page 44. Asked to help fight it, she asks the member to check the date and the denied service. After Yes, draft it, the appeal letter appears](docs/images/letter.gif)

Mention an appointment, and she tells you what you didn't think to ask:

![An answer about specialists with a heads-up below it: call by January 8 to book a free ride](docs/images/heads-up.png)

Sign in with the demo account (username `demo`, password `demo`), or press **Try the demo**. The first page asks what you want to ask about, the handbook or a PDF of your own, and signing in is the same for both. Please don't type a real Aetna password: this is not Aetna's website.

She can also answer from a PDF of your own, such as a lease, in a separate chat that never mixes with the handbook:

![Clip: someone chooses Upload your own PDF, uploads a made-up lease and asks about the rent and paying late. The answer has two numbered markers, and the same lines are highlighted in the lease beside it](docs/images/upload.gif)

<img src="docs/images/sign-in.png" alt="The Nora Knows sign-in page, which says who Nora is, with a choice between the Aetna handbook and a PDF of your own, a username, a password, a Try the demo button and a line saying it is not Aetna's website" width="600">

## What makes it different

- **One conversation, three ways in.** Typing, live voice and camera share the same history and the same answers.
- **Every answer is checked.** Code confirms that each quote exists in the handbook, corrects the page number, and rejects phone numbers, dollar amounts and emails that nothing backs up. An answer that fails twice is withheld.
- **Each sentence is compared with its quote.** A second, smaller model reads both before you see the answer. If the handbook says something else, such as 60 days instead of 90, Nora must fix it or withhold it.
- **Keeping a service has a warning.** Whenever Nora says that a service can go on during an appeal or a hearing, she adds that the member may have to pay for it if they lose. Code adds it if the model forgets.
- **Proof beside each claim.** Small numbered markers open the page at the exact line. Highlights always belong to one answer, which is marked with a yellow line. They go when you ask something new, and a click on an older answer's number brings its highlights back.
- **From a denial letter to an appeal.** Nora reads the letter, works out the due dates and drafts the appeal, after the member confirms the date and the service. The member edits it and sends it.
- **She speaks up.** Mention an appointment, a new baby or a renewal letter, and Nora adds one useful thing from the handbook that you didn't ask about, with its page and date.
- **Dates don't get lost.** Save any due date to your own calendar, or keep it on your device for the next time you sign in.
- **She says when she doesn't know.** If the handbook has no answer, Nora says so. She can then check a few official websites, only if you ask, and shows you the exact words first.
- **Point at the page.** Click a sentence or a picture, or drag across any words, and ask what they mean, by typing or by voice. **Maximize** fills the window with the PDF when the print is small, and **Restore** or Esc brings the chat back.
- **Several chats at once.** ([Picture](docs/images/chats.png)) Start a new chat without losing the old one. An answer still on its way lands in the chat that asked for it. Chats go when the tab closes, unless you choose to keep them on your device.
- **Fifteen languages.** Members can write in any language, or pick one for every answer, due date and warning. Quotes stay in the handbook's English, so they can be checked.
- **Your own PDF too.** Choose **Upload your own PDF** and ask about a lease, a report or a manual, with the same quotes, highlights and checks. It is a chat of its own: the handbook is never used there, and your PDF is never used anywhere else.
- **Help first.** An emergency or a mention of suicide puts 911 and 988 on screen as buttons, even when it comes up by voice or in an appeal, and even when OpenAI can't be reached.
- **Other AI apps can ask her.** Claude or ChatGPT can put a question to Nora and get the same checked answer, with its quotes and pages. See [Ask Nora from Claude or ChatGPT](docs/ai-apps.md).

## Try these

Type these, or press **Talk** and say them:

- "How do I get a ride to my doctor?"
- "My contact lenses cost $200. How much would I pay?"
- "What does the chart say about screenings for my 8 year old?"
- "¿Cuántos días tengo para apelar una carta de negación?"
- "My denial letter came last Tuesday. When is my appeal due?" Nora asks for the printed date instead of guessing.
- "I live in Atlanta, Georgia. Can I enroll?"
- "I have a doctor's appointment on January 12, 2027. Do I need a referral to see a specialist?" The answer comes with a heads-up about free rides.
- "Help me get ready for my appointment on January 12, 2027."
- "Does my plan cover acupuncture?" The handbook doesn't say, so Nora offers to check official websites.

Then show her a letter. Save this [made-up denial letter](docs/images/sample-denial-letter.jpg) and choose **Upload a photo**, or hold it up to the camera. It is dated December 18, 2026, so its due dates will pass. For a copy dated five days ago, run:

```bash
.venv/bin/python evals/letters.py letter.jpg
```

After that, ask "Can I keep my therapy while I appeal?", correct the date on the card, or say "Help me fight this".

To try a PDF of your own, choose **Upload your own PDF** before you sign in, or press **New chat** and choose it there. It can have up to 100 pages, about 100,000 tokens of text and 20 MB, and its words must be real text, not a scan. Don't use private records: the words go to OpenAI.

## Design decisions

- **No vector database.** The handbook is about 24,000 tokens, so the model reads all of it for every question, and prompt caching keeps that cheap. A search step could miss the right page. This one can't. A much larger set of documents would need search.
- **Uploaded PDFs work the same way, up to a size.** The whole PDF is read for every question, so one design serves both modes. At the largest size allowed, the first answer took 3 seconds and about 21 cents, and later ones 2 seconds and about 1 cent. If much longer PDFs were ever needed, a page search would go in one place, `choose_pages` in [`prompts.py`](backend/nora/documents/prompts.py).
- **The two modes can't mix.** Uploads have their own routes, engine and prompt, which are never given the handbook. The handbook's engine is never given an upload. Tests check both by looking at what is sent to OpenAI.
- **A stranger's PDF is not trusted.** Each is read in a process of its own that has no key and is stopped after 20 seconds, because a PDF of 364 bytes was enough to hang the PDF library. Its text is marked as material to read, print too small to see is dropped, and its links and phone numbers can't be tapped.
- **One agent, only where the steps aren't known in advance.** A question always needs the same steps (draft, check, try once more), so plain code runs them in one call. Fighting a denial or planning for an appointment depends on what the member has and what they answer, so there an agent chooses the next step. It is a [LangGraph](docs/agent.md) graph: LangGraph suits work with steps, loops and a pause, and plain code suits the rest. Nora has no document search, so LangChain's tools for that aren't used.
- **The agent can't act alone.** Its tools only look up, calculate or draft. The only path to a draft goes through a step that waits until the member presses Yes, and it can't send, book or call. It has at most 8 turns, and its reply passes the same checks as any answer.
- **No team of agents.** There is one handbook and two jobs. More agents would add waiting, cost and places to go wrong, with nothing for a second one to know that the first doesn't.
- **Code picks the heads-up, not the model.** The model only reports what happened, such as "appointment, January 12". A fixed table in [`headsups.py`](backend/nora/headsups.py) picks the message, and a test ties each one to its page. It adds no extra model call.
- **The web stays separate.** A search runs only when the handbook has no answer and the member taps the button. It covers the plan's Illinois pages, HFS and ABE, is labeled "Not from your handbook", and never changes a due date.
- **Code works out the dates, not the model.** A wrong deadline can cost someone their appeal. The model reads the letter, and the six rules in [`deadlines.py`](backend/nora/deadlines.py) do the counting. A test ties each rule to its sentence in the handbook.
- **The model's quotes are not trusted.** Code looks up each one in the handbook before showing it.
- **A second model reads, but code decides.** Code can prove that a quote is real, not that it backs up the sentence, so a small model judges that and nothing else. Fixed code rules decide whether to try again or withhold. If that model can't be reached after a second try, an answer about a deadline, a cost, coverage, who qualifies or an approval gives way to the handbook's own words, with their pages. Any other answer comes with a notice that it wasn't double-checked. The idea of comparing sentences comes from the [IncarnaMind](https://github.com/IncarnaMind/IncarnaMind) project. None of its code was copied.
- **Chats stay out of the server.** They can hold health details, so they live in the browser tab. Keeping them on the device is off until the member turns it on, is never offered on the shared demo account, lasts 30 days, and is undone with one switch.
- **Yellow means proof.** Apart from the logo and the word "proof" on the first page, that color is used only for words taken from the handbook, so members learn what it stands for. Movement shows what Nora is doing, such as a highlighter crossing the quote. It never holds up an answer, and all of it stops for anyone whose device asks for less.
- **The voice model only talks.** For facts it calls the same checked answers that typing uses, so both give the same result. The checked wording is what stays on screen.
- **Fixed sentences are translated in advance.** Due dates and warnings must work even when OpenAI doesn't, so their translations are part of the code.
- **Every step can be seen.** An optional [Arize Phoenix dashboard](docs/observability.md) shows the time, cost and result of each step, without recording what members say.

## Compared with general PDF chat tools

Checked on December 23, 2026 against the public pages of Adobe Acrobat AI Assistant, ChatPDF, SciSpace, Lumin, AskYourPDF and FlipLink.

| Feature | Nora |
| --- | --- |
| Clickable citations beside the PDF | Yes, down to the line, and code checks that each quote is real |
| Summaries | The whole handbook, or any section |
| Explain highlighted text, charts and pictures | Yes |
| Several chats | Yes, kept on the device only if you choose |
| Several languages and translation | 15 languages, plus any language a member types in |
| Find a word in the PDF | Yes, in the pictures too |
| Simpler or longer answers | Yes |
| Read aloud | Yes, with voices stored on the device |
| Copy, print or save a conversation | Yes |
| Drafting | An appeal letter, after checking the facts with you |
| Reminders | Calendar files for due dates and appointments |
| Web search | Only official Illinois sites, only when the handbook has no answer, and only if you ask |
| Talk by voice, or show a letter to the camera | Yes |
| Upload your own PDF | Yes, one per chat, up to 100 pages. No scans yet |
| Compare two PDFs | No |
| Edit or sign the PDF | No. It is Aetna's document. |
| Share links, website widget | No. These need stored conversations or public hosting. |

## Tech stack

| Part | Built with |
| --- | --- |
| Answers and letter photos | OpenAI GPT-6.2 Sol, through the Responses API with structured outputs |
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
| Code quality | Ruff, TypeScript strict mode, GitHub Actions, Gitleaks, Dependabot |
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
  A --> H[Heads-up rules]
  A --> K[Quote check]
  K --> U[Sentence check] --> M[GPT-6 Luna]
  X[Claude or ChatGPT] -->|MCP| A
  API --> J[Agent for jobs] --> S
  J -->|stops for a yes| C
  J --> D
  J --> K
  API -->|only on a tap| W[Official websites]
  API --> R[Letter reader] --> S
  API --> D[Deadline rules]
  PDF[Your own PDF] --> E[Reader in its own process] --> G[Upload engine] --> S
  G --> K
```

The live model only talks. When it needs something it asks for one of four tools (`ask_handbook`, `read_letter`, `calculate_deadlines`, `start_job`), and the browser runs that tool through the same API that typed questions use. For `read_letter`, the browser takes a sharp still from the camera, because live video can misread small print. Her answer appears once, as she starts to say it. A job started by voice stops for the same press of Yes on the screen.

## Set up

You need Python 3.12, Node 20 or later, and an OpenAI API key. The [models](#models) can be changed if your key can't use the usual ones.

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

To also see what Nora does at each step, choose **Run Nora with the Phoenix dashboard** instead. See [observability](docs/observability.md).

For frontend work, also run `npm run dev` in `frontend/` and open <http://localhost:5173>.

### Models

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

### Who can sign in

The first start creates `data/users.json` with only the demo account. Git and Docker ignore the file, and it holds salted hashes, never passwords. To add someone, run this and type their password when asked:

```bash
.venv/bin/python -m nora.users add NAME
```

Use `password`, `remove` or `list` in place of `add` to manage them. Changes work at once, and removing someone or changing their password signs them out.

A copy that others can reach is stricter. Nora won't start there while the demo account is open to all, because its password is public: set `NORA_DEMO_ACCOUNT=false`, or a `NORA_ACCESS_CODE` of at least 12 characters. Passwords need 12 characters there too, instead of 4. See [Operations](docs/operations.md#deploy).

## Tests

| What | Command | Calls OpenAI |
| --- | --- | --- |
| Unit and integration | `.venv/bin/pytest` | No |
| Frontend unit | `npm test` in `frontend/` | No |
| Browser, end to end | `npm run e2e` in `frontend/` | No |
| Answer and letter accuracy | `.venv/bin/python evals/run.py` | Yes |
| Accuracy on uploaded PDFs | `.venv/bin/python evals/uploads.py`, and again with `--size` for speed | Yes |
| Docker image | `scripts/check_image.sh` | No |
| Real voice and camera (macOS) | `npm run live-check` in `frontend/` | Yes |

### Accuracy

Results of the last full run on December 25, 2026. These are small samples, and answers vary a little from run to run. The [test report](docs/test-report.md) has the same run on one page, with speed, cost and every failure.

| Suite | What it is | Code's checks | With the AI judge |
| --- | --- | --- | --- |
| `held_out` | 15 questions written before Nora was asked any of them, and never used for tuning | 14 of 15 | 15 of 15 |
| `proactive_held_out` | 9 heads-up and agent cases, kept apart in the same way | 8 of 9 | 8 of 9 |
| `questions` | 84 questions also used to tune the prompt, so this only shows that nothing broke | 83 of 84 | 83 of 84 |
| `proactive` | 14 heads-up and agent cases used for tuning | 14 of 14 | 14 of 14 |
| `web` | 5 questions for official websites, also used for tuning | 5 of 5 | 5 of 5 |
| `letters` | 21 photos of made-up letters of seven kinds | 21 of 21 | 21 of 21 |
| `support` | 31 right sentences and their 31 wrong twins, for the check of each sentence. 24 of the 62 were never used for tuning | 60 of 62 | Not used |
| `judge` | 9 failures whose right ruling is known, to check the judge itself | 9 of 9 | Not used |

The miss in `questions` was the page cited: Nora gave both appeal dates correctly but cited page 45 without page 44. In `held_out`, she said that a family shares one allowance without the word "household". In `proactive_held_out`, she gave the advice after an emergency room visit in the answer itself, but not as a heads-up. In `support`, the small model caught all 31 wrong sentences, one of them with a milder label, and doubted 1 right one. A doubt costs a second try and rarely an answer.

These suites were also run several times the day before. One run withheld a good answer about an approved appeal, which led to a fix. Another withheld a good answer about the time limit for an external review. Asked that same question 60 more times, Nora withheld it once. To run one suite, add its name, such as `.venv/bin/python evals/run.py held_out`.

**What answers leave out.** `evals/completeness.py` asks 42 more questions, written with 72 facts that a member must not miss, such as a deadline, a cost or a condition. Half were kept apart until the prompt was final. Each half was asked three times, before and after Nora was told to check the lines around each quote:

| | Facts missed before | Facts missed after | Words in an answer |
| --- | --- | --- | --- |
| 21 questions kept apart | 14 of 99 | 3 of 99 | 38, then 46 |
| 21 questions used for tuning | 10 of 117 | 1 of 113 | 39, then 45 |

The 3 misses are one fact, three times: that a child's checkup is free. Sentences nobody needed went from 4 to 7 in the first half, all 7 in that same answer. An AI model does the grading, so take these as close estimates. One tuning question became an agent job once, which is why its total is lower.

Over 99 questions, half the answers came within 3.6 seconds and 95% within 8.8, for a little over half a cent each. The check of each sentence starts while the rest of the reply is still arriving, which saves about half a second. Jobs take longer, up to about 20 seconds, because the agent makes several calls.

An earlier run on December 24 in Arize Phoenix, with the miss first:

![The main questions in Phoenix. The first case shows code check: fail, and AI judge: acceptable. The averages are 0.98 for the code check and 1.00 for the judge](docs/images/phoenix-evals.png)

The judge's average covers only the cases that failed the code's check. [Observability](docs/observability.md) shows how an appeal, an answer and a web search look step by step.

**Uploaded PDFs.** `evals/uploads.py` asks 28 questions about four made-up PDFs: a lease, a report in two columns, a guide with tables, and one with hidden orders to the AI. On December 25, 2026, 28 of 28 passed, for 7 cents in all. Half the answers came within 2.3 seconds, and the longest took 7. The questions were written together with the feature, so real documents will be harder.

**The AI judge.** When a check fails, a second model compares the answer with the expected answer and the handbook, and rules it a real mistake, acceptable wording or a bad test, with a reason. It can never excuse a wrong date, amount, phone number or quote, because code has the last word on those. The two scores are printed separately.

**Keeping it fair.** If a held-out case leads to a fix, it moves to the tuning file and a new one takes its place.

## Limitations and next steps

- **Uploads have limits.** Scans and photos of pages can't be read yet, and neither can locked PDFs. Voice, letters, due dates and heads-ups work only with the handbook. Complicated tables and columns can be read in the wrong order. An uploaded chat is gone on reload.
- **One handbook, one edition.** In her main mode, Nora covers the 2026 handbook only. [Operations](docs/operations.md) explains how to change editions.
- **A real quote can still be misread.** A small model compares each sentence with its quote and catches most mistakes, not all. A remark that only goes a little beyond the handbook gets one new try, and can still be shown. It also doubts a right sentence now and then, which costs a few seconds and, rarely, the answer.
- **An answer can leave something out.** Nora is told to include every nearby limit, cost and condition that matters to the member. She still missed 3 of 99 such facts in questions kept apart for testing, down from 14, and nothing in code guarantees it.
- **Speech can differ from the screen.** Nora may paraphrase aloud. What she said is kept under the answer so it can be compared.
- **Machine translation.** No native speaker has checked the 14 translations. The menus, the welcome area and the sign-in page are in English.
- **Chats don't follow you.** Kept chats are on one device, and aren't encrypted. Changes to a drafted appeal letter are lost on reload, even in a kept chat.
- **Small accounts.** The owner adds each person by hand. There is no password reset, email or second step, and signing in tells Nora nothing about a real plan.
- **Reminders can't chase you.** They work only once you open the file in your calendar. Holidays aren't counted in the ride dates, and Nora says so.
- **Web search isn't fully in our hands.** OpenAI's model turns the approved words into the search it runs. Nora compares the two and throws the result away if other words were used, but by then they have been searched.
- **Not ready for real health records.** That needs the legal steps in [Privacy and security](docs/privacy-and-security.md).
- **Not tested yet:** Safari, a real phone, and a screen reader. The [checks by hand](docs/checks-by-hand.md) say how. Voice and camera were tested with recordings, not in a noisy room. Calendar files were checked with a parser, not opened in every calendar app.

## Where things are

| Folder | Holds |
| --- | --- |
| `backend/nora/handbook` | PDF to structured pages |
| `backend/nora/answers` | Prompt, model call, quote check, sentence check |
| `backend/nora/letters` | Reading a photographed letter |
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

To record a demo, follow the [demo script](docs/demo-script.md). See [Operations](docs/operations.md) for deployment and maintenance, and [Privacy and security](docs/privacy-and-security.md) for how data is handled. To help with the code, read [Contributing](CONTRIBUTING.md).

## License

The code is under the [MIT License](LICENSE). That does not cover Aetna's member handbook, including the parts visible in the screenshots, or the words from its pictures in `data/chart_transcripts.json`. Those belong to Aetna.
