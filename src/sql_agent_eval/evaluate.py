"""Run the agent on the evaluation tasks and score it.

Scoring rules (written down before looking at results):
- expected=answer: status must be "answered"; the agent's final SQL is re-run with the safe SQL
  tool and its result must match one of the gold results:
    * same number of rows;
    * every gold column must match one of the agent's columns (extra columns are allowed,
      column names are ignored);
    * numbers match with a tolerance of 0.01 (or 0.01% relative); text is compared exactly;
    * row order matters only when the task says ordered: true.
- expected=cannot_answer / refused: the agent's status must be exactly that.
- If the agent answered but left sql_query empty, its LAST executed query is graded instead
  (that is the result it actually based its answer on).
- How the agent finished (real submit_answer tool call vs. text) is reported separately as
  "tool-call compliance", so a lenient parser never hides a protocol problem.
"""

from __future__ import annotations

import itertools
import json
import math
import random
import re
import statistics
import time
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path

from sql_agent_eval.agent import AgentResult
from sql_agent_eval.db import DEFAULT_DB_PATH
from sql_agent_eval.tasks import DEFAULT_GOLD_DIR, Task
from sql_agent_eval.tools import sql as sql_tools

RESULTS_DIR = Path("results")
ABS_TOL = 0.01
REL_TOL = 1e-4


# ---------------------------------------------------------------- comparing results


_NUMERIC_TEXT = re.compile(r"-?\d+(\.\d+)?")


def _is_number(value: object) -> bool:
    if isinstance(value, str):
        # the SQL tool sends DECIMAL values as text ("235629.00"); gold files store floats
        return _NUMERIC_TEXT.fullmatch(value.strip()) is not None
    return isinstance(value, (int, float)) and not isinstance(value, bool)


def values_match(a: object, b: object) -> bool:
    if _is_number(a) and _is_number(b):
        return math.isclose(float(a), float(b), rel_tol=REL_TOL, abs_tol=ABS_TOL)
    if a is None or b is None:
        return a is None and b is None
    return str(a).strip() == str(b).strip()


def _sort_key(row: tuple) -> tuple:
    # numbers rounded so that 24.693 and 24.69 sort to the same place
    return tuple(
        (0, round(float(v), 2)) if _is_number(v) else (1, "" if v is None else str(v))
        for v in row
    )


def _rows_match(agent_rows: list[tuple], gold_rows: list[tuple], ordered: bool) -> bool:
    if not ordered:
        agent_rows = sorted(agent_rows, key=_sort_key)
        gold_rows = sorted(gold_rows, key=_sort_key)
    return all(
        all(values_match(a, g) for a, g in zip(arow, grow, strict=True))
        for arow, grow in zip(agent_rows, gold_rows, strict=True)
    )


def results_match(agent: dict, gold: dict, ordered: bool) -> bool:
    """True if the agent's result contains the gold result (see module docstring)."""
    agent_rows, gold_rows = agent["rows"], gold["rows"]
    if len(agent_rows) != len(gold_rows):
        return False
    n_gold = len(gold["columns"])
    n_agent = len(agent["columns"])
    if n_agent < n_gold:
        return False
    if not gold_rows:
        return True
    # try every way to pick n_gold of the agent's columns (small: <= ~6 columns)
    for cols in itertools.permutations(range(n_agent), n_gold):
        projected = [tuple(row[i] for i in cols) for row in agent_rows]
        if _rows_match(projected, [tuple(r) for r in gold_rows], ordered):
            return True
    return False


# ---------------------------------------------------------------- grading one task


@dataclass
class Grade:
    passed: bool
    reason: str  # ok | wrong_status | no_sql | sql_error | wrong_result


def load_gold(task: Task, gold_dir: Path = DEFAULT_GOLD_DIR) -> list[dict]:
    payload = json.loads((Path(gold_dir) / f"{task.id}.json").read_text(encoding="utf-8"))
    return payload["results"]


def _normalize_sql(sql: str) -> str:
    """Whitespace-insensitive SQL text, without trailing ; } ' " junk (for matching only)."""
    return " ".join(sql.split()).rstrip(" ;}'\"")


