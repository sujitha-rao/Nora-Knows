"""The agent as a graph: which step can follow which. LangGraph runs it and holds the pause.

    decide -> a tool -> decide -> ... -> ask_member (waits) -> draft_appeal -> decide -> check

The model chooses the next step in `decide`. Code owns everything that must not be up to a model:
the only way to `draft_appeal` is through `ask_member`, and every last message goes to `check`.

What the graph saves at a pause is only the conversation with the model. The facts that code worked
out are on the Job, which every step is handed and which is never saved or sent out.
"""

import logging
import operator
from collections.abc import Awaitable, Callable
from typing import Annotated, Literal, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.runtime import Runtime
from langgraph.types import Command, interrupt

from nora.agent import prompts
from nora.agent.job import MAX_MODEL_CALLS, Job
from nora.agent.model import AgentReply, CarefulModel
from nora.agent.tools import Tool, proposal_for, why_not_draft
from nora.answers.prompts import fix_request

log = logging.getLogger(__name__)

# Added by OpenAI's Python library when it reads a reply. The API does not accept them back.
READ_BY_LIBRARY = {"parsed_arguments": True, "content": {"__all__": {"parsed"}}}


class JobState(TypedDict):
    """What moves from step to step."""

    items: Annotated[list[dict], operator.add]  # the conversation with the model, so far
    asked: dict | None  # the tool the model wants now, or None after its last message
    fixing: bool  # is the last message being corrected? That happens once


def _output(state: JobState, text: str) -> dict:
    """The result of the tool that was asked for, as the model expects it."""
    return {"type": "function_call_output", "call_id": state["asked"]["call_id"], "output": text}


def build(
    model: CarefulModel,
    tools: dict[str, Tool],
    check: Callable[[Job], Awaitable[list[str]]],
) -> StateGraph:
    """Lay out the steps. `check` tests the last message on the job and lists what is wrong."""
    offered = [tool.offer(name) for name, tool in tools.items()]

    async def decide(state: JobState, runtime: Runtime[Job]) -> dict:
        """Let the model pick a tool or write its last message."""
        job = runtime.context
        rules = prompts.instructions(job.today, job.language)
        response = await model.next_step(job, rules, state["items"], offered)
        said, asked = [], None
        for item in response.output:
            said.append(item.model_dump(mode="json", exclude_unset=True, exclude=READ_BY_LIBRARY))
            if item.type == "function_call":
                asked = {"name": item.name, "arguments": item.arguments, "call_id": item.call_id}
                break  # one tool at a time, whatever the model sends
            if item.type == "message":
                text = "".join(getattr(part, "text", "") for part in item.content)
                job.reply = AgentReply.model_validate_json(text)
        return {"items": said, "asked": asked}

    def after_decide(state: JobState, runtime: Runtime[Job]) -> str:
        """Go to the tool that was asked for. For a draft, go to the member instead."""
        if state["asked"] is None:
            return "check"
        if state["asked"]["name"] != "draft_appeal":
            return state["asked"]["name"]
        # A correction to the last message must not turn into a new draft.
        possible = why_not_draft(runtime.context, _arguments(state)) is None
        return END if state["fixing"] and possible else "ask_member"

    def _arguments(state: JobState):
        """What the model gave the tool, checked against the tool's own list."""
        return tools[state["asked"]["name"]].given.model_validate_json(state["asked"]["arguments"])

    async def use_tool(state: JobState, runtime: Runtime[Job]) -> dict:
        """Run the tool that was asked for. If it fails, the job stops."""
        run = tools[state["asked"]["name"]].run
        return {"items": [_output(state, await run(runtime.context, _arguments(state)))]}

    async def ask_member(
        state: JobState, runtime: Runtime[Job]
    ) -> Command[Literal["draft_appeal", "decide"]]:
        """Wait for the member's yes, no or change. If no draft is possible, don't ask.

        After the wait LangGraph runs this step again from its first line. So nothing here may
        write a letter: drafting is a step of its own, and it runs once.
        """
        job = runtime.context
        given = _arguments(state)
        if refused := why_not_draft(job, given):
            return Command(goto="decide", update={"items": [_output(state, refused)]})
        job.proposal = proposal_for(job, given)
        reply = interrupt(job.proposal.model_dump(mode="json"))
        if reply["reply"] == "yes":
            job.agreed = job.proposal
            return Command(goto="draft_appeal")
        if reply["reply"] == "change" and reply["words"].strip():
            # A correction replaces earlier dates, so only it may back up a new one.
            job.words = f"{job.words} {reply['words']}"
            note = prompts.change_note(reply["words"])
        else:
            note = prompts.SAID_NO
        return Command(goto="decide", update={"items": [_output(state, note)]})

    def after_draft(_: JobState, runtime: Runtime[Job]) -> str:
        """If the reason for the appeal showed danger, stop. Help comes before the letter."""
        appeal = runtime.context.appeal
        return END if appeal and appeal.crisis else "decide"

    async def check_reply(
        state: JobState, runtime: Runtime[Job]
    ) -> Command[Literal["decide", "__end__"]]:
        """Check the last message like any other answer, with one chance to fix it."""
        job = runtime.context
        problems = await check(job)
        may_fix = not state["fixing"] and job.model_calls < MAX_MODEL_CALLS
        if problems and may_fix and job.reply.status != "emergency":
            log.warning("job_retry problems=%d", len(problems))
            again = {"role": "user", "content": fix_request(problems)}
            return Command(goto="decide", update={"items": [again], "fixing": True})
        return Command(goto=END)

    graph = StateGraph(JobState, context_schema=Job)
    graph.add_node("decide", decide)
    for name in tools:
        graph.add_node(name, use_tool)
        if name != "draft_appeal":
            graph.add_edge(name, "decide")
    graph.add_node("ask_member", ask_member)
    graph.add_node("check", check_reply)
    graph.add_edge(START, "decide")
    free = [name for name in tools if name != "draft_appeal"]  # only ask_member leads to a draft
    graph.add_conditional_edges("decide", after_decide, [*free, "ask_member", "check", END])
    graph.add_conditional_edges("draft_appeal", after_draft, ["decide", END])
    return graph
