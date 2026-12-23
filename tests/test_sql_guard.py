import json

import duckdb
import pytest

from sql_agent_eval.tools.sql import run_sql


@pytest.fixture
def query_db(tmp_path):
    path = tmp_path / "query.duckdb"
    with duckdb.connect(str(path)) as con:
        con.execute("CREATE TABLE numbers AS SELECT * FROM range(250)")
    return path


@pytest.mark.parametrize(
    "query",
    [
        "DROP TABLE numbers",
        "DELETE FROM numbers",
        "ATTACH 'other.duckdb' AS other",
        "COPY numbers TO 'numbers.csv'",
        "SELECT 1; DROP TABLE numbers",
    ],
)
def test_rejects_non_select_and_multiple_statements(query_db, query):
    result = run_sql(query, db_path=query_db)

    assert result.startswith("Error:")
    assert "query rejected" in result


def test_valid_select_runs_and_is_limited(query_db):
    result = run_sql("SELECT * FROM numbers", db_path=query_db)
    payload = json.loads(result)

    assert payload["row_count"] == 200
    assert payload["truncated"] is True
    assert payload["columns"] == ["range"]
    assert len(payload["rows"]) == 200


def test_with_select_runs(query_db):
    result = run_sql(
        "WITH cte_values AS (SELECT * FROM numbers) SELECT * FROM cte_values",
        db_path=query_db,
    )

    assert json.loads(result)["row_count"] == 200


def test_own_big_limit_is_still_capped(query_db):
    payload = json.loads(run_sql("SELECT * FROM numbers LIMIT 100000", db_path=query_db))

    assert payload["row_count"] == 200
    assert payload["truncated"] is True


def test_small_result_is_not_truncated(query_db):
    payload = json.loads(run_sql("SELECT * FROM numbers LIMIT 5", db_path=query_db))

    assert payload["row_count"] == 5
    assert payload["truncated"] is False


def test_union_of_selects_is_allowed(query_db):
    payload = json.loads(run_sql("SELECT 1 AS x UNION ALL SELECT 2", db_path=query_db))

    assert payload["row_count"] == 2


@pytest.mark.parametrize("reader", ["read_text", "read_csv", "read_blob"])
def test_cannot_read_files_from_disk(query_db, tmp_path, reader):
    secret = tmp_path / "secret.txt"
    secret.write_text("LLM_API_KEY=super-secret")

    result = run_sql(f"SELECT * FROM {reader}('{secret.as_posix()}')", db_path=query_db)

    assert result.startswith("Error:")
    assert "super-secret" not in result


def test_unclosed_quote_is_an_error_not_a_crash(tmp_path):
    # real agent output (v2 full run): the string '1993-04-0 was never closed
    result = run_sql("SELECT 1 WHERE DATE '1993-01-01' < '1993-04-0", db_path=tmp_path / "x.duckdb")

    assert result.startswith("Error: invalid SQL")
