"""The MCP server exposes the same safe tools (no LLM, no network)."""

import asyncio
import json

import duckdb
import pytest

from sql_agent_eval.mcp_server import server


@pytest.fixture
def db(tmp_path, monkeypatch):
    path = tmp_path / "mcp.duckdb"
    with duckdb.connect(str(path)) as con:
        con.execute("CREATE TABLE orders (o_orderdate DATE)")
        con.execute("INSERT INTO orders VALUES ('1992-01-01'), ('1998-08-02')")
    monkeypatch.setenv("SQL_AGENT_DB", str(path))
    return path


def call(name, args):
    result = asyncio.run(server.call_tool(name, args))
    return result.content[0].text


def test_server_lists_the_read_only_tools():
    names = {tool.name for tool in asyncio.run(server.list_tools())}

    assert names == {
        "business_context",
        "list_tables",
        "describe_table",
        "sample_rows",
        "distinct_values",
        "run_sql",
    }


def test_run_sql_through_mcp(db):
    assert json.loads(call("run_sql", {"query": "SELECT count(*) AS n FROM orders"}))["rows"] == [
        [2]
    ]


def test_writes_are_still_rejected_through_mcp(db):
    assert call("run_sql", {"query": "DROP TABLE orders"}).startswith("Error: query rejected")


def test_context_and_column_notes_through_mcp(db):
    assert "Treat 1998-08-02 as 'today'" in call("business_context", {})
    assert "date the order was placed" in call("describe_table", {"table": "orders"})
