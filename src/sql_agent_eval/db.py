"""Build the local TPC-H DuckDB database the agent will query."""

from pathlib import Path

import duckdb

DEFAULT_DB_PATH = Path("data/tpch.duckdb")
TPCH_TABLES = {
    "customer",
    "lineitem",
    "nation",
    "orders",
    "part",
    "partsupp",
    "region",
    "supplier",
}


def build_db(path: Path = DEFAULT_DB_PATH, scale: float = 0.1, overwrite: bool = False) -> Path:
    """Generate the TPC-H tables with DuckDB's tpch extension.

    scale=0.1 gives ~150k orders / ~600k lineitems (about 25 MB): big enough
    to be realistic, small enough to run in CI.
    """
    path = Path(path)
    if path.exists():
        if not overwrite:
            raise FileExistsError(f"{path} already exists (use --overwrite to rebuild it)")
        path.unlink()
    path.parent.mkdir(parents=True, exist_ok=True)

    with duckdb.connect(str(path)) as con:
        con.execute("INSTALL tpch")
        con.execute("LOAD tpch")
        con.execute(f"CALL dbgen(sf={float(scale)})")
    return path


def table_counts(path: Path = DEFAULT_DB_PATH) -> dict[str, int]:
    """Return {table_name: row_count} for every table in the database."""
    with duckdb.connect(str(path), read_only=True) as con:
        tables = [
            row[0]
            for row in con.execute(
                "SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = 'main' ORDER BY table_name"
            ).fetchall()
        ]
        return {t: con.execute(f'SELECT count(*) FROM "{t}"').fetchone()[0] for t in tables}
