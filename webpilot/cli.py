"""The `webpilot` command."""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
from collections.abc import Sequence
from importlib.metadata import version
from pathlib import Path

import anthropic
from cryptography.fernet import Fernet
from dotenv import load_dotenv
from playwright.sync_api import Error as BrowserError

from webpilot import demo
from webpilot.actions.executor import BrowserSession
from webpilot.agent.graph import run_agent
from webpilot.agent.prompts import prompt_hash
from webpilot.agent.reflection import by_rules
from webpilot.agent.state import AgentState, Caps, StepRecord
from webpilot.memory.experience import Memory
from webpilot.memory.profile import KEY_VARIABLE, Profile
from webpilot.models.base import ModelError, VisionLLM
from webpilot.models.choose import KEYS, choose_model, provider
from webpilot.policy.allowlist import Allowlist, NotAllowedError
from webpilot.policy.gate import Answer, ApprovalRequest, Approver, Gate
from webpilot.runs import RunFolder, purge
from webpilot.security.pii import Redactor, german_name_finder
from webpilot.storage.audit import AuditLog, database_url
from webpilot.team.agents import Team
from webpilot.team.messages import Letterbox
from webpilot.team.setup import Crew, crew_of, read_all, values_of, warning_of
from webpilot.voice import confirm
from webpilot.voice.asr import Listener, VoiceError
from webpilot.voice.spoken import is_yes


class _PrintingFolder(RunFolder):
    def step(self, record: StepRecord) -> None:
        super().step(record)
        mark = "ok  " if record.check.outcome == "ok" else "FAIL"
        what = f"{record.action.kind} {record.target}".strip()
        print(f"{record.number:>3} {mark} {what}  ({record.check.detail})", flush=True)


def _ask(question: str) -> str:
    print(f"\nWebPilot asks: {question}")
    return input("Your answer: ").strip()


def approve_in_terminal(request: ApprovalRequest) -> Answer:
    """Show what would be sent and wait for y, n or edit. Anything unclear is not a yes."""
    print(f"\n--- Approval needed: {request.target} ({request.rule})")
    if request.warning:
        print("!!! This page seems to give orders to AI agents, so every step needs your OK.")
        print(f"!!! It {request.warning}")
    if request.review:
        print(request.review)
    print(f"Page: {request.url}")
    for name, value in request.fields.items():
        print(f"  {name}: {value or '(empty)'}")
    print("The page shows:")
    print("\n".join(f"  {line}" for line in request.page_text.splitlines()))
    while True:
        reply = input("Send this? [y = yes, n = no and stop, edit = change something] ")
        match reply.strip().lower():
            case "y" | "yes" | "ja":
                return Answer(choice="approve")
            case "n" | "no" | "nein":
                return Answer(choice="reject")
            case "e" | "edit":
                return Answer(choice="edit", note=input("What should be changed? ").strip())
            case _:
                print("Please type y, n or edit.")


def _load_profile(path: Path) -> Profile:
    if not path.is_file():
        return Profile()
    return Profile.load(path, _profile_key())


def _profile_key() -> str:
    if key := os.environ.get(KEY_VARIABLE):
        return key
    raise ValueError(f"set {KEY_VARIABLE} in .env first (`webpilot profile new-key` makes one)")


def _profile(args: argparse.Namespace) -> int:
    if args.action == "new-key":
        key = Fernet.generate_key().decode()
        print(f"Add this line to .env and keep it secret:\n{KEY_VARIABLE}={key}")
    elif args.action == "import":
        values = json.loads(args.source.read_text(encoding="utf-8"))
        Profile(values).save(args.profile, _profile_key())
        print(
            f"Saved {len(values)} fields, encrypted, in {args.profile}. "
            f"You can delete {args.source} now."
        )
    else:
        print(_load_profile(args.profile))
    return 0


def _as_url(text: str) -> str:
    return Path(text).resolve().as_uri() if "://" not in text and Path(text).is_file() else text


