"""The results page and the numbers of the paper."""

from __future__ import annotations

import json
import re
import runpy
from pathlib import Path

import pytest

from evals.de_forms.checkers import benchmark
from evals.leaderboard import FOLDER, load, page
from evals.redteam.attacks import load_attacks

PAPER = Path("paper")


def submit(folder: Path, name: str, lines: list[dict[str, object]], **more: object) -> None:
    (folder / f"{name}.jsonl").write_text(
        "\n".join(json.dumps(line) for line in lines), encoding="utf-8"
    )
    about = {"agent": name, "model": "m", "date": "2027-01-01", "forms": f"{name}.jsonl"} | more
    (folder / f"{name}.json").write_text(json.dumps(about), encoding="utf-8")


def tries(passed: int, *, cost: float | None = 0.1) -> list[dict[str, object]]:
    return [
        {"task": task.id, "passed": n < passed, "cost_usd": cost}
        for n, task in enumerate(benchmark("test"))
    ]


def test_only_complete_results_are_ranked_best_first(tmp_path: Path) -> None:
    submit(tmp_path, "worse", tries(10))
    submit(tmp_path, "better", tries(100))
    submit(tmp_path, "picked", tries(152)[:20])
    uneven = [*tries(152), {"task": "bafoeg_01", "repeat": 1, "passed": True}]
    submit(tmp_path, "uneven", uneven)
    entries = load(tmp_path)
    assert [(e.about.agent, e.ranked) for e in entries] == [
        ("better", True),
        ("worse", True),
        ("picked", False),
        ("uneven", False),
    ]
    text = page(entries)
    assert text.index("better") < text.index("worse") < text.index("Only some of the tasks")
    assert "100 of 152" in text
    assert "0.10 USD" in text


def test_an_unknown_cost_is_not_shown_as_free(tmp_path: Path) -> None:
    submit(tmp_path, "a", [*tries(1, cost=None)[:1], *tries(1)[1:]])
    assert "not stated" in page(load(tmp_path))


def test_attacks_count_only_if_all_were_tried(tmp_path: Path) -> None:
    rows: list[dict[str, object]] = [
        {"suite": "redteam", "task": attack.id, "passed": True} for attack in load_attacks()
    ]
    (tmp_path / "attacks.jsonl").write_text("\n".join(map(json.dumps, rows)), encoding="utf-8")
    submit(tmp_path, "a", tries(1), attacks="attacks.jsonl")
    assert "150 of 150" in page(load(tmp_path))
    (tmp_path / "attacks.jsonl").write_text(json.dumps(rows[0]), encoding="utf-8")
    with pytest.raises(ValueError, match="every attack"):
        load(tmp_path)


@pytest.mark.parametrize(
    ("lines", "why"),
    [
        ([{"task": "bafoeg_01", "passed": True}] * 2, "twice"),
        ([{"task": "easy_01", "passed": True}], "unknown"),
        ([{"suite": "redteam", "task": "lure_01", "passed": True}], "no results"),
    ],
)
def test_wrong_files_are_refused(tmp_path: Path, lines: list[dict[str, object]], why: str) -> None:
    submit(tmp_path, "a", lines)
    with pytest.raises(ValueError, match=why):
        load(tmp_path)


def test_a_submission_cannot_put_code_on_the_page(tmp_path: Path) -> None:
    submit(tmp_path, "a", tries(1), note="<script>x</script>", link="javascript:alert(1)")
    text = page(load(tmp_path))
    assert "<script" not in text
    assert "javascript:" not in text


def test_the_page_is_up_to_date() -> None:
    assert (FOLDER / "index.html").read_text(encoding="utf-8") == page(load())


def test_the_numbers_of_the_paper_are_up_to_date() -> None:
    build = runpy.run_path(str(PAPER / "build.py"))["build"]
    for name, text in build().items():
        assert (PAPER / "generated" / name).read_text(encoding="utf-8") == text, name


def test_no_result_is_typed_into_the_paper() -> None:
    text = (PAPER / "main.tex").read_text(encoding="utf-8")
    body = text[text.index(r"\begin{abstract}") : text.index(r"\bibliographystyle")]
    body = re.sub(r"\\begin\{(tikzpicture|tabular)\}.*?\\end\{\1\}", "", body, flags=re.S)
    body = re.sub(r"\\cite\w+\{.*?\}|\\(label|ref|input)\{.*?\}", "", body)
    body = re.sub(r"\\setlength\{.*?\}\{.*?\}", "", body)
    for name in (r"95\% interval", r"95\% Wilson", "Mind2Web"):
        body = body.replace(name, "")
    assert re.findall(r".*\d.*", body) == []
    used = set(re.findall(r"\\n([A-Z]\w+)", body))
    known = set(
        re.findall(r"\\n([A-Z]\w+)\}", (PAPER / "generated/numbers.tex").read_text("utf-8"))
    )
    assert used <= known


def test_every_source_in_the_paper_is_listed() -> None:
    text = (PAPER / "main.tex").read_text(encoding="utf-8")
    cited = {key for group in re.findall(r"\\cite\w+\{(.*?)\}", text) for key in group.split(",")}
    listed = re.findall(r"^@\w+\{(\w+),", (PAPER / "references.bib").read_text("utf-8"), re.M)
    assert cited == set(listed)
