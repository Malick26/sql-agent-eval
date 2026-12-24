"""Step 12: compare models (accuracy vs speed) from raw eval files. No LLM calls.

Usage:
    uv run python scripts/compare_models.py RUN_ID [RUN_ID ...]

Only COMPLETE passes over the tasks are used (a run interrupted halfway through
pass 3 counts with passes 1-2). Writes results/models.md and results/models.png.
"""

from __future__ import annotations

import sys
from pathlib import Path

from sql_agent_eval.evaluate import RESULTS_DIR, load_records, summarize


def complete_passes(records: list[dict]) -> list[dict]:
    tasks = {r["task_id"] for r in records}
    done = [k for k in sorted({r["run"] for r in records})
            if {r["task_id"] for r in records if r["run"] == k} == tasks]
    return [r for r in records if r["run"] in done]


def model_row(run_id: str) -> dict:
    records = complete_passes(
        [r for r in load_records(RESULTS_DIR / "raw" / f"{run_id}.jsonl") if not r.get("holdout")]
    )
    summary = summarize(records)
    rel = summary["reliability"]
    timeouts = sum(r["status"] == "error" and "Timeout" in r["answer"] for r in records)
    finished = [r for r in records if r["status"] != "error"]
    return {
        "model": records[0]["model"],
        "runs_per_task": rel["runs_per_task"],
        "pass1": rel["pass^1"],
        "ci": rel["pass^1_ci95"],
        "passk": rel.get(f"pass^{rel['runs_per_task']}"),
        "timeout_share": timeouts / len(records),
        "pass_if_finished": sum(r["passed"] for r in finished) / len(finished) if finished else 0,
        "p50": summary["latency_s"]["p50"],
        "hours": sum(r["latency_s"] for r in records) / 3600,
    }


def to_markdown(rows: list[dict]) -> str:
    lines = [
        "| Model | Runs / task | pass^1 (95% CI) | pass^k | Timed out | Correct when it finished "
        "| p50 / question | Eval time |",
        "|---|---|---|---|---|---|---|---|",
    ]
    for r in rows:
        lines.append(
            f"| {r['model']} | {r['runs_per_task']} | {r['pass1']:.0%} "
            f"({r['ci'][0]:.0%}–{r['ci'][1]:.0%}) | {r['passk']:.0%} | {r['timeout_share']:.0%} "
            f"| {r['pass_if_finished']:.0%} | {r['p50']:.0f} s | {r['hours']:.1f} h |"
        )
    return "\n".join(lines) + "\n"


def save_chart(rows: list[dict], path: Path) -> None:
    import matplotlib

    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    ink, muted, color = "#1f1f1f", "#6b6b6b", "#257de0"
    fig, ax = plt.subplots(figsize=(7, 4.2), dpi=150)
    for r in rows:
        low, high = r["ci"]
        ax.plot([r["p50"]] * 2, [low * 100, high * 100], color=color, lw=2, alpha=0.35,
                solid_capstyle="round")
        ax.scatter(r["p50"], r["pass1"] * 100, s=70, color=color, zorder=3,
                   edgecolors="white", linewidths=2)
        runs = "" if r["runs_per_task"] == 3 else f" ({r['runs_per_task']} runs/task)"
        ax.annotate(f"{r['model']}{runs}\n{r['pass1']:.0%}, {r['timeout_share']:.0%} timed out",
                    (r["p50"], r["pass1"] * 100), xytext=(10, -4), textcoords="offset points",
                    fontsize=8.5, color=ink, va="center")
    ax.set_xlabel("Median time per question (s) — lower is better", color=muted, fontsize=9)
    ax.set_ylabel("pass^1 (%) — higher is better", color=muted, fontsize=9)
    ax.set_ylim(0, 105)
    ax.set_xlim(0, max(r["p50"] for r in rows) * 1.6)
    ax.grid(axis="y", color="#e6e6e6", lw=0.8)
    ax.set_axisbelow(True)
    for side in ("top", "right"):
        ax.spines[side].set_visible(False)
    for side in ("left", "bottom"):
        ax.spines[side].set_color("#cccccc")
    ax.tick_params(colors=muted, labelsize=8)
    ax.set_title("Accuracy vs speed on a 4 GB laptop GPU (agent v2, 31 tasks; bars = 95% CI)",
                 fontsize=10, color=ink, loc="left")
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def main(run_ids: list[str]) -> None:
    rows = [model_row(run_id) for run_id in run_ids]
    md = to_markdown(rows)
    (RESULTS_DIR / "models.md").write_text(md, encoding="utf-8")
    save_chart(rows, RESULTS_DIR / "models.png")
    print(md)
    print(f"Saved {RESULTS_DIR / 'models.md'} and {RESULTS_DIR / 'models.png'}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
