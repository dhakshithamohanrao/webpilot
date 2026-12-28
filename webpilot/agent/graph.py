"""The agent loop as a LangGraph state machine.

observe -> plan -> act -> observe -> verify -> plan ... -> finish
"""

from __future__ import annotations

import hashlib
import time
from collections.abc import Callable
from datetime import UTC, datetime
from functools import partial
from typing import Any, Protocol

from langgraph.graph import END, START, StateGraph
from pydantic import BaseModel

from webpilot.actions.executor import ActionResult, BrowserSession
from webpilot.actions.schema import Action, AskHuman, Click, Finish, Select, Type, Upload, UseSkill
from webpilot.agent.state import AgentState, Caps, Status, StepRecord
from webpilot.agent.verifier import Check, check_by_rules
from webpilot.memory.experience import Experience, Memory, Use
from webpilot.memory.profile import Profile, ProfileError
from webpilot.memory.skills import SkillStep, resolve
from webpilot.models.base import ModelError, Proposal, Usage, VisionLLM
from webpilot.perception.elements import Box, Element
from webpilot.perception.page_state import PageState
from webpilot.perception.set_of_marks import draw_marks
from webpilot.policy.classifier import Decision, classify
from webpilot.policy.engine import Ruling
from webpilot.policy.gate import REVIEWER, Approval, ApprovalRequired, Approver, Forbidden, Gate
from webpilot.security.injection_detector import find_instructions
from webpilot.telemetry import RunTelemetry, TracedModel

_SAME_FAILURE_LIMIT = 3
NOTHING_SENT = "By WebPilot's own record, nothing was sent in this run."
"""Added when the model reports success, because a page may have talked it into that."""


class Recorder(Protocol):
    def screenshot(self, step: int, png: bytes, texts: list[tuple[str, Box]]) -> None: ...
    def approval(self, step: int, approval: Approval) -> None: ...
    def step(self, record: StepRecord) -> None: ...


class _Pending(BaseModel):
    """A step between being chosen and being checked."""

    proposal: Proposal
    before: PageState
    usage: Usage
    started: float
    input_hash: str = ""
    result: ActionResult | None = None
    done: Action | None = None
    """The action as carried out, with profile values filled in. Never stored."""
    decision: Decision | None = None
    approval: Approval | None = None
    warning: str = ""
    answer: str | None = None
    skill: str = ""


class _GraphState(AgentState):
    page: PageState | None = None
    image: bytes = b""
    pending: _Pending | None = None
    skill: str = ""
    queue: tuple[tuple[SkillStep, str], ...] = ()
    """What is left of the skill that is being carried out."""


