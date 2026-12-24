"""CI regression gate (step 13): run a few frozen tasks once, fail if the pass rate drops.

The gate config lives in evals/gate.yaml. It is a smoke test, not a benchmark:
5 tasks x 1 run cannot measure 97% vs 95%, but it does catch a broken prompt,
a broken tool or a broken parser before it is merged.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import yaml

GATE_PATH = Path("evals/gate.yaml")


@dataclass
class GateConfig:
    tasks: list[str]
    baseline_pass_rate: float  # measured locally with the frozen agent
    max_drop: float  # how far below the baseline the CI run may fall

    @property
    def threshold(self) -> float:
        return round(self.baseline_pass_rate - self.max_drop, 4)


def load_gate_config(path: Path = GATE_PATH) -> GateConfig:
    data = yaml.safe_load(Path(path).read_text(encoding="utf-8"))
    config = GateConfig(
        tasks=list(data["tasks"]),
        baseline_pass_rate=float(data["baseline_pass_rate"]),
        max_drop=float(data["max_drop"]),
    )
    if not config.tasks:
        raise ValueError("gate.yaml: no tasks")
    if not 0 <= config.threshold <= 1:
        raise ValueError("gate.yaml: baseline_pass_rate - max_drop must be between 0 and 1")
    return config


def gate_verdict(records: list[dict], config: GateConfig) -> tuple[bool, float]:
    """(passed?, pass rate) for one gate run."""
    if not records:
        return False, 0.0
    rate = sum(bool(r["passed"]) for r in records) / len(records)
    return rate >= config.threshold, round(rate, 4)


def markdown_report(records: list[dict], config: GateConfig, ok: bool, rate: float) -> str:
    """Short report, also written to the GitHub Actions job summary."""
    lines = [
        f"## Eval gate: {'PASSED' if ok else 'FAILED'}",
        "",
        f"pass rate **{rate:.0%}** (threshold {config.threshold:.0%} = baseline "
        f"{config.baseline_pass_rate:.0%} - {config.max_drop:.0%})",
        "",
        "| Task | Result | Reason | Status | Time |",
        "|---|---|---|---|---|",
    ]
    for r in records:
        mark = "PASS" if r["passed"] else "FAIL"
        lines.append(
            f"| {r['task_id']} | {mark} | {r['reason']} | {r['status']} | {r['latency_s']:.0f} s |"
        )
    return "\n".join(lines) + "\n"
