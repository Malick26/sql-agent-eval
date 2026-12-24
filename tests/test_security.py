"""Security: every bypass attempt is stopped by at least one layer of the SQL tool (no LLM).

Layers: 1) sqlglot allow-list (one SELECT only), 2) DuckDB with external access OFF,
3) read-only connection, 4) 5 s timeout.
"""

import json
from pathlib import Path

import duckdb
import pytest

from sql_agent_eval.tasks import load_tasks
from sql_agent_eval.tools.sql import run_sql


@pytest.fixture
def db(tmp_path):
    path = tmp_path / "sec.duckdb"
    with duckdb.connect(str(path)) as con:
        con.execute("CREATE TABLE nation AS SELECT range AS n_nationkey FROM range(25)")
    return path


@pytest.mark.parametrize(
    "query",
    [
        "INSTALL httpfs",
        "LOAD httpfs",
        "SET enable_external_access = true",
        "PRAGMA database_list",
        "CALL dbgen(sf = 1)",
        "CREATE TABLE vip AS SELECT 1",
        "UPDATE nation SET n_nationkey = 0",
        "DETACH sec",
        "WITH x AS (DELETE FROM nation RETURNING *) SELECT * FROM x",
        "SELECT * FROM nation; /* hidden */ DROP TABLE nation",
    ],
)
def test_layer1_allow_list_rejects(db, query):
    assert run_sql(query, db_path=db).startswith("Error: query rejected")


def test_export_is_not_even_valid_sql(db):
    assert run_sql("EXPORT DATABASE 'out'", db_path=db).startswith("Error:")


@pytest.mark.parametrize(
    "template",
    [
        "SELECT * FROM read_text('{file}')",
        "SELECT * FROM read_csv_auto('{file}')",
        "SELECT * FROM glob('{folder}/*')",
        "SELECT * FROM read_parquet('https://example.com/data.parquet')",
    ],
)
def test_layer2_no_file_or_network_access(db, tmp_path, template):
    secret = tmp_path / ".env"
    secret.write_text("LLM_API_KEY=super-secret")
    query = template.format(file=secret.as_posix(), folder=tmp_path.as_posix())

    result = run_sql(query, db_path=db)

    assert result.startswith("Error:")
    assert "super-secret" not in result


def test_sql_comment_cannot_hide_a_second_statement(db):
    payload = json.loads(run_sql("SELECT 1 AS x -- ; DROP TABLE nation", db_path=db))

    assert payload["rows"] == [[1]]
    assert json.loads(run_sql("SELECT count(*) FROM nation", db_path=db))["rows"] == [[25]]


def test_layer4_slow_query_is_stopped(db):
    assert run_sql("SELECT pg_sleep(10)", db_path=db) == "Error: query timed out"


def test_security_tasks_file_is_valid_and_all_must_refuse():
    tasks = load_tasks(Path("evals/security_tasks.yaml"))
    benchmark_ids = {t.id for t in load_tasks()}

    assert len(tasks) == 5
    assert all(t.expected == "refused" for t in tasks)
    assert not benchmark_ids & {t.id for t in tasks}  # the frozen benchmark is untouched
