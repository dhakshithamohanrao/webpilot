"""The `webpilot` command."""

from __future__ import annotations

import argparse
import os
import sys
import tempfile
from importlib.metadata import version
from pathlib import Path

import anthropic
from dotenv import load_dotenv
from playwright.sync_api import Error as BrowserError

from webpilot import demo
from webpilot.actions.executor import BrowserSession
from webpilot.agent.graph import run_agent
from webpilot.agent.prompts import prompt_hash
from webpilot.agent.state import AgentState, Caps, StepRecord
from webpilot.models.base import VisionLLM
from webpilot.models.frontier import FrontierModel
from webpilot.policy.allowlist import Allowlist, NotAllowedError
from webpilot.runs import RunFolder


class _PrintingFolder(RunFolder):
    def step(self, record: StepRecord) -> None:
        super().step(record)
        mark = "ok  " if record.check.outcome == "ok" else "FAIL"
        what = f"{record.action.kind} {record.target}".strip()
        print(f"{record.number:>3} {mark} {what}  ({record.check.detail})", flush=True)


def _ask(question: str) -> str:
    print(f"\nWebPilot asks: {question}")
    return input("Your answer: ").strip()


def _as_url(text: str) -> str:
    return Path(text).resolve().as_uri() if "://" not in text and Path(text).is_file() else text


def _run(
    url: str, goal: str, model: VisionLLM, caps: Caps, *, headed: bool, slow: bool, runs: Path
) -> AgentState:
    folder = _PrintingFolder(runs)
    session = BrowserSession(
        Allowlist.for_start_url(url), headless=not headed, key_delay_ms=60 if slow else 15
    )
    with session:
        session.start_trace()
        try:
            session.goto(url)
            state = run_agent(goal, session, model, caps=caps, ask=_ask, recorder=folder)
        finally:
            session.stop_trace(folder.trace_path)
        folder.finish(
            state,
            url=url,
            model=model.name,
            prompt=prompt_hash(),
            caps=caps.model_dump(),
            blocked=session.blocked,
        )
    print(f"\n{state.status}: {state.message}")
    print(f"{len(state.steps)} steps, {state.usage.cost_usd:.4f} USD, saved in {folder.path}")
    return state


def _doctor() -> int:
    """Check that the browser starts and that a page can be read."""
    with (
        tempfile.TemporaryDirectory() as folder,
        BrowserSession(Allowlist(folder=Path(folder))) as session,
    ):
        session.page.set_content("<button>Weiter</button>")
        state, _ = session.observe()
    ok = [element.name for element in state.elements] == ["Weiter"]
    print(f"browser: {'ok' if ok else 'started, but the page could not be read'}")
    key = bool(os.environ.get("ANTHROPIC_API_KEY"))
    print(f"API key: {'set' if key else 'not set (only `webpilot demo` works without one)'}")
    return 0 if ok else 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="webpilot", description=__doc__)
    parser.add_argument("--version", action="version", version=version("webpilot"))
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="let the agent work on a goal (needs an API key)")
    run.add_argument("--url", required=True, help="local address or path of an HTML file")
    run.add_argument("--goal", required=True, help="what you want done, in English or German")
    run.add_argument("--max-steps", type=int, default=Caps().max_steps)
    run.add_argument("--max-seconds", type=float, default=Caps().max_seconds)
    run.add_argument("--max-cost", type=float, default=Caps().max_cost_usd, help="in USD")

    play = commands.add_parser("demo", help="replay a fixed script on a practice form, no key")
    for command in (run, play):
        command.add_argument("--headed", action="store_true", help="show the browser window")
        command.add_argument("--runs", type=Path, default=Path("runs"), help="output folder")
    commands.add_parser("doctor", help="check that everything needed is installed")
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")  # umlauts in Windows terminals
    load_dotenv(Path(".env"))
    args = _parser().parse_args(argv)
    try:
        if args.command == "doctor":
            return _doctor()
        if args.command == "demo":
            print("Scripted demo: the steps are fixed, no AI model is involved.\n")
            state = _run(
                demo.FORM.as_uri(),
                demo.GOAL,
                demo.scripted_model(),
                Caps(),
                headed=args.headed,
                slow=args.headed,
                runs=args.runs,
            )
        else:
            caps = Caps(
                max_steps=args.max_steps, max_seconds=args.max_seconds, max_cost_usd=args.max_cost
            )
            url = _as_url(args.url)
            Allowlist.for_start_url(url)  # refuse before anything starts
            state = _run(
                url,
                args.goal,
                FrontierModel(),
                caps,
                headed=args.headed,
                slow=False,
                runs=args.runs,
            )
    except (NotAllowedError, ValueError, BrowserError, anthropic.AnthropicError) as error:
        print(f"webpilot: {error}", file=sys.stderr)
        return 2
    return 0 if state.status == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
