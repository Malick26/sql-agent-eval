"""CI gate rules (no LLM)."""

from pathlib import Path

import pytest

from sql_agent_eval.gate import GateConfig, gate_verdict, load_gate_config, markdown_report
from sql_agent_eval.tasks import load_tasks


def rec(task_id, passed):
    return {"task_id": task_id, "passed": passed, "reason": "ok" if passed else "wrong_result",
            "status": "answered", "latency_s": 12.0}


CONFIG = GateConfig(tasks=["a", "b", "c", "d", "e"], baseline_pass_rate=1.0, max_drop=0.2)


def test_one_failure_out_of_five_is_tolerated():
    records = [rec(t, t != "a") for t in "abcde"]
    assert gate_verdict(records, CONFIG) == (True, 0.8)


def test_two_failures_out_of_five_fail_the_gate():
    records = [rec(t, t not in "ab") for t in "abcde"]
    assert gate_verdict(records, CONFIG) == (False, 0.6)


def test_no_records_fail_the_gate():
    assert gate_verdict([], CONFIG) == (False, 0.0)


def test_report_says_failed_and_lists_tasks():
    records = [rec("a", False), rec("b", True)]
    report = markdown_report(records, CONFIG, False, 0.5)
    assert report.startswith("## Eval gate: FAILED")
    assert "| a | FAIL | wrong_result |" in report


def test_real_gate_config_uses_known_non_holdout_tasks():
    config = load_gate_config()
    tasks = {t.id: t for t in load_tasks()}
    assert config.threshold == 0.8
    for task_id in config.tasks:
        assert task_id in tasks and not tasks[task_id].holdout


def test_bad_config_is_rejected(tmp_path: Path):
    path = tmp_path / "gate.yaml"
    path.write_text("tasks: [a]\nbaseline_pass_rate: 0.1\nmax_drop: 0.5\n")
    with pytest.raises(ValueError):
        load_gate_config(path)
