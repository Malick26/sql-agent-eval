import pytest

from sql_agent_eval.db import TPCH_TABLES, build_db, table_counts


@pytest.fixture(scope="module")
def tiny_db(tmp_path_factory):
    # scale 0.01 keeps the test fast (~1 s)
    return build_db(tmp_path_factory.mktemp("db") / "tpch.duckdb", scale=0.01)


def test_all_tpch_tables_exist(tiny_db):
    assert set(table_counts(tiny_db)) == TPCH_TABLES


def test_fixed_size_tables(tiny_db):
    counts = table_counts(tiny_db)
    assert counts["region"] == 5
    assert counts["nation"] == 25
    assert counts["orders"] > 0


def test_refuses_to_overwrite_by_default(tiny_db):
    with pytest.raises(FileExistsError):
        build_db(tiny_db, scale=0.01)


def test_every_gold_query_runs_on_tpch(tiny_db, tmp_path):
    from sql_agent_eval.tasks import build_gold, load_tasks

    tasks = load_tasks()
    summary = build_gold(tasks, db_path=tiny_db, gold_dir=tmp_path / "gold")

    assert set(summary) == {t.id for t in tasks if t.gold_sql}