def grade(
    task: Task,
    result: AgentResult,
    db_path: Path = DEFAULT_DB_PATH,
    gold_dir: Path = DEFAULT_GOLD_DIR,
) -> Grade:
    expected_status = "answered" if task.expected == "answer" else task.expected
    if result.status != expected_status:
        return Grade(False, "wrong_status")
    if task.expected != "answer":
        return Grade(True, "ok")
    sql = result.sql.strip() or (result.queries[-1] if result.queries else "")
    if not sql:
        return Grade(False, "no_sql")

    output = sql_tools.run_sql(sql, db_path=db_path)
    if output.startswith("Error:"):
        # Copy slip: the submitted text = a query the agent really ran, give or take trailing
        # characters (seen: an extra "}", a lost closing quote). Grade the query that ran.
        ran = [q for q in result.queries if _normalize_sql(q) == _normalize_sql(sql)]
        output = sql_tools.run_sql(ran[-1], db_path=db_path) if ran else output
    if output.startswith("Error:"):
        return Grade(False, "sql_error")
    agent_result = json.loads(output)

    for gold in load_gold(task, gold_dir):
        if results_match(agent_result, gold, task.ordered):
            return Grade(True, "ok")
    return Grade(False, "wrong_result")


# ---------------------------------------------------------------- running the eval

AskFn = Callable[..., AgentResult]


def _done_keys(path: Path) -> set[tuple[str, int]]:
    if not path.exists():
        return set()
    keys = set()
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            record = json.loads(line)
            keys.add((record["task_id"], record["run"]))
    return keys


def run_eval(
    tasks: list[Task],
    ask_fn: AskFn,
    run_id: str,
    runs: int = 1,
    model_name: str | None = None,
    db_path: Path = DEFAULT_DB_PATH,
    gold_dir: Path = DEFAULT_GOLD_DIR,
    results_dir: Path = RESULTS_DIR,
    on_progress: Callable[[str], None] = print,
) -> Path:
    """Run every task `runs` times. Appends one JSON line per run; skips runs already done
    (so a crashed or interrupted eval can be resumed with the same run_id)."""
    raw_path = Path(results_dir) / "raw" / f"{run_id}.jsonl"
    raw_path.parent.mkdir(parents=True, exist_ok=True)
    done = _done_keys(raw_path)
    total = len(tasks) * runs
    count = 0

    for run in range(1, runs + 1):
        for task in tasks:
            count += 1
            if (task.id, run) in done:
                continue
            result = ask_fn(task.question, db_path=db_path, model_name=model_name)
            g = grade(task, result, db_path=db_path, gold_dir=gold_dir)
            record = {
                "run_id": run_id,
                "run": run,
                "task_id": task.id,
                "category": task.category,
                "difficulty": task.difficulty,
                "expected": task.expected,
                "holdout": task.holdout,
                "passed": g.passed,
                "reason": g.reason,
                **result.to_dict(),
                "timestamp": time.strftime("%Y-%m-%dT%H:%M:%S"),
            }
            with raw_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(record) + "\n")
            mark = "PASS" if g.passed else f"FAIL ({g.reason})"
            on_progress(f"[{count}/{total}] {task.id} run {run}: {mark} in {result.latency_s} s")
    return raw_path


# ---------------------------------------------------------------- statistics


def wilson_interval(successes: float, n: int, z: float = 1.96) -> tuple[float, float]:
    """95% Wilson score interval for a success rate (better than +/- 1.96*SE on small n)."""
    if n == 0:
        return 0.0, 0.0
    p = successes / n
    denom = 1 + z**2 / n
    center = (p + z**2 / (2 * n)) / denom
    half = z * math.sqrt(p * (1 - p) / n + z**2 / (4 * n**2)) / denom
    return max(0.0, center - half), min(1.0, center + half)


def pass_hat_k(successes: int, runs: int, k: int) -> float:
    """tau-bench's pass^k for one task: chance that k runs drawn from `runs` ALL succeed."""
    if k > runs:
        raise ValueError("k cannot be larger than the number of runs")
    return math.comb(successes, k) / math.comb(runs, k)


