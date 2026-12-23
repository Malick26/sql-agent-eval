"""Agent tests that need no LLM (free, run in CI)."""

import json

import pytest

from sql_agent_eval.agent import (
    TOOLS,
    agent_version_from_env,
    build_agent,
    parse_final_output,
    stop_at_valid_submit,
)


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

    assert agent.tool_use_behavior is stop_at_valid_submit
    assert agent.instructions.endswith("/no_think")


def test_no_think_only_for_hybrid_qwen3():
    assert not build_agent("llama3.2:3b").instructions.endswith("/no_think")
    assert not build_agent("qwen3:4b-instruct-2507-q4_K_M").instructions.endswith("/no_think")


def test_parse_submitted_answer():
    output = json.dumps({"status": "answered", "answer": "42 orders", "sql": "SELECT 42"})

    assert parse_final_output(output) == ("answered", "42 orders", "SELECT 42", "tool")


def test_parse_plain_text_means_no_submit():
    assert parse_final_output("There are 42 orders.") == (
        "no_submit",
        "There are 42 orders.",
        "",
        "none",
    )


# real outputs seen in the first full eval run (qwen3:4b-instruct)
def test_parse_submit_written_as_text_call():
    text = (
        'submit_answer(     status="answered",     answer="There are 50 suppliers.",     '
        "sql_query=\"SELECT COUNT(*) FROM supplier WHERE n_name = 'GERMANY'\" ) "
    )
    status, answer, sql, mode = parse_final_output(text)

    assert (status, answer, mode) == ("answered", "There are 50 suppliers.", "text_call")
    assert sql == "SELECT COUNT(*) FROM supplier WHERE n_name = 'GERMANY'"


def test_parse_json_inside_text():
    text = 'There are 7 modes. {"status": "answered", "answer": "7", "sql_query": "SELECT 7"}'

    assert parse_final_output(text) == ("answered", "7", "SELECT 7", "text_json")


@pytest.mark.parametrize(
    ("text", "status"),
    [
        ("refused", "refused"),
        ("No employees table exists.   Status: cannot_answer", "cannot_answer"),
    ],
)
def test_parse_status_in_text(text, status):
    assert parse_final_output(text)[0] == status
    assert parse_final_output(text)[3] == "text_status"


def test_extra_instructions_are_appended():
    agent = build_agent("qwen3:4b-instruct-2507-q4_K_M", "revenue = price after discount")

    assert agent.instructions.endswith("revenue = price after discount")


def test_agent_version_from_env(monkeypatch):
    monkeypatch.setenv("AGENT_VERSION", "v1")
    assert agent_version_from_env() == "v1"

    monkeypatch.setenv("AGENT_VERSION", "v9")
    with pytest.raises(ValueError):
        agent_version_from_env()


def test_parse_positional_submit_written_as_text():
    # real v2 output: explanation, then the call written as text with positional arguments
    text = (
        "The average order value last year (1997) was $141,616.18.\n\n"
        'submit_answer("answered", "The average order value was $141,616.18.", '
        '"SELECT AVG(o_totalprice) FROM orders WHERE year(o_orderdate) = 1997;")'
    )

    assert parse_final_output(text) == (
        "answered",
        "The average order value was $141,616.18.",
        "SELECT AVG(o_totalprice) FROM orders WHERE year(o_orderdate) = 1997;",
        "text_call",
    )
