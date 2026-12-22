"""v2 data context: column notes, glossary and date range (no LLM)."""

import duckdb

from sql_agent_eval.context import COLUMN_NOTES, GLOSSARY, data_context
from sql_agent_eval.tools.schema import describe_table


def test_describe_table_shows_column_notes(tmp_path):
    path = tmp_path / "o.duckdb"
    with duckdb.connect(str(path)) as con:
        con.execute("CREATE TABLE orders (o_orderdate DATE, o_totalprice DOUBLE, extra INT)")

    text = describe_table("orders", db_path=path, notes=COLUMN_NOTES)

    assert "- o_orderdate: DATE -- date the order was placed" in text
    assert "- extra: INTEGER" in text  # no note -> plain line
    assert "--" not in describe_table("orders", db_path=path)  # v0/v1: no notes


def test_data_context_gives_date_range_and_last_year(tmp_path):
    path = tmp_path / "o.duckdb"
    with duckdb.connect(str(path)) as con:
        con.execute("CREATE TABLE orders (o_orderdate DATE)")
        con.execute("INSERT INTO orders VALUES ('1995-06-01'), ('1992-01-01'), ('1998-08-02')")

    text = data_context(path)

    assert text.startswith(GLOSSARY)
    assert "orders go from 1992-01-01 to 1998-08-02" in text
    assert "'Last year' = the last full calendar year, 1997" in text


def test_data_context_without_orders_table_is_glossary_only(tmp_path):
    path = tmp_path / "empty.duckdb"
    duckdb.connect(str(path)).close()

    assert data_context(path) == GLOSSARY


def test_every_dated_column_has_a_note():
    for column in ("o_orderdate", "l_shipdate", "l_commitdate", "l_receiptdate"):
        assert "date" in COLUMN_NOTES[column]