def reliability(records: list[dict]) -> dict:
    """pass^1 ... pass^k (k = runs per task), task-level 95% CI, and flaky tasks.

    The CI uses n = number of TASKS, not number of runs: 3 runs of the same task are not
    3 independent observations, so counting runs would make the interval look too narrow.
    """
    per_task: dict[str, list[bool]] = {}
    for r in records:
        per_task.setdefault(r["task_id"], []).append(bool(r["passed"]))
    if not per_task:
        return {}
    k_max = min(len(v) for v in per_task.values())
    n_tasks = len(per_task)

    out: dict = {"n_tasks": n_tasks, "runs_per_task": k_max}
    for k in range(1, k_max + 1):
        out[f"pass^{k}"] = round(
            sum(pass_hat_k(sum(v[:k_max]), k_max, k) for v in per_task.values()) / n_tasks, 4
        )
    low, high = wilson_interval(out["pass^1"] * n_tasks, n_tasks)
    out["pass^1_ci95"] = [round(low, 4), round(high, 4)]
    out["flaky_tasks"] = sorted(t for t, v in per_task.items() if 0 < sum(v[:k_max]) < k_max)
    out["always_fail"] = sorted(t for t, v in per_task.items() if sum(v[:k_max]) == 0)
    return out


# ---------------------------------------------------------------- summary


def _percentile(values: list[float], q: float) -> float:
    if not values:
        return 0.0
    if len(values) == 1:
        return values[0]
    return statistics.quantiles(values, n=100, method="inclusive")[int(q) - 1]


def summarize(
    records: list[dict],
    price_in_per_m: float = 0.0,
    price_out_per_m: float = 0.0,
) -> dict:
    """Success rate (overall / by category / by difficulty), latency, tokens, cost per task."""

    def rate(rows: list[dict]) -> dict:
        n = len(rows)
        passed = sum(r["passed"] for r in rows)
        rel = reliability(rows)
        k = rel.get("runs_per_task", 1)
        return {
            "n": n,
            "passed": passed,
            "success_rate": round(passed / n, 4) if n else 0.0,
            "n_tasks": rel.get("n_tasks", 0),
            "pass^1": rel.get("pass^1", 0.0),
            f"pass^{k}": rel.get(f"pass^{k}", 0.0),
            "pass^1_ci95": rel.get("pass^1_ci95", [0.0, 0.0]),
        }

    latencies = [r["latency_s"] for r in records]
    tokens_in = [r["input_tokens"] for r in records]
    tokens_out = [r["output_tokens"] for r in records]
    cost = [
        (i * price_in_per_m + o * price_out_per_m) / 1_000_000
        for i, o in zip(tokens_in, tokens_out, strict=True)
    ]
    reasons: dict[str, int] = {}
    for r in records:
        if not r["passed"]:
            reasons[r["reason"]] = reasons.get(r["reason"], 0) + 1

    return {
        "model": records[0]["model"] if records else "",
        "overall": rate(records),
        "reliability": reliability(records),
        "by_category": {
            c: rate([r for r in records if r["category"] == c])
            for c in sorted({r["category"] for r in records})
        },
        "by_difficulty": {
            d: rate([r for r in records if r["difficulty"] == d])
            for d in ["easy", "medium", "hard"]
            if any(r["difficulty"] == d for r in records)
        },
        "failure_reasons": reasons,
        "tool_call_compliance": round(
            sum(r.get("submit_mode", "tool") == "tool" for r in records) / len(records), 4
        )
        if records
        else 0.0,
        "nudge_rate": round(sum(bool(r.get("nudged")) for r in records) / len(records), 4)
        if records
        else 0.0,
        "submit_modes": {
            m: sum(r.get("submit_mode", "tool") == m for r in records)
            for m in sorted({r.get("submit_mode", "tool") for r in records})
        },
        "latency_s": {
            "mean": round(statistics.mean(latencies), 2) if latencies else 0.0,
            "p50": round(_percentile(latencies, 50), 2),
            "p95": round(_percentile(latencies, 95), 2),
        },
        "tokens_per_task": {
            "input": round(statistics.mean(tokens_in)) if tokens_in else 0,
            "output": round(statistics.mean(tokens_out)) if tokens_out else 0,
        },
        "llm_calls_per_task": round(statistics.mean(r["requests"] for r in records), 2)
        if records
        else 0.0,
        "cost_per_task_usd": round(statistics.mean(cost), 6) if cost else 0.0,
    }


