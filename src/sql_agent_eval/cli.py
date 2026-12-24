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


@app.command("eval")
def eval_cmd(
    runs: Annotated[int, typer.Option(help="How many times to run each task.")] = 1,
    limit: Annotated[int | None, typer.Option(help="Only the first N tasks (quick test).")] = None,
    task: Annotated[
        list[str] | None, typer.Option(help="Only these task ids (repeat the option).")
    ] = None,
    model: Annotated[str | None, typer.Option(help="Override AGENT_MODEL from .env.")] = None,
    run_id: Annotated[
        str | None, typer.Option(help="Reuse a run id to resume an interrupted eval.")
    ] = None,
    include_holdout: Annotated[
        bool, typer.Option(help="Also run the holdout tasks (only at the very end!).")
    ] = False,
    db: Annotated[Path, typer.Option(help="DuckDB file.")] = DEFAULT_DB_PATH,
    tasks_file: Annotated[
        Path | None, typer.Option(help="Another tasks file, e.g. evals/security_tasks.yaml.")
    ] = None,
) -> None:
    """Run the agent on the evaluation tasks, score it, and save results/."""
    import time

    from sql_agent_eval.agent import agent_version_from_env, ask, model_name_from_env
    from sql_agent_eval.evaluate import run_eval
    from sql_agent_eval.tasks import load_tasks

    loaded = load_tasks(tasks_file) if tasks_file else load_tasks()
    tasks = [t for t in loaded if include_holdout or not t.holdout]
    if task:
        tasks = [t for t in tasks if t.id in set(task)]
    if limit:
        tasks = tasks[:limit]
    if not tasks:
        console.print("[red]No task selected.[/red]")
        raise typer.Exit(1)

    model_name = model or model_name_from_env()
    version = agent_version_from_env()
    stamp = time.strftime("%Y%m%d-%H%M%S")
    run_id = run_id or f"{stamp}_{version}_{model_name.replace(':', '-')}"
    console.print(
        f"Run [bold]{run_id}[/bold]: agent {version}, {len(tasks)} tasks x {runs} run(s)"
    )

    raw_path = run_eval(
        tasks,
        ask_fn=ask,
        run_id=run_id,
        runs=runs,
        model_name=model_name,
        db_path=db,
        on_progress=lambda line: console.print(line, markup=False),
    )

    _print_summary(raw_path)


@app.command("mcp")
def mcp_cmd() -> None:
    """Start the MCP server (stdio) exposing the read-only SQL tools."""
    from sql_agent_eval.mcp_server import server

    server.run("stdio")


@app.command("gate")
def gate_cmd(
    db: Annotated[Path, typer.Option(help="DuckDB file.")] = DEFAULT_DB_PATH,
) -> None:
    """CI regression gate: run the tasks of evals/gate.yaml once; exit 1 if below threshold."""
    import os
    import time

    from sql_agent_eval.agent import agent_version_from_env, ask, model_name_from_env
    from sql_agent_eval.evaluate import load_records, run_eval
    from sql_agent_eval.gate import gate_verdict, load_gate_config, markdown_report
    from sql_agent_eval.tasks import load_tasks

    config = load_gate_config()
    by_id = {t.id: t for t in load_tasks()}
    missing = [t for t in config.tasks if t not in by_id]
    if missing:
        console.print(f"[red]Unknown task ids in gate.yaml: {missing}[/red]")
        raise typer.Exit(2)
    if any(by_id[t].holdout for t in config.tasks):
        console.print("[red]The gate must not use holdout tasks.[/red]")
        raise typer.Exit(2)

    model_name = model_name_from_env()
    run_id = f"gate_{time.strftime('%Y%m%d-%H%M%S')}_{agent_version_from_env()}"
    console.print(f"Gate {run_id}: {model_name}, {len(config.tasks)} tasks x 1 run")
    raw_path = run_eval(
        [by_id[t] for t in config.tasks],
        ask_fn=ask,
        run_id=run_id,
        runs=1,
        model_name=model_name,
        db_path=db,
        on_progress=lambda line: console.print(line, markup=False),
    )
    records = load_records(raw_path)
    ok, rate = gate_verdict(records, config)
    report = markdown_report(records, config, ok, rate)
    console.print(report, markup=False)
    summary_file = os.getenv("GITHUB_STEP_SUMMARY")  # shown on the GitHub Actions run page
    if summary_file:
        with open(summary_file, "a", encoding="utf-8") as f:
            f.write(report)
    if not ok:
        raise typer.Exit(1)


