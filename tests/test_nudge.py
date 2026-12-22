"""v1 nudge and v2 guard end to end, against a fake OpenAI-compatible server (no real LLM)."""

import duckdb
import pytest
from fake_llm import FakeLLM, text, tool_call

from sql_agent_eval.agent import NO_SQL_ERROR, NUDGE_MESSAGE, ask

SQL = "SELECT count(*) AS n FROM numbers"
SUBMIT = tool_call("submit_answer", {"status": "answered", "answer": "10", "sql_query": SQL})


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "n.duckdb"
    with duckdb.connect(str(path)) as con:
        con.execute("CREATE TABLE numbers AS SELECT * FROM range(10)")
    return path


@pytest.fixture
def llm_env(monkeypatch):
    def start(script):
        fake = FakeLLM(script)
        monkeypatch.setenv("LLM_BASE_URL", fake.url)
        monkeypatch.setenv("LLM_API_KEY", "fake")
        monkeypatch.setenv("NO_PROXY", "127.0.0.1")
        monkeypatch.setenv("no_proxy", "127.0.0.1")
        return fake

    return start


def test_good_run_is_not_nudged(db, llm_env):
    fake = llm_env([tool_call("run_sql", {"query": SQL}), SUBMIT])

    result = ask("How many?", db_path=db, model_name="fake", nudge=True, version="v1")

    assert (result.status, result.submit_mode, result.nudged) == ("answered", "tool", False)
    assert result.queries == [SQL]
    assert len(fake.requests) == 2


def test_plain_text_ending_gets_one_nudge(db, llm_env):
    fake = llm_env([
        tool_call("run_sql", {"query": SQL}),
        text("There are 10 numbers."),  # forgets submit_answer
        SUBMIT,  # after the nudge
    ])

    result = ask("How many?", db_path=db, model_name="fake", nudge=True, version="v1")

    assert (result.status, result.submit_mode, result.nudged) == ("answered", "tool", True)
    assert result.requests == 3
    last_user_message = fake.requests[-1]["messages"][-1]
    assert last_user_message["role"] == "user"
    assert last_user_message["content"] == NUDGE_MESSAGE


def test_without_nudge_v0_behaviour_is_kept(db, llm_env):
    llm_env([tool_call("run_sql", {"query": SQL}), text("There are 10 numbers.")])

    result = ask("How many?", db_path=db, model_name="fake", nudge=False, version="v1")

    assert (result.status, result.submit_mode, result.nudged) == ("no_submit", "none", False)


def test_v2_rejects_an_answer_without_sql_and_lets_the_model_retry(db, llm_env):
    fake = llm_env([
        SUBMIT,  # answers from memory, no SQL run
        tool_call("run_sql", {"query": SQL}),
        SUBMIT,
    ])

    result = ask("How many?", db_path=db, model_name="fake", version="v2")

    assert (result.status, result.submit_mode, result.nudged) == ("answered", "tool", False)
    assert result.queries == [SQL]
    assert result.agent_version == "v2"
    tool_outputs = [m for m in fake.requests[1]["messages"] if m["role"] == "tool"]
    assert tool_outputs[-1]["content"] == NO_SQL_ERROR


def test_v1_accepts_an_answer_without_sql(db, llm_env):
    llm_env([SUBMIT])

    result = ask("How many?", db_path=db, model_name="fake", version="v1")

    assert (result.status, result.queries) == ("answered", [])


def test_v2_sends_the_data_context(db, llm_env):
    fake = llm_env([tool_call("run_sql", {"query": SQL}), SUBMIT])

    ask("How many?", db_path=db, model_name="fake", version="v2")

    system = fake.requests[0]["messages"][0]
    assert system["role"] == "system"
    assert "revenue = SUM(l_extendedprice * (1 - l_discount))" in system["content"]
