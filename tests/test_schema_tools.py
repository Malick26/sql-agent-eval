import duckdb
import pytest

from sql_agent_eval.tools.schema import (
    describe_table,
    distinct_values,
    list_tables,
    sample_rows,
)


@pytest.fixture
def schema_db(tmp_path):
    path = tmp_path / "schema.duckdb"
    with duckdb.connect(str(path)) as con:
        con.execute("CREATE TABLE customers (id INTEGER, name VARCHAR)")
        con.execute("CREATE TABLE orders (order_id BIGINT)")
        con.execute(
            "INSERT INTO customers VALUES (1, 'Alice'), (2, 'Bob'), (3, 'Alice')"
        )
    return path


def test_list_tables(schema_db):
    result = list_tables(db_path=schema_db)

    assert result == "Tables:\n- customers\n- orders"


def test_describe_table(schema_db):
    result = describe_table("customers", db_path=schema_db)

    assert result == "Table `customers`:\n- id: INTEGER\n- name: VARCHAR"


def test_sample_rows(schema_db):
    result = sample_rows("customers", n=2, db_path=schema_db)

    assert "Sample rows from `customers` (2):" in result
    assert "| id | name |" in result
    assert "| 1 | Alice |" in result
    assert "| 2 | Bob |" in result


def test_distinct_values(schema_db):
    result = distinct_values("customers", "name", limit=20, db_path=schema_db)

    assert result == "Distinct values from `customers`.`name` (showing 2 of 2):\n- Alice\n- Bob"


def test_distinct_values_says_when_list_is_partial(schema_db):
    result = distinct_values("customers", "id", limit=1, db_path=schema_db)

    assert "(showing 1 of 3)" in result


def test_describe_table_is_case_insensitive(schema_db):
    assert describe_table("CUSTOMERS", db_path=schema_db).startswith("Table `CUSTOMERS`:")


def test_unknown_table_returns_error(schema_db):
    assert describe_table("nope", db_path=schema_db).startswith("Error:")
    assert sample_rows("nope", db_path=schema_db).startswith("Error:")
    assert distinct_values("nope", "x", db_path=schema_db).startswith("Error:")


def test_injection_in_table_name_is_just_a_missing_table(schema_db):
    result = sample_rows('customers"; DROP TABLE customers; --', db_path=schema_db)

    assert result.startswith("Error:")
    assert "Alice" in sample_rows("customers", db_path=schema_db)  # table still there


@pytest.mark.parametrize("n", [0, 101, True])
def test_sample_rows_rejects_bad_n(schema_db, n):
    assert sample_rows("customers", n=n, db_path=schema_db).startswith("Error:")


def test_long_text_is_truncated(tmp_path):
    path = tmp_path / "long.duckdb"
    with duckdb.connect(str(path)) as con:
        con.execute("CREATE TABLE t AS SELECT repeat('x', 500) AS note")

    result = sample_rows("t", db_path=path)

    assert "x" * 77 + "..." in result
    assert "x" * 81 not in result


def test_cannot_read_a_file_through_table_name(schema_db, tmp_path):
    csv = tmp_path / "secret.csv"
    csv.write_text("key\nsuper-secret\n")

    result = sample_rows(csv.as_posix(), db_path=schema_db)

    assert result.startswith("Error:")
    assert "super-secret" not in result
