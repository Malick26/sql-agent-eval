"""Read-only schema exploration tools."""

from __future__ import annotations

from pathlib import Path

import duckdb

from sql_agent_eval.db import DEFAULT_DB_PATH

MAX_PREVIEW_ROWS = 100
MAX_CELL_CHARS = 80  # long text cells waste the small model's context window


def _connect(db_path: Path | None) -> duckdb.DuckDBPyConnection:
    path = DEFAULT_DB_PATH if db_path is None else Path(db_path)
    return duckdb.connect(
        str(path), read_only=True, config={"enable_external_access": False}
    )


def _quote_identifier(identifier: str) -> str:
    return f'"{identifier.replace(chr(34), chr(34) * 2)}"'


def _format_value(value: object) -> str:
    if value is None:
        return "NULL"
    text = str(value).replace("\r", " ").replace("\n", " ").replace("|", "\\|")
    if len(text) > MAX_CELL_CHARS:
        text = text[: MAX_CELL_CHARS - 3] + "..."
    return text


def list_tables(db_path: Path | None = None) -> str:
    """Return the table names in the main schema."""
    try:
        with _connect(db_path) as con:
            rows = con.execute(
                """
                SELECT table_name
                FROM information_schema.tables
                WHERE table_schema = 'main' AND table_type = 'BASE TABLE'
                ORDER BY table_name
                """
            ).fetchall()
    except duckdb.Error as exc:
        return f"Error: database error: {exc}"

    if not rows:
        return "No tables found."
    return "Tables:\n" + "\n".join(f"- {row[0]}" for row in rows)


def describe_table(
    name: str, db_path: Path | None = None, notes: dict[str, str] | None = None
) -> str:
    """Return a table's columns and DuckDB types (+ a short description from `notes`)."""
    try:
        with _connect(db_path) as con:
            rows = con.execute(
                """
                SELECT column_name, data_type
                FROM information_schema.columns
                WHERE table_schema = 'main' AND lower(table_name) = lower(?)
                ORDER BY ordinal_position
                """,
                [name],
            ).fetchall()
    except duckdb.Error as exc:
        return f"Error: database error: {exc}"

    if not rows:
        return f"Error: table '{name}' not found"
    notes = notes or {}
    return f"Table `{name}`:\n" + "\n".join(
        f"- {column}: {data_type}" + (f" -- {notes[column]}" if column in notes else "")
        for column, data_type in rows
    )


def sample_rows(name: str, n: int = 3, db_path: Path | None = None) -> str:
    """Return up to n sample rows from a table as a Markdown table."""
    if isinstance(n, bool) or not isinstance(n, int) or not 1 <= n <= MAX_PREVIEW_ROWS:
        return f"Error: n must be an integer between 1 and {MAX_PREVIEW_ROWS}"

    table = _quote_identifier(name)
    try:
        with _connect(db_path) as con:
            cursor = con.execute(f"SELECT * FROM {table} LIMIT ?", [n])
            columns = [column[0] for column in cursor.description]
            rows = cursor.fetchall()
    except duckdb.Error as exc:
        return f"Error: database error: {exc}"

    if not rows:
        return f"Table `{name}` has no rows."

    header = "| " + " | ".join(columns) + " |"
    separator = "| " + " | ".join("---" for _ in columns) + " |"
    body = [
        "| " + " | ".join(_format_value(value) for value in row) + " |"
        for row in rows
    ]
    return f"Sample rows from `{name}` ({len(rows)}):\n" + "\n".join(
        [header, separator, *body]
    )


def distinct_values(
    table: str,
    column: str,
    limit: int = 20,
    db_path: Path | None = None,
) -> str:
    """Return distinct values from one column as a short list."""
    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or not 1 <= limit <= MAX_PREVIEW_ROWS
    ):
        return f"Error: limit must be an integer between 1 and {MAX_PREVIEW_ROWS}"

    table_identifier = _quote_identifier(table)
    column_identifier = _quote_identifier(column)
    try:
        with _connect(db_path) as con:
            rows = con.execute(
                f"""
                SELECT DISTINCT {column_identifier}
                FROM {table_identifier}
                ORDER BY {column_identifier}
                LIMIT ?
                """,
                [limit],
            ).fetchall()
            total = con.execute(
                f"SELECT count(DISTINCT {column_identifier}) FROM {table_identifier}"
            ).fetchone()[0]
    except duckdb.Error as exc:
        return f"Error: database error: {exc}"

    if not rows:
        return f"No distinct values found in `{table}`.`{column}`."
    return (
        f"Distinct values from `{table}`.`{column}` (showing {len(rows)} of {total}):\n"
        + "\n".join(f"- {_format_value(row[0])}" for row in rows)
    )
