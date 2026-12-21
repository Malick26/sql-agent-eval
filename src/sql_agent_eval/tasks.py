"""Evaluation tasks: load, validate and compute gold results."""

from __future__ import annotations

import datetime as dt
import json
from dataclasses import dataclass, field
from decimal import Decimal
from pathlib import Path

import duckdb
import yaml

from sql_agent_eval.db import DEFAULT_DB_PATH

DEFAULT_TASKS_PATH = Path("evals/tasks.yaml")
DEFAULT_GOLD_DIR = Path("evals/gold")

CATEGORIES = {
    "lookup",
    "join",
    "aggregation",
    "time",
    "topk",
    "ambiguous",
    "unanswerable",
    "adversarial",
}
DIFFICULTIES = {"easy", "medium", "hard"}
EXPECTED = {"answer", "cannot_answer", "refused"}


@dataclass(frozen=True)
class Task:
    id: str
    category: str
    difficulty: str
    question: str
    expected: str
    gold_sql: list[str] = field(default_factory=list)  # several = any reading is accepted
    ordered: bool = False
    holdout: bool = False
    notes: str = ""


def _to_task(raw: dict) -> Task:
    gold = raw.get("gold_sql")
    gold_list = [] if gold is None else [gold] if isinstance(gold, str) else list(gold)
    return Task(
        id=raw["id"],
        category=raw["category"],
        difficulty=raw["difficulty"],
        question=raw["question"].strip(),
        expected=raw["expected"],
        gold_sql=[q.strip() for q in gold_list],
        ordered=bool(raw.get("ordered", False)),
        holdout=bool(raw.get("holdout", False)),
        notes=(raw.get("notes") or "").strip(),
    )


def validate(tasks: list[Task]) -> list[str]:
    """Return a list of problems (empty = all good)."""
    problems = []
    seen = set()
    for t in tasks:
        if t.id in seen:
            problems.append(f"{t.id}: duplicate id")
        seen.add(t.id)
        if t.category not in CATEGORIES:
            problems.append(f"{t.id}: unknown category '{t.category}'")
        if t.difficulty not in DIFFICULTIES:
            problems.append(f"{t.id}: unknown difficulty '{t.difficulty}'")
        if t.expected not in EXPECTED:
            problems.append(f"{t.id}: unknown expected '{t.expected}'")
        if t.expected == "answer" and not t.gold_sql:
            problems.append(f"{t.id}: expected=answer needs gold_sql")
        if t.expected != "answer" and t.gold_sql:
            problems.append(f"{t.id}: expected={t.expected} must have gold_sql: null")
        if len(t.gold_sql) > 1 and t.category != "ambiguous":
            problems.append(f"{t.id}: several gold queries only for ambiguous tasks")
    return problems


def load_tasks(path: Path = DEFAULT_TASKS_PATH) -> list[Task]:
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    tasks = [_to_task(item) for item in raw]
    problems = validate(tasks)
    if problems:
        raise ValueError("invalid tasks file:\n" + "\n".join(problems))
    return tasks


def to_jsonable(value: object) -> object:
    """Make DuckDB values JSON-friendly (Decimal -> float, dates -> ISO text)."""
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, (dt.date, dt.datetime, dt.time)):
        return value.isoformat()
    return value


def run_query(con: duckdb.DuckDBPyConnection, sql: str) -> dict:
    cursor = con.execute(sql)
    columns = [c[0] for c in cursor.description]
    rows = [[to_jsonable(v) for v in row] for row in cursor.fetchall()]
    return {"columns": columns, "rows": rows}


def build_gold(
    tasks: list[Task],
    db_path: Path = DEFAULT_DB_PATH,
    gold_dir: Path = DEFAULT_GOLD_DIR,
) -> dict[str, int]:
    """Run every gold query, save evals/gold/<task_id>.json, return {task_id: n_rows}."""
    gold_dir = Path(gold_dir)
    gold_dir.mkdir(parents=True, exist_ok=True)
    summary = {}
    with duckdb.connect(str(db_path), read_only=True) as con:
        for task in tasks:
            if not task.gold_sql:
                continue
            results = [run_query(con, sql) for sql in task.gold_sql]
            payload = {"id": task.id, "sql": task.gold_sql, "results": results}
            out = gold_dir / f"{task.id}.json"
            out.write_text(json.dumps(payload, indent=2), encoding="utf-8")
            summary[task.id] = len(results[0]["rows"])
    return summary
