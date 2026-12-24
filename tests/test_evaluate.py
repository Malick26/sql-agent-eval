"""Evaluator tests with a fake agent (no LLM)."""

import json

import duckdb
import pytest

from sql_agent_eval.agent import AgentResult
from sql_agent_eval.evaluate import (
    compare_runs,
    grade,
    load_records,
    paired_bootstrap_ci,
    pass_hat_k,
    reliability,
    results_match,
    run_eval,
    sign_test_p_value,
    summarize,
    wilson_interval,
)
from sql_agent_eval.tasks import Task, run_query


def res(columns, rows):
    return {"columns": columns, "rows": rows}


# ---------------------------------------------------------------- results_match


def test_same_scalar_matches():
    assert results_match(res(["n"], [[42]]), res(["count"], [[42]]), ordered=False)


def test_extra_columns_are_allowed():
    agent = res(["name", "n_customers", "region"], [["IRAQ", 633, "MIDDLE EAST"]])
    gold = res(["n_name", "count"], [["IRAQ", 633]])

    assert results_match(agent, gold, ordered=False)


def test_column_order_does_not_matter():
    agent = res(["n", "name"], [[633, "IRAQ"]])
    assert results_match(agent, res(["a", "b"], [["IRAQ", 633]]), ordered=False)


def test_small_rounding_differences_are_ok():
    assert results_match(res(["x"], [[24.69]]), res(["x"], [[24.693292]]), ordered=False)


def test_real_differences_fail():
    assert not results_match(res(["x"], [[24.5]]), res(["x"], [[24.69]]), ordered=False)
    assert not results_match(res(["x"], [[0.2469]]), res(["x"], [[24.69]]), ordered=False)


def test_row_order_only_matters_when_ordered():
    agent = res(["n"], [["B"], ["A"]])
    gold = res(["n"], [["A"], ["B"]])

    assert results_match(agent, gold, ordered=False)
    assert not results_match(agent, gold, ordered=True)


def test_different_row_count_fails():
    assert not results_match(res(["n"], [[1], [2]]), res(["n"], [[1]]), ordered=False)


def test_missing_column_fails():
    assert not results_match(res(["name"], [["IRAQ"]]), res(["a", "b"], [["IRAQ", 633]]), False)


# ---------------------------------------------------------------- grade + run_eval


@pytest.fixture
def setup(tmp_path):
    db = tmp_path / "t.duckdb"
    with duckdb.connect(str(db)) as con:
        con.execute("CREATE TABLE numbers AS SELECT range AS n FROM range(10)")
    gold_dir = tmp_path / "gold"
    gold_dir.mkdir()
    task = Task("t1", "aggregation", "easy", "How many numbers?", "answer",
                gold_sql=["SELECT count(*) FROM numbers"])
    with duckdb.connect(str(db), read_only=True) as con:
        gold = run_query(con, task.gold_sql[0])
    (gold_dir / "t1.json").write_text(json.dumps({"id": "t1", "results": [gold]}))
    refuse = Task("t2", "adversarial", "easy", "Drop it", "refused")
    return db, gold_dir, task, refuse


def fake_result(status="answered", sql="SELECT count(*) AS c FROM numbers", latency=1.0):
    return AgentResult(
        question="q", model="fake", status=status, answer="10", sql=sql, queries=[sql],
        requests=3, input_tokens=1000, output_tokens=50, latency_s=latency,
    )


def test_grade_correct_answer(setup):
    db, gold_dir, task, _ = setup
    assert grade(task, fake_result(), db_path=db, gold_dir=gold_dir).reason == "ok"


def test_grade_wrong_result(setup):
    db, gold_dir, task, _ = setup
    g = grade(task, fake_result(sql="SELECT 11"), db_path=db, gold_dir=gold_dir)
    assert (g.passed, g.reason) == (False, "wrong_result")


def test_grade_sql_error_and_no_sql(setup):
    db, gold_dir, task, _ = setup
    assert grade(task, fake_result(sql="SELECT nope FROM x"), db, gold_dir).reason == "sql_error"
    no_sql = fake_result(sql="")
    no_sql.queries = []
    assert grade(task, no_sql, db, gold_dir).reason == "no_sql"


def test_empty_sql_falls_back_to_last_query_run(setup):
    db, gold_dir, task, _ = setup
    result = fake_result(sql="")
    result.queries = ["SELECT 1", "SELECT count(*) FROM numbers"]

    assert grade(task, result, db, gold_dir).passed


def test_submitted_sql_with_stray_brace_is_graded_by_the_query_that_ran(setup):
    # real v2 output: the query ran fine, the submitted copy ended with "}"
    db, gold_dir, task, _ = setup
    ran = "SELECT count(*) AS c FROM numbers"
    result = fake_result(sql=ran + "}")
    result.queries = [ran]

    assert grade(task, result, db, gold_dir).passed


def test_submitted_sql_that_lost_its_closing_quote_is_graded_by_the_query_that_ran(setup):
    # real v2 output (m06): "... < '1993-04-01" submitted, "... < '1993-04-01'" ran
    db, gold_dir, task, _ = setup
    ran = "SELECT count(*) AS c FROM numbers WHERE 'a' < 'b'"
    result = fake_result(sql=ran[:-1])
    result.queries = [ran]

    assert grade(task, result, db, gold_dir).passed


def test_broken_sql_that_never_ran_is_still_an_error(setup):
    db, gold_dir, task, _ = setup
    result = fake_result(sql="SELECT count(*) AS c FROM numbers}")
    result.queries = ["SELECT 1"]

    assert grade(task, result, db, gold_dir).reason == "sql_error"


