"""Command-line interface: `uv run sql-agent-eval --help`."""

from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from sql_agent_eval.db import DEFAULT_DB_PATH, build_db, table_counts

app = typer.Typer(help="Tool-calling SQL agent + evaluation bench.", no_args_is_help=True)
console = Console()


@app.callback()
def _root() -> None:
    """Keep sub-commands (build-db, ask, ...) even while there is only one."""


@app.command("build-db")
def build_db_cmd(
    path: Annotated[Path, typer.Option(help="Where to write the DuckDB file.")] = DEFAULT_DB_PATH,
    scale: Annotated[float, typer.Option(help="TPC-H scale factor (0.1 = ~25 MB).")] = 0.1,
    overwrite: Annotated[bool, typer.Option(help="Rebuild if the file already exists.")] = False,
) -> None:
    """Generate the TPC-H database used by the agent."""
    out = build_db(path, scale=scale, overwrite=overwrite)
    table = Table(title=f"{out} (scale {scale})")
    table.add_column("table")
    table.add_column("rows", justify="right")
    for name, rows in table_counts(out).items():
        table.add_row(name, f"{rows:,}")
    console.print(table)
