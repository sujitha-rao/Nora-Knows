# The appeal and appointment agent

A question is one checked answer, so plain code handles it. An appeal or an appointment takes several steps, and which ones depends on what the member has and says. For that, Nora has one agent, built as a [LangGraph](https://docs.langchain.com/oss/python/langgraph/overview) graph in [`graph.py`](../backend/nora/agent/graph.py).

```mermaid
flowchart TD
  Q([Help me fight this]) --> D{{"Decide the next step<br/>(the model)"}}
  D --> R[Read the letter] --> D
  D --> W[Work out the due dates] --> D
  D --> L[Look it up in the handbook] --> D
  D --> A[/"Ask the member and wait"/]
  A -->|Yes| F[Draft the letter, once] --> D
  A -->|No, or a change| D
  D --> C[Check every quote, number and date]
  C -->|Something is wrong, once| D
  C -->|All good| E([Show it to the member])
  classDef model fill:#e6daf0,stroke:#653283,color:#2a1838
  classDef code fill:#f7f4fa,stroke:#8b7a99,color:#2a1838
  classDef member fill:#4a2560,stroke:#2a1838,color:#ffffff
  class D model
  class R,W,L,F,C code
  class A,Q,E member
```

The same picture for the video is in [`images/agent-graph.png`](images/agent-graph.png).

## The exact graph

LangGraph draws this one from the code, and a test compares the two, so it can't fall behind. Dotted lines are choices.

```mermaid
---
config:
  flowchart:
    curve: linear
---
graph TD;
	__start__([<p>__start__</p>]):::first
	decide(decide)
	letter_facts(letter_facts)
	look_up(look_up)
	appeal_dates(appeal_dates)
	appointment_dates(appointment_dates)
	draft_appeal(draft_appeal)
	ask_member(ask_member)
	check(check)
	__end__([<p>__end__</p>]):::last
	__start__ --> decide;
	appeal_dates --> decide;
	appointment_dates --> decide;
	ask_member -.-> decide;
	ask_member -.-> draft_appeal;
	check -.-> __end__;
	check -.-> decide;
	decide -.-> __end__;
	decide -.-> appeal_dates;
	decide -.-> appointment_dates;
	decide -.-> ask_member;
	decide -.-> check;
	decide -.-> letter_facts;
	decide -.-> look_up;
	draft_appeal -.-> __end__;
	draft_appeal -.-> decide;
	letter_facts --> decide;
	look_up --> decide;
	classDef default fill:#f2f0ff,line-height:1.2
	classDef first fill-opacity:0
	classDef last fill:#bfb6fc
```

| Step | What it does | Who decides |
| --- | --- | --- |
| `decide` | Picks the next tool, or writes the last message | The model |
| `letter_facts` | Gives what was read from the member's letter | Code |
| `appeal_dates`, `appointment_dates` | Work out the due dates, only from a date the member or the letter gave | Code |
| `look_up` | Asks the handbook, at most twice | The engine that answers typed questions |
| `ask_member` | Shows the date and the service, and waits for Yes, No or a change | The member |
| `draft_appeal` | Writes the letter, once | The letter writer, with the facts from code |
| `check` | Checks every quote, number, date and sentence of the last message, and sends it back once if something is wrong | Code and a small model |

An appeal usually goes: read the letter, work out the dates, ask, draft, look up how to send it, check.

## What keeps it safe

- **No path around the member.** Only `ask_member` leads to `draft_appeal`, and a test checks that. After the pause LangGraph runs the paused step again from its start, so drafting is a step of its own. That way one yes writes one letter.
- **The pause belongs to one browser.** The graph's place is saved in memory, inside the waiting job. It goes after 15 minutes, when the member signs out or starts a new chat, or when Nora restarts. Nothing is written to disk, and the browser gets only a random id.
- **Limits.** At most 8 model calls for a job, pauses included, and 120 seconds without a reply. Each call counts toward the daily budget. Cancel stops the work.
- **Nothing goes to LangSmith.** LangGraph installs its tracing library, which could send members' words to an outside service. It is switched off in code, over any setting on the computer.

## Changing it

To add a tool, write its arguments and its code in [`tools.py`](../backend/nora/agent/tools.py) and mention it in [`prompts.py`](../backend/nora/agent/prompts.py). It becomes a step of the graph by itself. The picture's test then fails until you paste the new picture here:

```bash
.venv/bin/python -c "from nora.agent import graph, tools; print(graph.build(None, tools.make_tools(None, None), None).compile().get_graph().draw_mermaid())"
```
