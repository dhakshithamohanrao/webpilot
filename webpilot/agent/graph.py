"""The agent loop as a LangGraph state machine.

observe -> plan -> act -> observe -> verify -> plan ... -> finish
"""

from __future__ import annotations

import time
from collections.abc import Callable
from typing import Any, Protocol

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from webpilot.actions.executor import ActionResult, BrowserSession
from webpilot.actions.schema import Action, AskHuman, Click, Finish, Select, Type
from webpilot.agent.state import AgentState, Caps, Status, StepRecord
from webpilot.agent.verifier import Check, check_by_rules
from webpilot.models.base import ModelError, Proposal, Usage, VisionLLM
from webpilot.perception.page_state import PageState
from webpilot.perception.set_of_marks import draw_marks

_SAME_FAILURE_LIMIT = 3


class Recorder(Protocol):
    def screenshot(self, step: int, png: bytes) -> None: ...
    def step(self, record: StepRecord) -> None: ...


class _Pending(BaseModel):
    """A step between being chosen and being checked."""

    proposal: Proposal
    before: PageState
    usage: Usage
    started: float
    result: ActionResult | None = None
    answer: str | None = None


class _GraphState(AgentState):
    page: PageState | None = None
    image: bytes = b""
    pending: _Pending | None = None


def run_agent(
    goal: str,
    session: BrowserSession,
    model: VisionLLM,
    *,
    caps: Caps | None = None,
    ask: Callable[[str], str] | None = None,
    recorder: Recorder | None = None,
    stop_when: Callable[[], bool] | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> AgentState:
    """Work on `goal` from the page the session is showing, until done or out of budget."""
    limits = caps or Caps()
    begun = clock()

    def time_left() -> float:
        return limits.max_seconds - (clock() - begun)

    def observe(state: _GraphState) -> dict[str, Any]:
        page, png = session.observe()
        image = draw_marks(png, page.elements)
        if recorder:
            recorder.screenshot(len(state.steps) + (state.pending is not None), image)
        return {"page": page, "image": image}

    def over_budget(state: _GraphState) -> tuple[Status, str] | None:
        if stop_when and stop_when():
            return "stopped", "the task ended"
        if len(state.steps) >= limits.max_steps:
            return "step_cap", f"stopped after {limits.max_steps} steps"
        if time_left() <= 0:
            return "time_cap", f"stopped after {limits.max_seconds:g} seconds"
        if state.usage.cost_usd >= limits.max_cost_usd:
            return "cost_cap", f"stopped at {state.usage.cost_usd:.3f} USD"
        return None

    def plan(state: _GraphState) -> dict[str, Any]:
        if over := over_budget(state):
            return {"status": over[0], "message": over[1]}
        assert state.page is not None  # noqa: S101  (set by observe)
        started = clock()
        try:
            proposal, usage = model.propose_action(
                state.goal, state.page, state.image, state.history(), timeout_s=time_left()
            )
        except ModelError as error:
            late = time_left() <= 0
            return {
                "status": "time_cap" if late else "model_error",
                "message": str(error),
                "usage": state.usage + error.usage,
            }
        pending = _Pending(proposal=proposal, before=state.page, usage=usage, started=started)
        return {"pending": pending, "usage": state.usage + usage}

    def act(state: _GraphState) -> dict[str, Any]:
        pending = state.pending
        assert pending is not None  # noqa: S101
        action = pending.proposal.action
        answer = None
        if isinstance(action, AskHuman):
            if ask is None:
                result = ActionResult(ok=False, error="nobody is available to answer")
            else:
                answer = ask(action.question)
                result = ActionResult(ok=True)
        elif isinstance(action, Finish):
            result = ActionResult(ok=True)
        else:
            result = session.execute(action)
        return {"pending": pending.model_copy(update={"result": result, "answer": answer})}

    def verify(state: _GraphState) -> dict[str, Any]:
        pending, page = state.pending, state.page
        assert pending is not None  # noqa: S101
        assert pending.result is not None  # noqa: S101
        assert page is not None  # noqa: S101
        action = pending.proposal.action
        check = check_by_rules(action, pending.result, pending.before, page)
        usage = Usage()
        if check.outcome == "unsure" and time_left() > 0:
            expected = (
                f"This goal has been fully reached: {state.goal}"
                if isinstance(action, Finish)
                else f"This step has taken effect: {action.reason}"
            )
            try:
                verdict, usage = model.check(expected, page, state.image, timeout_s=time_left())
                check = Check(
                    outcome="ok" if verdict.ok else "failed",
                    detail=verdict.explanation,
                    by="model",
                )
            except ModelError as error:
                usage = error.usage
        record = StepRecord(
            number=len(state.steps) + 1,
            url=pending.before.url,
            mode=pending.before.mode,
            plan=pending.proposal.plan,
            action=action,
            target=_describe(action, pending.before),
            answer=pending.answer,
            check=check,
            usage=pending.usage + usage,
            seconds=round(clock() - pending.started, 3),
        )
        if recorder:
            recorder.step(record)
        update: dict[str, Any] = {
            "steps": [*state.steps, record],
            "usage": state.usage + usage,
            "pending": None,
        }
        # An unconfirmed "finished" is not a success: the agent has to carry on.
        if isinstance(action, Finish) and check.outcome == "ok":
            update |= {
                "status": "success" if action.success else "gave_up",
                "message": action.summary,
            }
        elif _is_stuck(update["steps"]):
            update |= {"status": "stuck", "message": f"kept failing: {check.detail}"}
        return update

    def running(state: _GraphState) -> bool:
        return state.status == "running"

    graph = StateGraph(_GraphState)
    graph.add_node("observe", observe)
    graph.add_node("plan", plan)
    graph.add_node("act", act)
    graph.add_node("verify", verify)
    graph.add_node("finish", lambda state: {"page": None, "image": b"", "pending": None})
    graph.add_edge(START, "observe")
    graph.add_conditional_edges(
        "observe", lambda s: "verify" if s.pending else "plan", ["verify", "plan"]
    )
    graph.add_conditional_edges(
        "plan", lambda s: "act" if running(s) else "finish", ["act", "finish"]
    )
    graph.add_edge("act", "observe")
    graph.add_conditional_edges(
        "verify", lambda s: "plan" if running(s) else "finish", ["plan", "finish"]
    )
    graph.add_edge("finish", END)
    final = graph.compile().invoke(
        _GraphState(goal=goal), {"recursion_limit": limits.max_steps * 4 + 10}
    )
    return AgentState.model_validate({name: final[name] for name in AgentState.model_fields})


def _describe(action: Action, page: PageState) -> str:
    """Name the target in words, because its number is different at the next step."""
    if isinstance(action, Click | Type | Select) and action.element_id is not None:
        element = page.element(action.element_id)
        return f'{element.role} "{element.name}"' if element else f"#{action.element_id}"
    return ""


def _is_stuck(steps: list[StepRecord]) -> bool:
    last = steps[-_SAME_FAILURE_LIMIT:]
    attempts = {
        (s.target, s.action.model_dump_json(exclude={"reason", "element_id", "summary"}))
        for s in last
    }
    return (
        len(last) == _SAME_FAILURE_LIMIT
        and len(attempts) == 1
        and all(s.check.outcome == "failed" for s in last)
    )