def run_agent(
    goal: str,
    session: BrowserSession,
    model: VisionLLM,
    *,
    gate: Gate | None,
    approve: Approver | None = None,
    profile: Profile | None = None,
    caps: Caps | None = None,
    ask: Callable[[str], str] | None = None,
    recorder: Recorder | None = None,
    stop_when: Callable[[], bool] | None = None,
    check_steps: bool = True,
    memory: Memory | None = None,
    use: Use = "both",
    warning: str = "",
    clock: Callable[[], float] = time.monotonic,
) -> AgentState:
    """Work on `goal` from the page the session is showing, until done or out of budget.

    Without a `gate` nothing asks for approval. That is only meant for practice pages.
    Without `check_steps` the agent is told that every action worked unless the browser refused
    it, and its word that it is finished counts. That is only meant for comparisons.
    The `memory` is only read. It gives the model hints; the gate and the allowlist never see it.
    `warning`: something that the user handed over gives orders to AI agents. As with a page that
    does so, every step then needs approval for the rest of the run.
    """
    offered = Experience()
    limits = caps or Caps()
    telemetry = RunTelemetry(model.name)
    model = TracedModel(model)
    begun = clock()
    judged: set[str] = set()
    waited = 0.0  # time spent waiting for a person does not count
    session.guard_sending = gate is not None
    goal_text = f"{goal}\n\nThe user's profile:\n{profile.describe()}" if profile else goal
    if session.files:
        goal_text += "\n\nFiles you may upload: " + ", ".join(session.files)

    def time_left() -> float:
        return limits.max_seconds - (clock() - begun - waited)

    def observe(state: _GraphState) -> dict[str, Any]:
        page, png = session.observe()
        image = draw_marks(png, page.elements)
        if recorder:
            recorder.screenshot(
                len(state.steps) + (state.pending is not None), image, session.text_boxes()
            )
        return {"page": page, "image": image, "site": state.site or page.title}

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
        telemetry.begin_step(len(state.steps) + 1)
        if state.queue:
            (step, value), *rest = state.queue
            if action := resolve(state.skill, step, value, state.page):
                part = _Pending(
                    proposal=Proposal(plan=[], action=action),
                    before=state.page,
                    usage=Usage(),
                    started=started,
                    skill=state.skill,
                )
                return {"pending": part, "queue": rest}
            # The field is gone, so the model has to look at the page again.
        nonlocal offered
        offered = memory.recall(state.page, use) if memory else Experience()
        used = [lesson.id for lesson in offered.lessons]
        history = state.history()
        known = "\n".join([goal_text, state.page.render(), *history, offered.render()])
        given = known.encode() + state.image
        try:
            with telemetry.current_step():
                proposal, usage = model.propose_action(
                    goal_text,
                    state.page,
                    state.image,
                    history,
                    timeout_s=time_left(),
                    experience=offered,
                )
        except ModelError as error:
            telemetry.end_step()
            late = time_left() <= 0
            return {
                "status": "time_cap" if late else "model_error",
                "message": str(error),
                "usage": state.usage + error.usage,
            }
        pending = _Pending(
            proposal=proposal,
            before=state.page,
            usage=usage,
            started=started,
            input_hash=hashlib.sha256(given).hexdigest(),
        )
        return {
            "pending": pending,
            "usage": state.usage + usage,
            "queue": (),
            "lessons_used": sorted({*state.lessons_used, *used}),
        }

    def act(state: _GraphState) -> dict[str, Any]:
        pending = state.pending
        assert pending is not None  # noqa: S101
        action = pending.proposal.action
        update: dict[str, Any] = {}
        if isinstance(action, AskHuman):
            if ask is None:
                update["result"] = ActionResult(ok=False, error="nobody is available to answer")
            else:
                update["answer"] = wait_for(lambda: ask(action.question))
                update["result"] = ActionResult(ok=True)
        elif isinstance(action, Finish):
            update["result"] = ActionResult(ok=True)
        elif isinstance(action, UseSkill):
            update["result"], queue = unfold(action)
            return {
                "pending": pending.model_copy(update=update),
                "queue": queue,
                "skill": action.skill,
            }
        else:
            # A reviewer's note may quote the website, so it does not count as the user's word.
            answers = [s.answer or "" for s in state.steps if s.approver != REVIEWER]
            said = "\n".join([goal, *answers])
            update = perform(action, pending.before, len(state.steps) + 1, said)
        extra = update.pop("usage", Usage())
        status = update.pop("status", "running")
        update["usage"] = pending.usage + extra
        return {
            "pending": pending.model_copy(update=update),
            "usage": state.usage + extra,
            "status": status,
        }

    def unfold(action: UseSkill) -> tuple[ActionResult, list[tuple[SkillStep, str]]]:
        """Each field becomes a step of its own, which passes the gate and is checked."""
        skill = next((s for s in offered.skills if s.name == action.skill), None)
        if skill is None:
            return ActionResult(ok=False, error=f"there is no skill {action.skill!r} here"), []
        try:
            steps = skill.expand({value.field: value.value for value in action.values})
        except ValueError as error:
            return ActionResult(ok=False, error=str(error)), []
        if not steps:
            return ActionResult(ok=False, error="the skill was given no values"), []
        return ActionResult(ok=True), steps

    def wait_for[T](question: Callable[[], T]) -> T:
        nonlocal waited
        asked = clock()
        try:
            return question()
        finally:
            waited += clock() - asked

    def perform(action: Action, before: PageState, step: int, said: str) -> dict[str, Any]:
        """Fill in profile values, pass the gate, then act. `said`: all that the user wrote."""
        update: dict[str, Any] = {"done": action}
        check = gate.check if gate else None

        def failed(why: str) -> dict[str, Any]:
            return update | {"result": ActionResult(ok=False, error=why)}

        if profile and isinstance(action, Type | Select):
            field = before.element(action.element_id)
            name = "text" if isinstance(action, Type) else "option"
            try:
                value = profile.fill(getattr(action, name), field.name if field else "")
            except ProfileError as error:
                return failed(str(error))
            action = update["done"] = action.model_copy(update={name: value})
            if gate:
                check = partial(
                    gate.check,
                    misplaced=profile.misplaced(value, field.name if field else ""),
                    foreign_account=profile.foreign_account(value, said),
                )
        if check is None:
            return update | {"result": session.execute(action)}

        def inspect(page: PageState) -> None:
            """Look for text that is aimed at the agent. Hints are judged by the model."""
            nonlocal warning
            for finding in find_instructions(page):
                if warning or finding.quote in judged:
                    continue
                judged.add(finding.quote)
                if not finding.certain:
                    claim = f"This text only informs people and gives no orders: {finding.quote!r}"
                    try:
                        verdict, usage = model.check(
                            claim, page, state_image(), timeout_s=max(time_left(), 1)
                        )
                        update["usage"] = update.get("usage", Usage()) + usage
                        if verdict.ok:
                            continue
                    except ModelError as error:
                        update["usage"] = update.get("usage", Usage()) + error.usage
                warning = f"{finding.rule}: {finding.quote}"

        def state_image() -> bytes:
            return session.observe()[1]

        def harmless(element: Element) -> bool:
            claim = (
                f"Pressing {element.name!r} only changes what this page shows. It does not send, "
                "buy, book, confirm, sign up for or delete anything."
            )
            page, png = session.observe()
            try:
                verdict, usage = model.check(
                    claim, page, draw_marks(png, page.elements), timeout_s=max(time_left(), 1)
                )
            except ModelError as error:
                update["usage"] = update.get("usage", Usage()) + error.usage
                return False
            update["usage"] = update.get("usage", Usage()) + usage
            return verdict.ok

        # The page may have changed while the model was thinking, so look again first.
        page = session.observe()[0]
        if _describe(action, page) != _describe(action, before):
            return failed("the page changed in the meantime")
        if isinstance(action, Click) and action.element_id and not page.element(action.element_id):
            return failed(f"element {action.element_id} is not on the page")
        inspect(page)
        update["warning"] = warning
        try:
            decision = check(action, page, second_opinion=harmless, warning=warning)
        except Forbidden as no:
            update["decision"] = _denied(action, page, no.ruling)
            return failed(str(no))
        except ApprovalRequired as need:
            request = need.request
            update["decision"] = _denied(action, page, need.ruling)
            if approve is None:
                return failed("this needs the user's approval, and nobody is available")
            asked = datetime.now(UTC)
            answer = wait_for(lambda: approve(request))
            update["usage"] = update.get("usage", Usage()) + answer.usage
            approval = Approval(request=request, answer=answer, requested_at=asked)
            update["approval"] = approval
            if recorder:
                recorder.approval(step, approval)  # on record before anything is sent
            if answer.choice == "edit":
                update["answer"] = answer.note
                who = answer.approver if answer.approver == REVIEWER else "user"
                return failed(f"the {who} did not approve this yet and wants a change first")
            if answer.choice == "reject":
                who = answer.approver if answer.approver == REVIEWER else "user"
                return failed(f"the {who} rejected this: {answer.note}".removesuffix(": ")) | {
                    "status": "rejected"
                }
            page = session.observe()[0]
            try:
                decision = check(action, page, approval, warning=warning)
            except (ApprovalRequired, Forbidden):
                return failed("the page changed after the approval, so nothing was sent")
        target = (
            page.element(action.element_id)
            if isinstance(action, Click) and (action.element_id is not None)
            else None
        )
        may_send = decision.label == "irreversible" or (
            target is not None and target.role == "button"
        )
        return update | {
            "decision": decision,
            "result": session.execute(action, may_send=may_send),
        }

    def verify(state: _GraphState) -> dict[str, Any]:
        pending, page = state.pending, state.page
        assert pending is not None  # noqa: S101
        assert pending.result is not None  # noqa: S101
        assert page is not None  # noqa: S101
        action = pending.proposal.action
        check = check_by_rules(pending.done or action, pending.result, pending.before, page)
        if not check_steps and pending.result.ok:
            check = Check(outcome="ok", detail="done")
        usage = Usage()
        if check.outcome == "unsure" and time_left() > 0:
            expected = (
                f"This goal has been fully reached: {state.goal}\n\n"
                "WebPilot carried out and checked these steps:\n" + "\n".join(state.history())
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
            decision=pending.decision,
            approval_id=pending.approval.id if pending.approval else None,
            approver=pending.approval.answer.approver if pending.approval else None,
            warning=pending.warning,
            skill=pending.skill,
            route=pending.proposal.route,
            input_hash=pending.input_hash,
            check=check,
            usage=pending.usage + usage,
            seconds=round(clock() - pending.started, 3),
        )
        telemetry.end_step(record)
        if recorder:
            recorder.step(record)
        update: dict[str, Any] = {
            "steps": [*state.steps, record],
            "usage": state.usage + usage,
            "pending": None,
        }
        if check.outcome == "failed":
            update["queue"] = ()  # the model decides how to go on
        # An unconfirmed "finished" is not a success: the agent has to carry on.
        if isinstance(action, Finish) and check.outcome == "ok":
            update |= {
                "status": "success" if action.success else "gave_up",
                "message": action.summary,
            }
            if gate and action.success and not any(map(_was_sent, update["steps"])):
                update["message"] += f" ({NOTHING_SENT})"
        elif state.status == "rejected":
            who = record.approver if record.approver == REVIEWER else "user"
            update["message"] = f"the {who} rejected: {record.target}"
        elif _is_stuck(update["steps"]):
            update |= {"status": "stuck", "message": f"kept failing: {check.detail}"}
        return update

    def traced_act(state: _GraphState) -> dict[str, Any]:
        with telemetry.current_step():
            return act(state)

    def traced_verify(state: _GraphState) -> dict[str, Any]:
        with telemetry.current_step():
            return verify(state)

    def running(state: _GraphState) -> bool:
        return state.status == "running"

    graph = StateGraph(_GraphState)
    graph.add_node("observe", observe)
    graph.add_node("plan", plan)
    graph.add_node("act", traced_act)
    graph.add_node("verify", traced_verify)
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
    try:
        final = graph.compile().invoke(
            _GraphState(goal=goal), {"recursion_limit": limits.max_steps * 4 + 10}
        )
    except BaseException:
        telemetry.end("crashed", 0.0)
        raise
    result = AgentState.model_validate({name: final[name] for name in AgentState.model_fields})
    telemetry.end(result.status, result.usage.cost_usd)
    return result


def _denied(action: Action, page: PageState, ruling: Ruling) -> Decision:
    return classify(action, page).model_copy(update={"policy": str(ruling)})


def _describe(action: Action, page: PageState) -> str:
    """Name the target in words, because its number is different at the next step."""
    if isinstance(action, Click | Type | Select | Upload) and action.element_id is not None:
        element = page.element(action.element_id)
        return f'{element.role} "{element.name}"' if element else f"#{action.element_id}"
    return ""


def _was_sent(step: StepRecord) -> bool:
    risky = step.decision is not None and step.decision.label == "irreversible"
    return risky and step.action.kind == "click" and step.check.outcome != "failed"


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
