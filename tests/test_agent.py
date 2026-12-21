"""Agent tests that need no LLM (free, run in CI)."""

import json

from sql_agent_eval.agent import TOOLS, build_agent, parse_final_output


def test_agent_has_all_tools():
    names = {tool.name for tool in TOOLS}

    assert names == {
        "list_tables",
        "describe_table",
        "sample_rows",
        "distinct_values",
        "run_sql",
        "submit_answer",
    }


def test_agent_stops_at_submit_answer(monkeypatch):
    monkeypatch.setenv("AGENT_MODEL", "qwen3:4b")
    agent = build_agent()

    assert agent.tool_use_behavior == {"stop_at_tool_names": ["submit_answer"]}
    assert agent.instructions.endswith("/no_think")


def test_no_think_only_for_hybrid_qwen3():
    assert not build_agent("llama3.2:3b").instructions.endswith("/no_think")
    assert not build_agent("qwen3:4b-instruct-2507-q4_K_M").instructions.endswith("/no_think")


def test_parse_submitted_answer():
    output = json.dumps({"status": "answered", "answer": "42 orders", "sql": "SELECT 42"})

    assert parse_final_output(output) == ("answered", "42 orders", "SELECT 42")


def test_parse_plain_text_means_no_submit():
    assert parse_final_output("There are 42 orders.") == (
        "no_submit",
        "There are 42 orders.",
        "",
    )