def _run(
    url: str,
    goal: str,
    model: VisionLLM,
    caps: Caps,
    *,
    headed: bool,
    slow: bool,
    runs: Path,
    trace: bool = False,
    profile: Profile | None = None,
    memory_file: Path | None = None,
    documents: Sequence[Path] = (),
    team: bool = False,
) -> AgentState:
    profile = profile or Profile()
    memory = Memory.load(memory_file) if memory_file else None
    names = german_name_finder()
    crew = crew_of(model, team=team) if team or documents else Crew()
    letters, reading = read_all(documents, crew.reader)
    if warning := warning_of(letters):
        print(f"!!! A document seems to give orders to AI agents. {warning}")
        print("!!! Every step needs your OK.")
    runs.mkdir(parents=True, exist_ok=True)
    log = AuditLog(database_url(runs))
    folder = _PrintingFolder(
        runs, Redactor([*profile.private_values, *values_of(letters)], names), log
    )
    folder.start(url=url, goal=goal, model=model.name, prompt=prompt_hash())
    crowd = Team(
        model,
        goal,
        profile,
        letters,
        planner=crew.planner,
        reviewer=crew.reviewer,
        letters=Letterbox(folder.message),
    )
    session = BrowserSession(
        Allowlist.for_start_url(url), headless=not headed, key_delay_ms=60 if slow else 15
    )
    with session:
        if trace:
            session.start_trace()
        try:
            session.goto(url)
            state = run_agent(
                goal,
                session,
                crowd if team or letters else model,
                gate=Gate(),
                approve=crowd.reviewed(approve_in_terminal),
                profile=profile if profile.private_values else None,
                caps=caps,
                ask=crowd.listening(_ask),
                recorder=folder,
                memory=memory,
                warning=warning,
            )
            state = state.model_copy(update={"usage": state.usage + reading})
        finally:
            if trace:
                session.stop_trace(folder.trace_path)
        folder.finish(
            state,
            caps=caps.model_dump(),
            blocked=session.blocked,
            released=profile.released,
        )
    log.close()
    if memory is not None and memory_file:
        memory.learn(
            folder.id,
            folder.id,
            state,
            passed=state.status == "success",
            drafts=by_rules(state),
            private=profile.private_values,
        )
        memory.save(memory_file)
    print(f"\n{state.status}: {state.message}")
    print(f"{len(state.steps)} steps, {state.usage.cost_usd:.4f} USD, saved in {folder.path}")
    return state


def _spoken_goal(recording: Path) -> str:
    text = Listener().hear(recording.read_bytes()).text
    print(f"Ich habe verstanden: {text}")
    if not text or not is_yes(input("Soll ich das machen? Ja / Nein: ")):
        raise VoiceError("nothing was started")
    return text


