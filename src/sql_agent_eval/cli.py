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


@app.command("ask")
def ask_cmd(
    question: Annotated[str, typer.Argument(help="Question in plain English.")],
    model: Annotated[str | None, typer.Option(help="Override AGENT_MODEL from .env.")] = None,
    db: Annotated[Path, typer.Option(help="DuckDB file to query.")] = DEFAULT_DB_PATH,
    quiet: Annotated[bool, typer.Option(help="Hide the live LLM/tool calls.")] = False,
) -> None:
    """Ask the agent a question about the database."""
    from sql_agent_eval.agent import ask  # imported here so build-db works without an LLM

    if not db.exists():
        console.print(f"[red]{db} not found. Run: uv run sql-agent-eval build-db[/red]")
        raise typer.Exit(1)

    if quiet:
        with console.status(f"Thinking with {model or 'the model from .env'}..."):
            result = ask(question, db_path=db, model_name=model)
    else:
        result = ask(
            question,
            db_path=db,
            model_name=model,
            on_event=lambda line: console.print(line, style="dim", markup=False),
        )

    color = {"answered": "green", "cannot_answer": "yellow", "refused": "yellow"}.get(
        result.status, "red"
    )
    console.print(f"\n[bold {color}]{result.status}[/bold {color}]  {result.answer}")
    if result.sql:
        console.print(f"\n[dim]SQL:[/dim] {result.sql}")
    console.print(
        f"\n[dim]{result.model} | {result.latency_s} s | {result.requests} LLM calls | "
        f"{len(result.queries)} SQL runs | tokens in/out {result.input_tokens}/"
        f"{result.output_tokens}[/dim]"
    )


@app.command("build-gold")
def build_gold_cmd(
    tasks_file: Annotated[Path, typer.Option(help="YAML file with the tasks.")] = Path(
        "evals/tasks.yaml"
    ),
    db: Annotated[Path, typer.Option(help="DuckDB file.")] = DEFAULT_DB_PATH,
) -> None:
    """Validate the tasks and save the gold result of every gold query to evals/gold/."""
    from collections import Counter

    from sql_agent_eval.tasks import build_gold, load_tasks

    tasks = load_tasks(tasks_file)
    summary = build_gold(tasks, db_path=db)

    console.print(f"[green]{len(tasks)} tasks valid, {len(summary)} gold results saved.[/green]")
    for key in ["category", "difficulty", "expected"]:
        counts = Counter(getattr(t, key) for t in tasks)
        console.print(f"{key}: " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    console.print(f"holdout: {sum(t.holdout for t in tasks)}")
    empty = [task_id for task_id, n in summary.items() if n == 0]
    if empty:
        console.print(f"[yellow]Gold queries with 0 rows (check them): {empty}[/yellow]")
