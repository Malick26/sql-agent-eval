"""Error taxonomy checks (no LLM)."""

import pytest

from sql_agent_eval.errors import (
    TAXONOMY,
    check_labels,
    count_labels,
    load_labels,
    render_markdown,
)


def rec(task_id, run, passed):
    return {"task_id": task_id, "run": run, "passed": passed}


def lab(task_id, run, label="wrong_sql_other"):
    return {"run_id": "r", "task_id": task_id, "run": run, "label": label, "note": "n"}


def test_every_failed_run_needs_one_label():
    records = [rec("a", 1, False), rec("b", 1, False), rec("c", 1, True)]

    problems = check_labels(records, [lab("a", 1), lab("a", 1), lab("c", 1), lab("x", 1, "oops")])

    assert any("('b', 1): failed run has no label" in p for p in problems)
    assert any("labelled 2 times" in p for p in problems)
    assert any("labelled but the run passed" in p for p in problems)
    assert any("unknown label" in p for p in problems)


def test_clean_labels_have_no_problems():
    assert check_labels([rec("a", 1, False), rec("b", 1, True)], [lab("a", 1)]) == []


def test_counts_biggest_first_and_markdown():
    labels = [
        lab("a", 1, "llm_timeout"),
        lab("b", 1, "misread_value"),
        lab("b", 2, "misread_value"),
    ]

    assert count_labels(labels) == [("misread_value", 2), ("llm_timeout", 1)]
    md = render_markdown("r", [rec("a", 1, False)], labels)
    assert "| `misread_value` | reasoning | 2 |" in md


@pytest.fixture(scope="module")
def committed_labels():
    return load_labels()


def test_committed_labels_use_known_labels(committed_labels):
    assert committed_labels
    assert {row["label"] for row in committed_labels} <= set(TAXONOMY)
