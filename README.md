<h1><img src="docs/images/banner.svg" alt="Nora Knows: answers from your handbook, with proof. A question about a ride to the doctor, the two highlighted lines on page 34 that answer it, and Nora's reply with a numbered marker for each line." width="100%"></h1>

**What if a PDF could talk?** Nora gives a health plan handbook a voice. Ask by typing, by speaking, or by holding a letter up to the camera. She answers in plain words and shows you the exact line that proves it. She can do the same for a PDF of your own.

[How it works](#how-it-works) · [Tech stack](#tech-stack) · [Report card](#noras-report-card) · [Quick start](#quick-start) · [Look inside](#look-inside) · [![CI status on the main branch](https://github.com/sujitha-rao/Nora-Knows/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/sujitha-rao/Nora-Knows/actions/workflows/ci.yml)

**▶ [Watch the demo video](https://youtu.be/cslNkVI6bos)** (narrated by an AI voice)

![Clip: someone asks how to get a ride to the doctor. Nora's answer appears with two numbered markers, while the same sentences are highlighted on page 34 of the handbook beside it](docs/images/ask.gif)

## No claim without proof

That is Nora's rule, so this page follows it too. **Click a yellow number to open the code or test behind the claim.**

- **She can't make up a quote.** Code finds each one in the handbook, or the answer doesn't go out. [<img src="docs/images/proof-1.svg" alt="Proof 1: the quote check" height="18">](backend/nora/answers/verify.py)
- **A real quote isn't enough.** A second model compares every sentence with the quote it cites, to catch slips such as "60 days" where the handbook says 90. [<img src="docs/images/proof-2.svg" alt="Proof 2: the sentence check" height="18">](backend/nora/answers/support.py)
- **AI never counts the days.** A wrong deadline can cost someone their appeal, so plain code works out every due date. [<img src="docs/images/proof-3.svg" alt="Proof 3: the deadline rules" height="18">](backend/nora/deadlines.py)
- **She can't act without a yes.** Her LangGraph agent has one path to an appeal letter, and it goes through the member. [<img src="docs/images/proof-4.svg" alt="Proof 4: the agent's tests" height="18">](backend/tests/test_agent.py)
- **She doesn't trust your PDF.** Each upload is opened in a separate process that never gets the API key, and its text is read as material, not as orders. [<img src="docs/images/proof-5.svg" alt="Proof 5: the upload tests" height="18">](backend/tests/test_documents.py)

## More than questions

| She helps fight a denial | She reads your own PDF |
| --- | --- |
| [![Clip: Nora reads a made-up denial letter, shows two due dates, asks the member to confirm the details, and then drafts the appeal](docs/images/letter.gif)](docs/images/letter.gif) | [![Clip: someone uploads a made-up lease and asks about paying late. The answer's lines are highlighted in the lease beside it](docs/images/upload.gif)](docs/images/upload.gif) |
| Show her the letter. She works out the due dates, stops for your yes, then drafts the appeal. | A lease, a report, a manual, even a scan. Same proof, in a chat that never mixes with the handbook. |

She also answers in 15 languages, notices when an appointment means you should book a free ride, and says so when the handbook has no answer. [See everything she can do](docs/features.md).

<sub>The clips show the real app with made-up details.</sub>

## How it works

[![Architecture. The React page talks to GPT-Live-1.2 for voice and camera, and to a FastAPI server. For the Aetna handbook, the server uses an answer engine that reads the whole handbook, and a LangGraph agent with tools and memory. A letter reader, rules in plain code and official websites support them, and other AI apps can ask through an MCP server. Your own PDF has a separate engine, its own knowledge and a safe reader. Both sides pass a code check of every quote and a GPT-6 Luna check of every sentence before the answer appears with its proof](docs/images/architecture.svg)](docs/images/architecture.svg)

Yellow is what you see, purple is AI, and pale lilac is plain code and data. The two sides never mix, and answers from both pass the same two checks.

When a check fails, she gets one more try. After that, an answer with a made-up quote is withheld, and so is anything the second model says the handbook contradicts. If that model can't be reached, an answer about a deadline, a cost or coverage gives way to the handbook's own words.

**Three design choices that make Nora trustworthy**

1. **No handbook page gets skipped.** Nora reads the whole handbook for every question, so no search step can skip the right page. Your own PDFs work the same way, except very long ones, up to 500 pages. There she finds the best-matching pages and tells you how many she read.
2. **An agent only where it helps.** Everyday questions follow a fast, predictable path in code. A LangGraph agent takes over for appeals and appointments, where the next step depends on the situation.
3. **AI reads, code decides.** Code works out every deadline, checks every quote against the page, and decides what happens when a check fails.

[Every part, the check step by step, and the reasons behind it](docs/design.md)

## Models

These are OpenAI's own model names, as in its [model list](https://developers.openai.com/api/docs/models/all). Each one is a setting in `.env`. When Nora starts, she checks that your key can use them.

| Setting | Usual model | Used for |
| --- | --- | --- |
| `NORA_ANSWER_MODEL` | `gpt-6.2-sol` | Typed answers and appeal letters |
| `NORA_VISION_MODEL` | `gpt-6.2-sol` | Reading letters, and scanned or jumbled pages |
| `NORA_SEARCH_MODEL` | `text-embedding-3-small` | Finding the right pages of a very long PDF |
| `NORA_SUPPORT_MODEL` | `gpt-6-luna` | Comparing each sentence with its quote |
| `NORA_LIVE_MODEL` | `gpt-live-1.2` | Voice and camera |
| `NORA_LIVE_BACKEND_MODEL` | `gpt-6-luna` | Choosing tools during a call |
| `NORA_JUDGE_MODEL` | `gpt-6.2-astra` | Reviewing failed accuracy checks only |

Older models work for answers too. See the [setup guide](docs/setup.md#models).

## Tech stack

| Part | Built with |
| --- | --- |
| Page | React, TypeScript, Vite and PDF.js |
| Server | Python, FastAPI and Pydantic |
| Agent | LangGraph |
| Voice and camera | OpenAI's live model over WebRTC |
| Reading PDFs | pdfplumber, and OpenAI vision for scans |
| Other AI apps | Model Context Protocol (MCP) |
| Tests and checks | pytest, Playwright, Ruff, Gitleaks and GitHub Actions |
| Seeing each step | Arize Phoenix |
| Deployment | Docker |

Built with AI-assisted development, and verified with 800+ automated tests and scored evaluations.

[The full tech stack](docs/design.md#tech-stack)

## Nora's report card

| 15 of 15 | 27 of 27 | 31 of 31 | 3.5 seconds | 0.6 cents |
| :---: | :---: | :---: | :---: | :---: |
| new questions answered right | times she said "I don't know" when she should | wrong sentences caught, with 1 false alarm | for a typical answer | for an average answer |

She was tested with real calls to the models, on December 26, 2026. Code marks every answer against the facts, the page and the quote.

| What was tested | Score | What it shows |
| --- | --- | --- |
| Questions she had never been tuned on | **15 of 15** | Facts, dates and pages all right. An earlier run the same evening scored 14 of 15 |
| Questions also used for tuning | **84 of 84** | Nothing broke |
| Citing an expected page | **146 of 146** | Over the handbook and uploaded PDFs |
| Saying so when there is no answer | **27 of 27** | 22 of them never used for tuning. She doesn't guess |
| Hard PDFs, never tuned on | **53 of 58** | Columns, footnotes, long tables, and rough scans of each. The 5 misses were right in other words, such as "$0" for "free", but the check is strict |
| Photos of made-up letters | **21 of 21** | Seven kinds of letter, all read correctly |
| Finding the page in a PDF of 496 | **95 of 95** | A made-up guide with much the same words on every page. [How it was tested](docs/accuracy.md#very-long-pdfs) |
| Simpler PDFs, also used for tuning | **31 of 31** | A lease, a two-column report, a guide with tables, and one with hidden orders to the AI |
| Heads-ups and agent jobs, never tuned on | **8 of 9** | The miss gave the advice in the answer, not as a heads-up |
| The sentence check, on wrong sentences | **31 of 31** | Every one was caught |
| The sentence check, on right sentences | **30 of 31** | The other was a false alarm, which costs a second try and rarely the answer |
| Speed, over 99 questions | **95% within 8.8 seconds** | Half came within 3.5. An appeal takes up to about 20 |

**She got better at not leaving things out.** On questions kept apart for testing, she went from missing 14 of 99 important facts, such as a cost or a condition, to missing 3. An AI model marks this one, so it is a close estimate.

**The code is tested too.** More than 800 automated tests run without a key and never call OpenAI: about 550 unit tests, 170 integration tests that go through the whole server, and 100 end-to-end visits in a real browser with Playwright. Only the scores above need real calls. [How to run both](docs/accuracy.md)

**What the marks don't say.** These are small samples, and answers vary from run to run. The PDFs were made up for the tests, so real ones will be harder. Of a very long PDF she reads only the pages that fit the question, so she [could miss one](docs/accuracy.md#very-long-pdfs). She can still misread a real quote.

[Every failure](docs/test-report.md) · [How the tests stay fair](docs/accuracy.md)

## Quick start

You need Python 3.12, Node 20 or later, and an OpenAI API key.

1. **Get the code.**

   ```bash
   git clone https://github.com/sujitha-rao/Nora-Knows.git
   cd Nora-Knows
   ```

2. **Install it.**

   ```bash
   python3 -m venv .venv && .venv/bin/pip install -c requirements.lock -e ".[dev]"
   (cd frontend && npm install && npm run build)
   ```

3. **Add your key.** Run this, then paste your key into `.env`, which Git ignores.

   ```bash
   cp .env.example .env
   ```

4. **Add the handbook.** Save the [PDF](https://www.aetnabetterhealth.com/content/dam/aetna/medicaid/illinois/pdf/ABHIL_Member_Handbook.pdf) with your browser. It is Aetna's document, so it isn't in this repo.

   ```bash
   .venv/bin/python -m nora.handbook.ingest ~/Downloads/ABHIL_Member_Handbook.pdf
   ```

5. **Start Nora.** Then open <http://localhost:8000>.

   ```bash
   .venv/bin/uvicorn nora.main:app --port 8000
   ```

6. **Sign in.** Press **Try the demo**, or type `demo` as both the username and the password. For an account of your own, which can also keep chats and due dates on your device, run this in a second terminal in the same folder. It asks you to choose a password.

   ```bash
   .venv/bin/python -m nora.users add NAME
   ```

**Ask her:**

- "Can I get a ride to my doctor?"
- "My contact lenses cost $200. How much would I pay?"
- "¿Cuántos días tengo para apelar una carta de negación?" She answers in Spanish.
- "Does my plan cover acupuncture?" The handbook doesn't say, so she tells you, and offers to check official websites.

[More to try](docs/features.md#try-these), and the [setup guide](docs/setup.md) for VS Code, accounts and other models.

## Look inside

| Curious about | Open |
| --- | --- |
| How a PDF becomes text she can quote | [`handbook/`](backend/nora/handbook), which reads pages, tables and charts |
| How she answers, and follows the conversation | [`answers/`](backend/nora/answers) |
| How she handles an appeal, step by step | [The LangGraph agent](docs/agent.md) |
| How keys and private details stay private | [Privacy and security](docs/privacy-and-security.md), and what real health records would still need |
| What happens when something fails | [When something breaks](docs/operations.md#when-something-breaks) |
| How to watch her think, step by step | [Observability](docs/observability.md) |
| How to put her online and keep her running | [Operations](docs/operations.md), with Docker |
| How to ask her from Claude or ChatGPT | [Nora for other AI apps](docs/ai-apps.md) |
| Where everything lives, and how to join in | [The code map](docs/design.md#where-things-are) and [Contributing](CONTRIBUTING.md) |

## Limits and what's next

| Today | Next |
| --- | --- |
| Voice, camera and appeals work only with the handbook | Bring them to your own PDFs |
| One PDF per chat, with up to 20 scanned pages | Compare several documents, and read longer scans |
| Your own PDFs have no web search | A search button you approve, marked "Not from your PDF" |
| Tested only in Chrome, and uploads only with made-up PDFs | Safari, real phones, screen readers and real-world PDFs |
| A demo, not ready for real health records | A security and privacy review before real use |

[All the limits](docs/limitations.md)

---

<sub>An independent project by Sujitha Suresh Rao. It is not run by Aetna, and it is not legal or medical advice. Please use made-up details only. The code is under the [MIT License](LICENSE), which does not cover Aetna's handbook or the parts of it seen in the pictures.</sub>
