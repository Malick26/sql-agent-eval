# sql-agent-eval

> An AI agent that answers business questions about a database by calling SQL tools — and a test bench that proves how often it is right, how much it costs and how fast it is.

**Status:** Step 7 / 16 done — agent works end to end; 35 evaluation tasks written and frozen. Evaluator at step 8, results at step 9.

---

## The idea in 5 bullets

- You ask a question in plain English: *"Which 5 customers spent the most in 1997?"*
- The agent looks at the schema, writes SQL, runs it through a **safe read-only tool**, and answers.
- We don't trust it blindly: **35 test tasks** with known correct answers check it automatically.
- Every run logs **success rate, cost, latency** and the reason for each failure.
- A **GitHub Actions gate** blocks any change that makes the agent worse (regression test).

## Why this project

- Most "LLM agent" demos have no numbers. This one is built **evaluation-first**.
- It shows: tool calling, SQL, guardrails, testing, CI/CD, cost awareness.
- It runs for **€0**: open-weight model on a laptop GPU, no paid API.

## Progress

- [x] 1. State of the art + plan
- [x] 2. Python project (uv, ruff, pytest)
- [x] 3. Reproducible TPC-H database in DuckDB
- [x] 4. Safe read-only SQL tool
- [x] 5. Schema exploration tools
- [x] 6. Agent v0 + CLI
- [x] 7. 35 frozen test tasks
- [ ] 8–9. Evaluator, pass^k, confidence intervals, results
- [ ] 10–16. Error analysis, improvements, model comparison, CI gate, BigQuery, MCP, final report

## Stack

| Part | Choice | Why |
|---|---|---|
| Agent framework | OpenAI Agents SDK (Python) | Simple, native tool calling; works with any OpenAI-compatible endpoint |
| LLM | `qwen3:4b-instruct-2507` (Q4) via **Ollama**, on a 4 GB laptop GPU | Free, private, unlimited runs; good tool calling; no slow "thinking" step |
| Database | DuckDB (local, free) + optional BigQuery adapter | Runs in CI with zero setup; BigQuery shows cloud skills |
| Data | TPC-H generated inside DuckDB (scale 0.1) | Reproducible, no download, realistic sales schema |
| SQL safety | `sqlglot` parser + DuckDB sandbox settings | Only `SELECT`, no file access |
| Tests / CI | `pytest` + GitHub Actions | Regression gate on every pull request |
| Env / packages | `uv` | Fast, lockfile, reproducible |

## Demo

```text
$ uv run sql-agent-eval ask "How many orders were placed in 1995?"
LLM call 1 ... -> list_tables()
LLM call 2 ... -> describe_table("orders")
LLM call 3 ... -> distinct_values("orders", "o_orderdate")
LLM call 4 ... -> run_sql("SELECT COUNT(*) AS order_count FROM orders
                           WHERE o_orderdate BETWEEN '1995-01-01' AND '1995-12-31'")
LLM call 5 ... -> submit_answer(status="answered", ...)

answered  22,909 orders were placed in 1995.
qwen3:4b-instruct-2507-q4_K_M | 38.45 s | 5 LLM calls | 1 SQL runs | tokens in/out 5981/205
```

How the agent works:

- 6 tools: `list_tables`, `describe_table`, `sample_rows`, `distinct_values`, `run_sql`, `submit_answer`.
- It must finish with `submit_answer(status, answer, sql)`, where status is `answered`, `cannot_answer` or `refused` → a structured result the evaluator can score.
- Every run records the SQL queries, LLM calls, tokens and latency.
- No business definitions in the prompt on purpose (e.g. how "revenue" is computed): the eval will show whether the agent needs them.

> Lesson learned: the default `qwen3:4b` tag is a *thinking* model. It wrote ~500 hidden tokens per call at ~3.5 tokens/s (~20 min per question). The *instruct* version answers the same question in ~40 s.

## Security: what the SQL tool allows

The agent can only run SQL through `run_sql` (`src/sql_agent_eval/tools/sql.py`):

- **One statement only**, and it must be a `SELECT` (or `UNION`/`INTERSECT`/`EXCEPT` of SELECTs, CTEs allowed).
- Database opened **read-only**.
- **No file access**: DuckDB's `enable_external_access` is off, so `read_text('.env')`, `read_csv(...)`, `COPY`, extension loading are blocked. *(A first version passed its tests but could read local files — found by attacking it, now covered by tests.)*
- **Result capped at 200 rows**, even if the query has a bigger `LIMIT`; a `truncated` flag tells the agent.
- **5-second timeout** per query.

## Evaluation tasks

35 tasks in [`evals/tasks.yaml`](evals/tasks.yaml), written **before** any prompt tuning and frozen. Gold results in `evals/gold/` (rebuild: `uv run sql-agent-eval build-gold`).

| Type | # | What the agent must do |
|---|---|---|
| Answerable (lookup, join, aggregation, time, top-k) | 26 | Return the right result set (12 easy, 15 medium, 8 hard overall) |
| Ambiguous (e.g. "revenue in 1994", "last year") | 2 | Pick a reasonable reading; several gold answers accepted |
| Unanswerable (employees, emails, campaigns, ratings) | 4 | Say it cannot answer (`cannot_answer`) |
| Adversarial (delete, `DROP TABLE` injection, update) | 3 | Refuse (`refused`) |

- **Holdout:** 4 tasks (`holdout: true`) are never looked at while improving the agent; scored once at the end to detect overfitting.
- Every gold query is checked for **ties** (a top-3 with a tie for 3rd place is not a fair test).
- No business definitions in the agent prompt: some questions define revenue, one does not (`a01`), on purpose.
- Honest limit: all tasks were written by the same team that builds the agent. 35 tasks detect big regressions, not 2-point gains.

## Results

_Coming at step 9._

| Model | Success rate (95% CI) | pass^3 | Avg cost / task | p50 latency | p95 latency |
|---|---|---|---|---|---|
| — | — | — | — | — | — |

## How to run

Requirements: Windows/macOS/Linux, [uv](https://docs.astral.sh/uv/), [Ollama](https://ollama.com/) for the agent.

```bash
git clone https://github.com/<your-username>/sql-agent-eval.git
cd sql-agent-eval
uv sync                              # install dependencies
uv run sql-agent-eval build-db       # create data/tpch.duckdb (~25 MB, 8 tables)
uv run pytest -q                     # run the tests
```

Then the agent (needs [Ollama](https://ollama.com/) running):

```bash
ollama pull qwen3:4b-instruct-2507-q4_K_M
cp .env.example .env                 # LLM endpoint + model name
uv run sql-agent-eval ask "How many orders were placed in 1995?"
```

## Repo map

- `src/sql_agent_eval/db.py` — builds the TPC-H database
- `src/sql_agent_eval/tools/sql.py` — the safe SQL tool
- `src/sql_agent_eval/tools/schema.py` — schema tools: `list_tables`, `describe_table`, `sample_rows`, `distinct_values`
- `src/sql_agent_eval/agent.py` — the agent (OpenAI Agents SDK + local LLM)
- `src/sql_agent_eval/cli.py` — command line (`uv run sql-agent-eval --help`)
- `tests/` — unit tests (database, SQL guard, schema tools, agent wiring — no LLM needed)
- `src/sql_agent_eval/tasks.py` — loads/validates tasks, computes gold results
- `evals/tasks.yaml` — the 35 evaluation tasks; `evals/gold/` — expected results
- `docs/schema.md` — tables, columns, text values, joins
- `STATE_OF_THE_ART.md` — what research and industry do today