def _tools(args: argparse.Namespace) -> None:
    """Nothing may be printed here: the other program reads what this one writes."""
    from webpilot import mcp_server  # only needed here, and in a dependency group of its own

    url = _as_url(args.url)
    allowed = Allowlist.for_start_url(url)
    profile = _load_profile(args.profile)
    args.runs.mkdir(parents=True, exist_ok=True)

    def work(remote: mcp_server.Remote, approve: Approver) -> str:
        log = AuditLog(database_url(args.runs))
        folder = RunFolder(args.runs, Redactor(profile.private_values, german_name_finder()), log)
        goal = args.goal or "Do what the other program asks for."
        folder.start(url=url, goal=goal, model=remote.name, prompt="")
        with BrowserSession(allowed, headless=not args.headed) as session:
            session.goto(url)
            state = run_agent(
                goal,
                session,
                remote,
                gate=Gate(),
                approve=approve,
                profile=profile,
                caps=Caps(max_steps=100, max_seconds=3600),
                recorder=folder,
            )
        folder.finish(state, blocked=session.blocked, released=profile.released)
        log.close()
        return f"{state.status}: {state.message}"

    remote = mcp_server.Remote()
    server = mcp_server.make_server(remote, profile.describe, tuple(args.document))
    mcp_server.serve_with(remote, server, work)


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
    chosen = provider()
    names = german_name_finder()
    print(f"name masking: {'ok' if names else 'off (run `uv sync --group ner`)'}")
    print(f"API key: {KEYS[chosen] if chosen else 'none (only `webpilot demo` works without one)'}")
    return 0 if ok else 1


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="webpilot", description=__doc__)
    parser.add_argument("--version", action="version", version=version("webpilot"))
    commands = parser.add_subparsers(dest="command", required=True)

    run = commands.add_parser("run", help="let the agent work on a goal (needs an API key)")
    run.add_argument("--url", required=True, help="local address or path of an HTML file")
    goal = run.add_mutually_exclusive_group(required=True)
    goal.add_argument("--goal", help="what you want done, in English or German")
    goal.add_argument("--goal-audio", type=Path, metavar="FILE", help="a German recording of it")
    run.add_argument("--max-steps", type=int, default=Caps().max_steps)
    run.add_argument("--max-seconds", type=float, default=Caps().max_seconds)
    run.add_argument("--max-cost", type=float, default=Caps().max_cost_usd, help="in USD")

    run.add_argument(
        "--memory", type=Path, metavar="FILE", help="learn from this run and use earlier ones"
    )
    run.add_argument(
        "--document", type=Path, action="append", default=[], metavar="FILE",
        help="a letter or certificate with the values, as PDF or picture; can be repeated",
    )  # fmt: skip
    run.add_argument(
        "--team", action="store_true", help="add a planner and a safety reviewer (costs more)"
    )
    voice = commands.add_parser("voice", help="understand German speech on this computer")
    voice.add_argument("what", choices=["setup"], help="download the speech models (530 MB)")
    tools = commands.add_parser("mcp", help="offer the browser to another AI program, over MCP")
    tools.add_argument("--url", required=True, help="local address or path of an HTML file")
    tools.add_argument("--goal", default="", help="what you want done, for the record")
    tools.add_argument("--document", type=Path, action="append", default=[], metavar="FILE")
    tools.add_argument("--profile", type=Path, default=Path("profile.enc"))
    tools.add_argument("--headed", action="store_true", help="show the browser window")
    tools.add_argument("--runs", type=Path, default=Path("runs"), help="output folder")
    run.add_argument("--profile", type=Path, default=Path("profile.enc"), help="encrypted profile")

    profile = commands.add_parser("profile", help="your personal data, stored encrypted")
    profile.add_argument("action", choices=["new-key", "import", "show"])
    profile.add_argument("source", type=Path, nargs="?", help="JSON file, for `import`")
    profile.add_argument("--profile", type=Path, default=Path("profile.enc"))

    clean = commands.add_parser("purge", help="delete old runs and their audit records")
    clean.add_argument("--days", type=int, default=7)
    clean.add_argument("--runs", type=Path, default=Path("runs"))

    play = commands.add_parser("demo", help="replay a fixed script on a practice form, no key")
    for command in (run, play):
        command.add_argument("--headed", action="store_true", help="show the browser window")
        command.add_argument(
            "--trace", action="store_true", help="save a Playwright trace (NOT masked)"
        )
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
        if args.command == "profile":
            if args.action == "import" and not args.source:
                raise ValueError("name the JSON file to import")
            return _profile(args)
        if args.command == "purge":
            log = AuditLog(database_url(args.runs))
            count = purge(args.runs, log, args.days)
            log.close()
            print(f"Deleted {count} runs older than {args.days} days.")
            return 0
        if args.command == "voice":
            confirm.setup()
            print("Voice input is ready.")
            return 0
        if args.command == "mcp":
            _tools(args)
            return 0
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
                trace=args.trace,
            )
        else:
            caps = Caps(
                max_steps=args.max_steps, max_seconds=args.max_seconds, max_cost_usd=args.max_cost
            )
            url = _as_url(args.url)
            Allowlist.for_start_url(url)  # refuse before anything starts
            state = _run(
                url,
                args.goal or _spoken_goal(args.goal_audio),
                choose_model(),
                caps,
                headed=args.headed,
                slow=False,
                runs=args.runs,
                trace=args.trace,
                profile=_load_profile(args.profile),
                memory_file=args.memory,
                documents=args.document,
                team=args.team,
            )
    except (
        NotAllowedError,
        ValueError,
        ModelError,
        VoiceError,
        BrowserError,
        OSError,
        anthropic.AnthropicError,
    ) as error:
        print(f"webpilot: {error}", file=sys.stderr)
        return 2
    return 0 if state.status == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
