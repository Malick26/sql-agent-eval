"""v2 "data context": what a real data team would give an analyst on day one.

- COLUMN_NOTES: a data dictionary (what each column means), shown by describe_table.
- GLOSSARY: business definitions (e.g. how revenue is computed).
- data_context(): the date range of the data, so relative dates ("last year") make sense.

Everything here describes the DATABASE, never a specific eval question.
"""

from __future__ import annotations

from pathlib import Path

import duckdb

COLUMN_NOTES: dict[str, str] = {
    # orders
    "o_orderkey": "order id",
    "o_custkey": "customer who placed the order (-> customer.c_custkey)",
    "o_orderstatus": "F = fulfilled, O = open, P = partially fulfilled",
    "o_totalprice": "total value of the order (this is the 'order value')",
    "o_orderdate": "date the order was placed (use for 'orders placed in ...', 'order year')",
    "o_orderpriority": "priority, e.g. '1-URGENT'",
    "o_clerk": "clerk who handled the order",
    "o_shippriority": "shipping priority",
    "o_comment": "free text",
    # lineitem
    "l_orderkey": "order this line belongs to (-> orders.o_orderkey)",
    "l_partkey": "part sold (-> part.p_partkey)",
    "l_suppkey": "supplier of the part (-> supplier.s_suppkey)",
    "l_linenumber": "line number inside the order",
    "l_quantity": "quantity",
    "l_extendedprice": "quantity x unit price, BEFORE discount",
    "l_discount": "discount as a fraction (0.00 to 0.10)",
    "l_tax": "tax as a fraction",
    "l_returnflag": "R = returned, A / N = not returned",
    "l_linestatus": "F = fulfilled, O = open",
    "l_shipdate": "date the item was shipped (use for 'shipped in ...', 'ship year')",
    "l_commitdate": "date the delivery was promised to the customer",
    "l_receiptdate": "date the customer received the item (late = received after commit date)",
    "l_shipinstruct": "delivery instruction",
    "l_shipmode": "shipping mode: AIR, REG AIR, MAIL, SHIP, TRUCK, RAIL, FOB",
    "l_comment": "free text",
    # customer
    "c_custkey": "customer id",
    "c_name": "customer name, e.g. 'Customer#000000001'",
    "c_nationkey": "customer's country (-> nation.n_nationkey)",
    "c_acctbal": "account balance",
    "c_mktsegment": "market segment, e.g. 'AUTOMOBILE'",
    # supplier
    "s_suppkey": "supplier id",
    "s_name": "supplier name, e.g. 'Supplier#000000001'",
    "s_nationkey": "supplier's country (-> nation.n_nationkey)",
    "s_acctbal": "account balance",
    # part / partsupp
    "p_partkey": "part id",
    "p_name": "part name",
    "p_type": "part type, e.g. 'STANDARD POLISHED TIN'",
    "p_container": "container, e.g. 'SM CASE'",
    "p_retailprice": "list price",
    "ps_partkey": "part (-> part.p_partkey)",
    "ps_suppkey": "supplier (-> supplier.s_suppkey)",
    "ps_availqty": "quantity in stock at this supplier",
    "ps_supplycost": "cost of the part from this supplier",
    # nation / region
    "n_nationkey": "country id",
    "n_name": "country name in capitals, e.g. 'GERMANY'",
    "n_regionkey": "region (-> region.r_regionkey)",
    "r_regionkey": "region id",
    "r_name": "region name in capitals, e.g. 'EUROPE'",
}

GLOSSARY = """Business definitions (use them unless the question defines the term itself):
- revenue = SUM(l_extendedprice * (1 - l_discount))  (price after discount)
- sales or revenue "in" a period: filter on o_orderdate (on l_shipdate if the question says shipped)
- order value = o_totalprice
- a line item is late when l_receiptdate > l_commitdate

Compute every number you report inside the SQL query: the query must return exactly what the
question asks for (e.g. a percentage column), not only the parts needed to compute it."""


def data_context(db_path: Path) -> str:
    """Glossary + the data's date range ("today" = the last order date)."""
    text = GLOSSARY
    try:
        with duckdb.connect(str(db_path), read_only=True) as con:
            row = con.execute("SELECT min(o_orderdate), max(o_orderdate) FROM orders").fetchone()
    except duckdb.Error:
        return text
    first, last = row if row else (None, None)
    if first is None or last is None:
        return text
    return text + (
        f"\n\nDates: orders go from {first} to {last}. Treat {last} as 'today'. "
        f"'Last year' = the last full calendar year, {last.year - 1}; 'this year' = {last.year}. "
        "Say which year or period you used in your answer."
    )
