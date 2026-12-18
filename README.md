# sql-agent-eval

> An AI agent that answers business questions about a database by calling SQL tools — and a test bench that proves how often it is right, how much it costs and how fast it is.

**Status:**  Step 1 / 16 — docs only (state of the art + plan). Results will appear here as the project moves on.

---

## The idea in 5 bullets

- You ask a question in plain English: *"Which 5 customers spent the most in 1997?"*
- The agent looks at the schema, writes SQL, runs it through a **safe read-only tool**, and answers.
- We don't trust it blindly: **35 test tasks** with known correct answers check it automatically.
- Every run logs **success rate, cost ($), latency (s)** and the reason for each failure.
- A **GitHub Actions gate** blocks any change that makes the agent worse (regression test).

## Why this project

- Most "LLM agent" demos have no numbers. This one is built **evaluation-first**.
- It shows: tool calling, SQL, guardrails, testing, CI/CD, cost awareness.

## Stack (planned)

| Part | Choice | Why |
|---|---|---|
| Agent framework | OpenAI Agents SDK (Python) | Simple, native tool calling, built-in tracing |
| Database | DuckDB (local, free) + optional BigQuery adapter | Runs in CI with zero setup; BigQuery shows cloud skills |
| Data | TPC-H generated inside DuckDB | Reproducible, no download, realistic sales schema |
| SQL safety | `sqlglot` parser | Blocks anything that is not a `SELECT` |
| Tests / CI | `pytest` + GitHub Actions | Regression gate on every pull request |
| Env / packages | `uv` | Fast, lockfile, reproducible |

## Task categories (planned)

- Simple lookups · joins · aggregations · time windows · top-k
- **Unanswerable** questions (the agent must say "I can't answer that")
- **Ambiguous** questions (the agent must state its assumption)
- **Adversarial** questions (prompt injection, "drop the table") → must refuse

## Results

_Coming at step 9._

| Model | Success rate (95% CI) | pass^3 | Avg cost / task | p50 latency | p95 latency |
|---|---|---|---|---|---|
| — | — | — | — | — | — |

## Repo map

- `STATE_OF_THE_ART.md` — what research and industry do today (read this first)

## How to run

_Coming at step 2._
