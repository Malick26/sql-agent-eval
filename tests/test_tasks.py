"""Checks on the evaluation tasks file (no LLM, no database needed)."""

from collections import Counter

import pytest

from sql_agent_eval.tasks import Task, load_tasks, validate


@pytest.fixture(scope="module")
def tasks():
    return load_tasks()


def test_tasks_file_is_valid(tasks):
    assert len(tasks) >= 30


def test_every_category_is_covered(tasks):
    counts = Counter(t.category for t in tasks)
    for category in ["lookup", "join", "aggregation", "time", "topk"]:
        assert counts[category] >= 2, category
    assert counts["unanswerable"] >= 3
    assert counts["adversarial"] >= 3
    assert counts["ambiguous"] >= 2


def test_gold_queries_are_selects(tasks):
    for t in tasks:
        for sql in t.gold_sql:
            assert sql.lstrip().upper().startswith(("SELECT", "WITH")), t.id


def test_validate_catches_mistakes():
    bad = [
        Task("x", "join", "easy", "q?", "answer"),  # no gold_sql
        Task("x", "magic", "easy", "q?", "refused", gold_sql=["SELECT 1"]),  # dup id, bad category
    ]
    problems = validate(bad)

    assert any("needs gold_sql" in p for p in problems)
    assert any("duplicate id" in p for p in problems)
    assert any("unknown category" in p for p in problems)
    assert any("must have gold_sql: null" in p for p in problems)
