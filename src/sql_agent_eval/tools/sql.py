"""Safe, read-only SQL execution for the agent."""

from __future__ import annotations

import json
import threading
from pathlib import Path

import duckdb
import sqlglot
from sqlglot import exp
from sqlglot.errors import SqlglotError

from sql_agent_eval.db import DEFAULT_DB_PATH

ROW_LIMIT = 200
QUERY_TIMEOUT_SECONDS = 5.0


class QueryRejectedError(ValueError):
    """A query failed the SQL allow-list."""


def _validate_query(query: str) -> exp.Query:
    try:
        statements = sqlglot.parse(query, dialect="duckdb")
    except SqlglotError as exc:  # ParseError, and TokenError (e.g. a quote never closed)
        raise ValueError(f"invalid SQL: {exc}") from exc

    if len(statements) != 1:
        raise QueryRejectedError("query rejected: only one SQL statement is allowed")

    statement = statements[0]
    # SELECT, or set operations of SELECTs (UNION / INTERSECT / EXCEPT)
    if not isinstance(statement, (exp.Select, exp.SetOperation)):
        raise QueryRejectedError("query rejected: only SELECT statements are allowed")

    with_clause = statement.args.get("with_")
    if with_clause is not None:
        for cte in with_clause.expressions:
            if not isinstance(cte.this, exp.Select):
                raise QueryRejectedError("query rejected: CTEs must contain SELECT statements")

    return statement


def _execute_with_timeout(
    con: duckdb.DuckDBPyConnection, sql: str
) -> tuple[list[str], list[tuple]]:
    timer = threading.Timer(QUERY_TIMEOUT_SECONDS, con.interrupt)
    timer.daemon = True
    timer.start()
    try:
        cursor = con.execute(sql)
        columns = [column[0] for column in cursor.description]
        return columns, cursor.fetchall()
    except duckdb.InterruptException as exc:
        raise TimeoutError("query timed out") from exc
    finally:
        timer.cancel()


def run_sql(query: str, db_path: Path | None = None) -> str:
    """Run one read-only SELECT and return a compact JSON result."""
    try:
        statement = _validate_query(query)
    except ValueError as exc:
        return f"Error: {exc}"

    # Always cap the result, even if the query has its own (bigger) LIMIT.
    # We fetch one extra row to know whether the result was truncated.
    inner = statement.sql(dialect="duckdb")
    sql = f"SELECT * FROM ({inner}) AS agent_query LIMIT {ROW_LIMIT + 1}"

    path = DEFAULT_DB_PATH if db_path is None else Path(db_path)
    try:
        # enable_external_access=False blocks read_csv/read_text/COPY/extension loading:
        # a SELECT could otherwise read any file on the PC (e.g. .env with API keys).
        with duckdb.connect(
            str(path), read_only=True, config={"enable_external_access": False}
        ) as con:
            columns, rows = _execute_with_timeout(con, sql)
    except TimeoutError as exc:
        return f"Error: {exc}"
    except duckdb.Error as exc:
        return f"Error: database error: {exc}"

    truncated = len(rows) > ROW_LIMIT
    rows = rows[:ROW_LIMIT]
    result = {
        "row_count": len(rows),
        "truncated": truncated,
        "columns": columns,
        "rows": rows,
    }
    return json.dumps(result, default=str)
