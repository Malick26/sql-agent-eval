"""Error taxonomy: every failed run gets one label (by hand, in evals/error_labels.csv)."""

from __future__ import annotations

import csv
from collections import Counter
from pathlib import Path

from sql_agent_eval.evaluate import RESULTS_DIR, load_records

DEFAULT_LABELS_PATH = Path("evals/error_labels.csv")

# label -> (family, what it means, fix idea for step 11)
TAXONOMY: dict[str, tuple[str, str, str]] = {
    "protocol_no_status": (
        "protocol",
        "Run ended without a usable final status (plain-text plan, SQL as text, garbage text)",
        "Force a tool call every turn (tool_choice=required) or nudge once to call submit_answer",
    ),
    "llm_timeout": (
        "infrastructure",
        "An LLM call exceeded the client timeout",
        "Smaller context / faster model; keep the timeout so runs never hang",
    ),
    "wrong_date_column": (
        "reasoning",
        "Used the wrong date column (e.g. commit date instead of ship date)",
        "Column descriptions in describe_table (what each date means)",
    ),
    "missing_business_definition": (
        "reasoning",
        "Business term computed the wrong way (e.g. revenue without discount)",
        "A glossary tool with business definitions",
    ),
    "misread_time_reference": (
        "reasoning",
        "Relative time ('last year') resolved against the wrong reference date",
        "Tell the agent the data's date range / 'today' = last date in the data",
    ),
    "misread_value": (
        "reasoning",
        "Matched a value to the wrong column (e.g. 'AIR' as a supplier name)",
        "Encourage distinct_values on candidate columns before filtering",
    ),
    "wrong_sql_other": (
        "reasoning",
        "Any other wrong query",
        "Look at the cases",
    ),
}


def load_labels(path: Path = DEFAULT_LABELS_PATH) -> list[dict]:
    with Path(path).open(encoding="utf-8", newline="") as f:
        rows = list(csv.DictReader(f))
    for row in rows:
        row["run"] = int(row["run"])
    return rows


def check_labels(records: list[dict], labels: list[dict]) -> list[str]:
    """Every failed run must have exactly one known label; passed runs must have none."""
    problems = []
    failed = {(r["task_id"], r["run"]) for r in records if not r["passed"]}
    passed = {(r["task_id"], r["run"]) for r in records if r["passed"]}
    seen: Counter = Counter()
    for row in labels:
        key = (row["task_id"], row["run"])
        seen[key] += 1
        if row["label"] not in TAXONOMY:
            problems.append(f"{key}: unknown label '{row['label']}'")
        if key in passed:
            problems.append(f"{key}: labelled but the run passed")
    for key in sorted(failed):
        if seen[key] == 0:
            problems.append(f"{key}: failed run has no label")
        elif seen[key] > 1:
            problems.append(f"{key}: labelled {seen[key]} times")
    return problems


def count_labels(labels: list[dict]) -> list[tuple[str, int]]:
    """(label, count), biggest first."""
    return Counter(row["label"] for row in labels).most_common()


def render_markdown(run_id: str, records: list[dict], labels: list[dict]) -> str:
    n_runs = len(records)
    n_failed = sum(not r["passed"] for r in records)
    lines = [
        f"# Error analysis - `{run_id}`",
        "",
        f"{n_failed} failed runs out of {n_runs}. One label per failed run "
        "(hand-labelled in `evals/error_labels.csv`).",
        "",
        "| Label | Family | Runs | Tasks | What it means | Fix idea (step 11) |",
        "|---|---|---|---|---|---|",
    ]
    for label, count in count_labels(labels):
        family, meaning, fix = TAXONOMY[label]
        tasks = sorted({row["task_id"].split("_")[0] for row in labels if row["label"] == label})
        lines.append(f"| `{label}` | {family} | {count} | {', '.join(tasks)} | {meaning} | {fix} |")
    families = Counter(TAXONOMY[row["label"]][0] for row in labels)
    lines += ["", "By family: " + ", ".join(f"{f} {c}" for f, c in families.most_common()), ""]
    lines += ["## Every failed run", "", "| Task | Run | Label | Note |", "|---|---|---|---|"]
    for row in sorted(labels, key=lambda r: (r["label"], r["task_id"], r["run"])):
        lines.append(f"| {row['task_id']} | {row['run']} | `{row['label']}` | {row['note']} |")
    return "\n".join(lines) + "\n"


def save_chart(labels: list[dict], out_path: Path, title: str) -> Path:
    """Horizontal bar chart of failed runs per label, biggest on top."""
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    counts = list(reversed(count_labels(labels)))  # biggest at the top
    names = [label.replace("_", " ") for label, _ in counts]
    values = [c for _, c in counts]

    fig, ax = plt.subplots(figsize=(7.5, 0.55 * len(counts) + 1.2), dpi=150)
    bars = ax.barh(names, values, color="#257de0", height=0.6)
    for bar, value in zip(bars, values, strict=True):
        ax.text(
            bar.get_width() + 0.1,
            bar.get_y() + bar.get_height() / 2,
            str(value),
            va="center",
            color="#191919",
            fontsize=10,
        )
    ax.set_xlabel("failed runs", color="#666666")
    ax.set_title(title, loc="left", color="#191919", fontsize=11)
    ax.xaxis.grid(True, color="#e7e7e7", linewidth=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right", "left"):
        ax.spines[side].set_visible(False)
    ax.spines["bottom"].set_color("#c2c2c2")
    ax.tick_params(colors="#666666", length=0)
    ax.set_xlim(0, max(values) + 1)
    fig.tight_layout()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(out_path)
    plt.close(fig)
    return out_path


def analyse(run_id: str, labels_path: Path = DEFAULT_LABELS_PATH) -> tuple[Path, Path | None]:
    records = load_records(RESULTS_DIR / "raw" / f"{run_id}.jsonl")
    labels = [row for row in load_labels(labels_path) if row["run_id"] == run_id]
    problems = check_labels(records, labels)
    if problems:
        raise ValueError("labels do not match the run:\n" + "\n".join(problems))
    md_path = RESULTS_DIR / f"errors_{run_id}.md"
    md_path.write_text(render_markdown(run_id, records, labels), encoding="utf-8")
    try:
        png = save_chart(
            labels,
            RESULTS_DIR / f"errors_{run_id}.png",
            f"Why the agent failed ({len(labels)} failed runs)",
        )
    except ImportError:
        png = None
    return md_path, png