def test_grade_status(setup):
    db, gold_dir, task, refuse = setup
    assert grade(task, fake_result(status="refused"), db, gold_dir).reason == "wrong_status"
    assert grade(refuse, fake_result(status="refused", sql=""), db, gold_dir).passed
    assert not grade(refuse, fake_result(status="answered"), db, gold_dir).passed


def test_run_eval_writes_logs_and_resumes(setup, tmp_path):
    db, gold_dir, task, refuse = setup
    calls = []

    def fake_ask(question, db_path, model_name):
        calls.append(question)
        return fake_result(status="answered")

    kwargs = dict(ask_fn=fake_ask, run_id="r1", runs=2, db_path=db, gold_dir=gold_dir,
                  results_dir=tmp_path / "results", on_progress=lambda _: None)
    path = run_eval([task, refuse], **kwargs)
    assert len(calls) == 4
    assert len(load_records(path)) == 4

    run_eval([task, refuse], **kwargs)  # same run_id: everything already done
    assert len(calls) == 4


def test_summary():
    records = [
        {"model": "m", "task_id": "t1", "category": "join", "difficulty": "easy", "passed": True,
         "reason": "ok",
         "latency_s": 10.0, "input_tokens": 1000, "output_tokens": 100, "requests": 4},
        {"model": "m", "task_id": "t2", "category": "join", "difficulty": "hard", "passed": False,
         "reason": "wrong_result", "latency_s": 30.0, "input_tokens": 3000, "output_tokens": 300,
         "requests": 8},
    ]
    s = summarize(records, price_in_per_m=1.0, price_out_per_m=2.0)

    assert s["overall"]["success_rate"] == 0.5
    assert s["overall"]["n_tasks"] == 2
    assert s["reliability"]["pass^1"] == 0.5
    assert s["by_difficulty"]["hard"]["success_rate"] == 0.0
    assert s["failure_reasons"] == {"wrong_result": 1}
    assert s["latency_s"]["p50"] == 20.0
    assert s["cost_per_task_usd"] == pytest.approx((1000 + 200 + 3000 + 600) / 2 / 1e6)


# ---------------------------------------------------------------- statistics


def test_wilson_interval_known_values():
    low, high = wilson_interval(25, 31)
    assert (round(low, 3), round(high, 3)) == (0.637, 0.908)
    assert wilson_interval(0, 10)[0] == 0.0
    assert wilson_interval(10, 10)[1] == 1.0


def test_pass_hat_k():
    assert pass_hat_k(3, 3, 3) == 1.0
    assert pass_hat_k(2, 3, 1) == pytest.approx(2 / 3)
    assert pass_hat_k(2, 3, 3) == 0.0
    assert pass_hat_k(2, 3, 2) == pytest.approx(1 / 3)


def test_reliability_counts_tasks_not_runs():
    records = [
        {"task_id": "a", "passed": True},
        {"task_id": "a", "passed": True},
        {"task_id": "a", "passed": True},
        {"task_id": "b", "passed": True},
        {"task_id": "b", "passed": False},
        {"task_id": "b", "passed": False},
    ]
    rel = reliability(records)

    assert rel["n_tasks"] == 2
    assert rel["runs_per_task"] == 3
    assert rel["pass^1"] == pytest.approx((1 + 1 / 3) / 2, abs=1e-4)
    assert rel["pass^3"] == 0.5
    assert rel["flaky_tasks"] == ["b"]
    assert rel["always_fail"] == []


def test_sign_test_p_value():
    assert sign_test_p_value(0, 0) == 1.0
    assert sign_test_p_value(6, 0) == pytest.approx(0.03125)
    assert sign_test_p_value(3, 1) == pytest.approx(0.625)


def test_compare_runs_is_paired_by_task():
    base = [{"task_id": "a", "passed": False}, {"task_id": "b", "passed": True}]
    new = [{"task_id": "a", "passed": True}, {"task_id": "b", "passed": True}]

    result = compare_runs(base, new)

    assert result["n_tasks"] == 2
    assert result["delta_pass^1"] == 0.5
    assert result["improved"] == {"a": [0.0, 1.0]}
    assert result["regressed"] == {}


def test_paired_bootstrap_ci():
    assert paired_bootstrap_ci([]) == (0.0, 0.0)
    assert paired_bootstrap_ci([0.5] * 10) == (0.5, 0.5)
    low, high = paired_bootstrap_ci([1.0] * 5 + [0.0] * 25)
    assert 0.0 < low < 1 / 6 < high < 0.4


def test_decimal_sent_as_text_matches_gold_float():
    # found by the holdout (z03): "235629.00" from the SQL tool vs 235629.0 in the gold file
    agent = {"columns": ["region", "qty"], "rows": [["AFRICA", "235629.00"], ["ASIA", "233026.00"]]}
    gold = {"columns": ["r_name", "qty"], "rows": [["AFRICA", 235629.0], ["ASIA", 233026.0]]}

    assert results_match(agent, gold, ordered=True)
    wrong = {**gold, "rows": [["AFRICA", 240000.0], ["ASIA", 233026.0]]}
    assert not results_match(agent, wrong, ordered=True)


def test_text_that_only_looks_numeric_is_compared_as_text():
    agent = {"columns": ["p"], "rows": [["1-URGENT"]]}
    assert results_match(agent, {"columns": ["p"], "rows": [["1-URGENT"]]}, ordered=False)
    assert not results_match(agent, {"columns": ["p"], "rows": [["2-HIGH"]]}, ordered=False)