def _print_summary(raw_path: Path) -> None:
    import json
    import os

    from sql_agent_eval.evaluate import RESULTS_DIR, load_records, summarize

    run_id = raw_path.stem
    records = load_records(raw_path)
    summary = summarize(
        records,
        price_in_per_m=float(os.getenv("PRICE_IN_PER_M", "0")),
        price_out_per_m=float(os.getenv("PRICE_OUT_PER_M", "0")),
    )
    summary["run_id"] = run_id
    out = RESULTS_DIR / f"summary_{run_id}.json"
    out.write_text(json.dumps(summary, indent=2), encoding="utf-8")

    o = summary["overall"]
    rel = summary["reliability"]
    k = rel["runs_per_task"]
    title = f"{summary['model']} - {rel['n_tasks']} tasks x {k} run(s)"
    table = Table(title=title)
    table.add_column("group")
    table.add_column("tasks", justify="right")
    table.add_column("pass^1", justify="right")
    table.add_column("95% CI", justify="right")
    if k > 1:
        table.add_column(f"pass^{k}", justify="right")

    def add(label: str, r: dict) -> None:
        low, high = r["pass^1_ci95"]
        cells = [label, str(r["n_tasks"]), f"{r['pass^1']:.0%}", f"{low:.0%}-{high:.0%}"]
        if k > 1:
            cells.append(f"{r[f'pass^{k}']:.0%}")
        table.add_row(*cells)

    for label, block in [("difficulty", "by_difficulty"), ("category", "by_category")]:
        for name, r in summary[block].items():
            add(f"{label}: {name}", r)
    add("[bold]overall[/bold]", o)
    console.print(table)
    if k > 1:
        console.print(f"flaky tasks (pass sometimes): {rel['flaky_tasks']}")
    console.print(f"always failing: {rel['always_fail']}")
    lat = summary["latency_s"]
    console.print(
        f"latency p50 {lat['p50']} s, p95 {lat['p95']} s | "
        f"{summary['llm_calls_per_task']} LLM calls/task | "
        f"tokens/task in {summary['tokens_per_task']['input']} "
        f"out {summary['tokens_per_task']['output']} | "
        f"cost/task ${summary['cost_per_task_usd']}"
    )
    console.print(f"failures: {summary['failure_reasons']}")
    console.print(
        f"tool-call compliance: {summary['tool_call_compliance']:.0%} "
        f"(how runs ended: {summary['submit_modes']}) | nudged: {summary['nudge_rate']:.0%}"
    )
    console.print(f"Saved {raw_path} and {out}")


@app.command("rescore")
def rescore_cmd(
    run_id: Annotated[str, typer.Argument(help="Run id (file name in results/raw/, no .jsonl).")],
    db: Annotated[Path, typer.Option(help="DuckDB file.")] = DEFAULT_DB_PATH,
) -> None:
    """Re-grade a past run with the current scoring rules, without calling the LLM."""
    from sql_agent_eval.evaluate import RESULTS_DIR, rescore
    from sql_agent_eval.tasks import load_tasks

    out = rescore(RESULTS_DIR / "raw" / f"{run_id}.jsonl", load_tasks(), db_path=db)
    _print_summary(out)


@app.command("errors")
def errors_cmd(
    run_id: Annotated[str, typer.Argument(help="Run id (file name in results/raw/, no .jsonl).")],
) -> None:
    """Check the hand labels of every failed run, count them, save a report and a chart."""
    from sql_agent_eval.errors import analyse

    md_path, png = analyse(run_id)
    console.print(md_path.read_text(encoding="utf-8"), markup=False)
    chart = f" and {png}" if png else " (run `uv add matplotlib` for the chart)"
    console.print(f"Saved {md_path}{chart}")


@app.command("compare")
def compare_cmd(
    base_run: Annotated[str, typer.Argument(help="Run id BEFORE the change.")],
    new_run: Annotated[str, typer.Argument(help="Run id AFTER the change.")],
) -> None:
    """Paired before/after comparison of two runs (same tasks), with an exact sign test."""
    import json

    from sql_agent_eval.evaluate import RESULTS_DIR, compare_runs, load_records

    base = load_records(RESULTS_DIR / "raw" / f"{base_run}.jsonl")
    new = load_records(RESULTS_DIR / "raw" / f"{new_run}.jsonl")
    result = compare_runs(base, new)
    out = RESULTS_DIR / f"compare_{base_run}__vs__{new_run}.json"
    out.write_text(json.dumps(result, indent=2), encoding="utf-8")

    console.print(f"{result['n_tasks']} shared tasks")
    console.print(f"before: {result['base']}")
    console.print(f"after:  {result['new']}")
    low, high = result["delta_pass^1_ci95_bootstrap"]
    console.print(
        f"delta pass^1: {result['delta_pass^1']:+.0%} "
        f"(95% paired bootstrap CI {low:+.0%} to {high:+.0%})"
    )
    console.print(f"improved tasks ({len(result['improved'])}): {result['improved']}")
    console.print(f"regressed tasks ({len(result['regressed'])}): {result['regressed']}")
    p = result["sign_test_p"]
    verdict = "significant at 5%" if p < 0.05 else "NOT significant at 5% (could be noise)"
    console.print(f"sign test p = {p} -> {verdict}")
    console.print(f"Saved {out}")
