<h1><img src="docs/images/banner.svg" alt="Nora Knows: answers from your handbook, with proof. A question about a ride to the doctor, the two highlighted lines on page 34 that answer it, and Nora's reply with a numbered marker for each line." width="100%"></h1>

A health plan handbook has 61 pages, and the one line you need is in there somewhere. **Nora finds it, explains it in plain words, and shows you the line.** Ask by typing, by voice, or by holding a letter up to the camera.

<!-- DEMO VIDEO: replace the line below with **▶ [Watch the demo](your link)** once it is recorded. -->
**▶ Demo video:** coming soon

[Run it](#run-it) · [How it works](#how-an-answer-earns-its-place) · [Scores](#the-scores-misses-included) · [Assignment checklist](#where-to-find-what-the-assignment-asks-for) · [![CI status on the main branch](https://github.com/sujitha-rao/Nora-Knows/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/sujitha-rao/Nora-Knows/actions/workflows/ci.yml)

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
| Show her the letter. She works out the due dates, stops for your yes, then drafts the appeal. | A lease, a report, a manual. Same proof, in a chat that never mixes with the handbook. |

She also answers in 15 languages, notices when an appointment means you should book a free ride, and says so when the handbook has no answer. [See everything she can do](docs/features.md).

<sub>The clips show the real app with made-up details. Only the waiting is cut short.</sub>

## How an answer earns its place

```mermaid
flowchart LR
  Q(["Type, talk or<br/>show a letter"]) --> M["GPT-6.2 Sol reads<br/>the whole handbook"]
  M --> C{"Code: is every<br/>quote real?"}
  C -->|yes| S{"GPT-6 Luna: does it<br/>back up the sentence?"}
  S -->|yes| A(["Answer, with<br/>its proof"])
  C -->|"no, once"| M
  S -->|"no, once"| M
  classDef person fill:#4a2560,stroke:#8b7a99,color:#ffffff
  classDef model fill:#e6daf0,stroke:#653283,color:#2a1838
  class Q,A person
  class M,C,S model
```

She gets one more try, not two. After that, an answer with a made-up quote is withheld, and so is anything the second model says the handbook contradicts. If that model can't be reached, an answer about a deadline, a cost or coverage gives way to the handbook's own words.

Three choices worth arguing about:

1. **No vector database.** The handbook is about 24,000 tokens, so the model reads all of it every time. Search could miss the right page. This can't.
2. **One agent, not a team.** Questions always take the same steps, so plain code runs them. Only appeals and appointments need an agent that picks its next step.
3. **Models read, code decides.** Dates, quotes and what happens after a failed check are never left to a model.

[The full design and the reasons behind it](docs/design.md)

## The scores, misses included

From one full run on December 25, 2026. These are small samples, and answers vary from run to run.

| Result | What it measures |
| --- | --- |
| **14 of 15** | questions she had never been tuned on, by code's strict check. The AI judge accepted the wording of the miss |
| **21 of 21** | photos of made-up letters read correctly |
| **3.6 seconds** | for half the answers. 95% came within 8.8 |
| **0.6 cents** | for an average answer |

She can still misread a real quote or leave something out, and she isn't ready for real health records. See [every failure](docs/test-report.md), [how the tests stay fair](docs/accuracy.md) and [what she can't do yet](docs/limitations.md).

## Run it

You need Python 3.12, Node 20 or later, and an OpenAI API key.

```bash
python3 -m venv .venv && .venv/bin/pip install -c requirements.lock -e ".[dev]"
(cd frontend && npm install && npm run build)
cp .env.example .env
```

Paste your key into `.env`, which Git ignores. Then save the [handbook PDF](https://www.aetnabetterhealth.com/content/dam/aetna/medicaid/illinois/pdf/ABHIL_Member_Handbook.pdf) with your browser. It is Aetna's document, so it isn't in this repo.

```bash
.venv/bin/python -m nora.handbook.ingest ~/Downloads/ABHIL_Member_Handbook.pdf
.venv/bin/uvicorn nora.main:app --port 8000
```

Open <http://localhost:8000>, press **Try the demo**, and ask "My contact lenses cost $200. How much would I pay?" The [setup guide](docs/setup.md) covers VS Code, accounts and other models.

## Where to find what the assignment asks for

| Asked for | Where it is |
| --- | --- |
| Reading a complex PDF | [`handbook/`](backend/nora/handbook) turns pages, tables and charts into text that can be searched and quoted |
| Context-aware conversation | [`answers/`](backend/nora/answers) for questions, [the agent](docs/agent.md) for appeals and appointments |
| Modular, maintainable code | [Where things are](docs/design.md#where-things-are) and [how to contribute](CONTRIBUTING.md) |
| Unit, integration and end-to-end tests | [Tests and accuracy](docs/accuracy.md), run by [GitHub Actions](.github/workflows/ci.yml) without calling OpenAI |
| Logging and error handling | [Observability](docs/observability.md) and [when something breaks](docs/operations.md#when-something-breaks) |
| Security and privacy, with GDPR | [Privacy and security](docs/privacy-and-security.md) |
| Deployment and maintenance | [Operations](docs/operations.md), with Docker |

<a name="models"></a>
**Built with** OpenAI GPT-6.2 Sol (answers and letters), GPT-6 Luna (sentence check) and GPT-Live-1.2 (voice and camera), LangGraph, FastAPI, React, TypeScript, PDF.js and MCP. Every model is [a setting](docs/setup.md#models).

---

<sub>An independent demo by Sujitha Suresh Rao. It is not run by Aetna, and it is not legal or medical advice. Please use made-up details only. The code is under the [MIT License](LICENSE), which does not cover Aetna's handbook or the parts of it seen in the pictures.</sub>