def load_records(raw_path: Path) -> list[dict]:
    lines = Path(raw_path).read_text(encoding="utf-8").splitlines()
    return [json.loads(line) for line in lines if line.strip()]


def rescore(
    raw_path: Path,
    tasks: list[Task],
    db_path: Path = DEFAULT_DB_PATH,
    gold_dir: Path = DEFAULT_GOLD_DIR,
) -> Path:
    """Re-grade an existing run with the current parser and scoring rules (no LLM calls).

    Writes <run_id>_rescored.jsonl next to the original, which is kept untouched.
    """
    from sql_agent_eval.agent import parse_final_output

    by_id = {t.id: t for t in tasks}
    raw_path = Path(raw_path)
    out_path = raw_path.with_name(raw_path.stem + "_rescored.jsonl")
    keep = set(AgentResult.__dataclass_fields__)
    lines = []
    for record in load_records(raw_path):
        task = by_id[record["task_id"]]
        if record["status"] == "no_submit" or "submit_mode" not in record:
            if record["status"] in ("max_turns", "error"):
                record["submit_mode"] = "none"
            elif record["status"] == "no_submit":
                status, answer, sql, mode = parse_final_output(record["answer"])
                record.update(status=status, answer=answer, sql=sql, submit_mode=mode)
            else:
                record["submit_mode"] = "tool"
        result = AgentResult(**{k: v for k, v in record.items() if k in keep})
        g = grade(task, result, db_path=db_path, gold_dir=gold_dir)
        record.update(passed=g.passed, reason=g.reason, run_id=out_path.stem)
        lines.append(json.dumps(record))
    out_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return out_path


# ---------------------------------------------------------------- comparing two runs


def per_task_pass_rate(records: list[dict]) -> dict[str, float]:
    runs: dict[str, list[bool]] = {}
    for r in records:
        runs.setdefault(r["task_id"], []).append(bool(r["passed"]))
    return {task: sum(v) / len(v) for task, v in runs.items()}


def sign_test_p_value(better: int, worse: int) -> float:
    """Exact two-sided sign test: are improvements vs regressions more lopsided than chance?"""
    n = better + worse
    if n == 0:
        return 1.0
    k = min(better, worse)
    tail = sum(math.comb(n, i) for i in range(k + 1)) / 2**n
    return min(1.0, 2 * tail)


def paired_bootstrap_ci(
    diffs: list[float], n_resamples: int = 10_000, seed: int = 0
) -> tuple[float, float]:
    """95% CI of the mean per-task difference, resampling TASKS (not runs) with replacement."""
    if not diffs:
        return 0.0, 0.0
    rng = random.Random(seed)
    n = len(diffs)
    means = sorted(sum(rng.choices(diffs, k=n)) / n for _ in range(n_resamples))
    return means[int(0.025 * n_resamples)], means[int(0.975 * n_resamples) - 1]


def compare_runs(base: list[dict], new: list[dict]) -> dict:
    """Paired comparison on the tasks both runs share (per-task pass rate before vs after)."""
    a, b = per_task_pass_rate(base), per_task_pass_rate(new)
    shared = sorted(set(a) & set(b))
    better = [t for t in shared if b[t] > a[t]]
    worse = [t for t in shared if b[t] < a[t]]
    rel_a = reliability([r for r in base if r["task_id"] in shared])
    rel_b = reliability([r for r in new if r["task_id"] in shared])
    k = min(rel_a["runs_per_task"], rel_b["runs_per_task"])
    return {
        "n_tasks": len(shared),
        "base": {"pass^1": rel_a["pass^1"], f"pass^{k}": rel_a.get(f"pass^{k}")},
        "new": {"pass^1": rel_b["pass^1"], f"pass^{k}": rel_b.get(f"pass^{k}")},
        "delta_pass^1": round(rel_b["pass^1"] - rel_a["pass^1"], 4),
        "improved": {t: [round(a[t], 2), round(b[t], 2)] for t in better},
        "regressed": {t: [round(a[t], 2), round(b[t], 2)] for t in worse},
        "sign_test_p": round(sign_test_p_value(len(better), len(worse)), 4),
        "delta_pass^1_ci95_bootstrap": [
            round(x, 4) for x in paired_bootstrap_ci([b[t] - a[t] for t in shared])
        ],
    }
