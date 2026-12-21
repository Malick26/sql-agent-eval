# sql-agent-eval

> An AI agent that answers business questions about a database by calling SQL tools — and a test bench that proves how often it is right, how much it costs and how fast it is.

**Status:** Step 6 / 16 done — the agent answers questions end to end on a laptop GPU. Test tasks come at step 7, results at step 9.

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
- [ ] 7. 35 frozen test tasks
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
- `docs/schema.md` — tables, joins and business definitions
- `STATE_OF_THE_ART.md` — what research and industry do today
