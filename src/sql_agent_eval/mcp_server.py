"""MCP server (step 15): the same read-only tools, usable from Claude Desktop or any MCP client.

Run:  uv run sql-agent-eval mcp       (stdio transport)

The server exposes the TOOLS, not the agent: the client's own LLM does the reasoning.
Every safety layer of the SQL tool applies unchanged (SELECT allow-list, read-only
connection, no file/network access, 200-row cap, 5 s timeout).
"""

from __future__ import annotations

import os
from pathlib import Path

from mcp.server.mcpserver import MCPServer

from sql_agent_eval.context import COLUMN_NOTES, data_context
from sql_agent_eval.db import DEFAULT_DB_PATH
from sql_agent_eval.tools import schema as schema_tools
from sql_agent_eval.tools import sql as sql_tools


def db_path() -> Path:
    """SQL_AGENT_DB overrides the default database path (useful when the client's cwd differs)."""
    return Path(os.getenv("SQL_AGENT_DB", str(DEFAULT_DB_PATH)))


server = MCPServer(
    "sql-agent-eval",
    instructions=(
        "Read-only access to a TPC-H sales database (DuckDB). Call business_context first, "
        "then list_tables / describe_table, then run_sql with ONE SELECT query."
    ),
)


@server.tool()
def business_context() -> str:
    """Business definitions (e.g. revenue) and the date range of the data."""
    return data_context(db_path())


@server.tool()
def list_tables() -> str:
    """List all tables in the database."""
    return schema_tools.list_tables(db_path=db_path())


@server.tool()
def describe_table(table: str) -> str:
    """Columns, types and what each column means, for one table (e.g. "orders")."""
    return schema_tools.describe_table(table, db_path=db_path(), notes=COLUMN_NOTES)


@server.tool()
def sample_rows(table: str) -> str:
    """3 example rows of a table."""
    return schema_tools.sample_rows(table, n=3, db_path=db_path())


@server.tool()
def distinct_values(table: str, column: str) -> str:
    """Up to 20 distinct values of a column (to see how text values are written)."""
    return schema_tools.distinct_values(table, column, limit=20, db_path=db_path())


@server.tool()
def run_sql(query: str) -> str:
    """Run ONE read-only DuckDB SELECT query. Returns JSON (max 200 rows)."""
    return sql_tools.run_sql(query, db_path=db_path())
