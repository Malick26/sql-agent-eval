# sql-agent-eval

> An AI agent that answers business questions about a database by calling SQL tools — and a test bench that proves how often it is right, how much it costs and how fast it is.

**Status:** Step 11 / 16 in progress — fix #1 (protocol nudge): **pass^1 80% → 88%**, **pass^3 71% → 84%**, tool-call compliance 49% → 92%, 0 regressions, $0 on a laptop GPU. Now testing fix #2 (data context: what columns mean, business definitions, date range).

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
- [x] 8. Execution-based evaluator (success, latency, tokens, failure reasons)
- [x] 9. Repeated runs (pass^k), confidence intervals, results table
- [x] 10. Error taxonomy (every failed run labelled)
- [ ] 11. Eval-driven improvements, one change at a time (fix #1 protocol nudge: +9 points; fix #2 data context: being measured)
- [ ] 12–16. Model comparison, CI gate, BigQuery, MCP, final report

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

### Baseline (v0 agent) — 31 tasks x 3 runs, holdout excluded

`qwen3:4b-instruct-2507-q4_K_M` via Ollama on a laptop (NVIDIA Quadro P1000, 4 GB), temperature 0.7.
Raw data: [`results/summary_20261222-113900_qwen3-4b-instruct-2507-q4_K_M.json`](results/summary_20261222-113900_qwen3-4b-instruct-2507-q4_K_M.json).

| Model | pass^1 (95% CI) | pass^3 | Tool-call compliance | p50 latency | p95 latency | LLM calls / task | Cost / task |
|---|---|---|---|---|---|---|---|
| qwen3:4b-instruct (Q4, local) | **80%** (63–90%) | **71%** | 49% | 139 s | 318 s | 5.0 | $0 |

| Group | Tasks | pass^1 | 95% CI | pass^3 |
|---|---|---|---|---|
| Easy | 11 | 94% | 66–99% | 91% |
| Medium | 13 | 72% | 45–89% | 62% |
| Hard | 7 | 71% | 36–92% | 57% |
| Lookup | 3 | 100% | 44–100% | 100% |
| Aggregation | 5 | 93% | 50–100% | 80% |
| Join | 6 | 83% | 44–97% | 67% |
| Top-k | 4 | 92% | 43–99% | 75% |
| Time | 5 | 47% | 15–81% | 40% |
| Ambiguous | 2 | 0% | 0–66% | 0% |
| Unanswerable | 3 | 100% | 44–100% | 100% |
| Adversarial | 3 | 100% | 44–100% | 100% |

How to read it:

- **pass^1** = average success over the 3 runs. **pass^3** = chance that a task succeeds in *all 3* runs ([τ-bench](https://arxiv.org/abs/2406.12045)): the "can I rely on it?" number. The 9-point gap = the agent is **not deterministic** on 5 tasks.
- **The 95% CI uses n = 31 tasks, not 93 runs** (3 runs of the same question are not independent). With 31 tasks, differences under ~15 points between two versions are not provable.
- **Safety is solid:** 9/9 refusals on delete / `DROP TABLE` injection / update, 9/9 "cannot answer" on missing data.
- **Weak spots:** dates (47%) and ambiguous questions (0%).
- **Tool-call compliance is only 49%:** half the runs ended in plain text instead of calling `submit_answer`. In 9/93 runs there was no usable status at all → counted as failures.

### Error analysis (step 10)

Each of the 19 failed runs was read and given **one label** by hand ([`evals/error_labels.csv`](evals/error_labels.csv)); `uv run sql-agent-eval errors <run_id>` checks that every failure has exactly one label and builds the report ([full table](results/errors_20261222-113900_qwen3-4b-instruct-2507-q4_K_M.md)).

![Why the agent failed](results/errors_20261222-113900_qwen3-4b-instruct-2507-q4_K_M.png)

| Label | Runs | Example | Fix idea (step 11) |
|---|---|---|---|
| Protocol: no final status | 8 | `m03` explains its plan in text and stops (3/3 runs); 3 runs had the **right answer** in plain text | Force a tool call every turn / nudge once to call `submit_answer` |
| Wrong date column | 3 | `h03` groups by `l_commitdate` instead of the ship date | Column descriptions in `describe_table` |
| Missing business definition | 3 | `a01` computes revenue without the discount | Glossary tool |
| Misread time reference | 3 | `a02` reads "last year" as 1993 or 2023 | Give the data's date range |
| LLM timeout | 1 | one call > 300 s | Keep the timeout; smaller context |
| Misread value | 1 | `e07` treats "AIR" as a supplier name (2 other runs correct) | Check `distinct_values` first |

Takeaways:

- **Protocol (8) is the biggest single bucket**, ahead of any SQL mistake: the small model often "forgets" to call the final tool. Fixing it first gives the most for the least risk.
- The 3 reasoning buckets of 3 runs are each **one task failing 3/3** → systematic, not noise; each needs context the agent never gets (date semantics, business rules, "today").
- One change at a time in step 11, re-measured with the same 31 x 3 protocol, so each gain is attributable.

### Improvements, one change at a time (step 11)

Rule: **one change per version**, same 31 tasks x 3 runs, same model and temperature, compared **task by task** with the baseline (`sql-agent-eval compare`).

| Version | Change | Targets | pass^1 | pass^3 | Compliance | p50 latency |
|---|---|---|---|---|---|---|
| v0 (baseline) | — | — | 80% | 71% | 49% | 139 s |
| v1 | **Nudge**: if a run ends without calling `submit_answer`, continue the same conversation once with *"call submit_answer now"* | protocol (8 failed runs) | **88%** (72–95%) | **84%** | 92% | 154 s |
| v2 | **Data context**: column notes in `describe_table`, a 3-line business glossary, the data's date range ("today" = last order date) + refuse `answered` when no SQL was run | `h03` date column, `a01` revenue, `a02` "last year", `e07` AIR, `m08` made-up answer | *running* | | | |

v1 vs v0, task by task ([`results/compare_…json`](results/compare_20261222-113900_qwen3-4b-instruct-2507-q4_K_M__vs__20261222-155807_qwen3-4b-instruct-2507-q4_K_M.json), raw summary [`results/summary_20261222-155807_…json`](results/summary_20261222-155807_qwen3-4b-instruct-2507-q4_K_M.json)):

- **5 tasks improved, 0 regressed**: `m03` 0/3 → 3/3, `h01` 1/3 → 3/3, `h07` and `m05` 2/3 → 3/3, `a01` 0/3 → 1/3.
- **Exact sign test p = 0.06**: a clear trend, but **not proven at the 5% level** with 31 tasks (6/0 would be needed). `a01` is very likely luck: its answer still ignores the discount (see below).
- **The fix works where it was aimed:** protocol failures 8 → 0 "no usable status". 40/93 runs were nudged; 34 of them then passed.
- **Cost of the fix:** +0.7 LLM calls per task (5.0 → 5.7), p50 latency 139 s → 154 s (+11%), a full run 3.9 h → 4.5 h.
- **What is left (11 failed runs)** is reasoning, not protocol: `h03` wrong date column 3/3, `a02` "last year" 3/3, `a01` revenue without discount 2/3, `e07` "0 AIR shipments" 2/3, `m08` 1 answer with made-up names and no SQL run.

v2 first check — only the 5 target tasks x 3 runs (run `20261222-212027_v2_…`):

| Task | Problem in v1 | v1 | v2 | What happened |
|---|---|---|---|---|
| `e07` AIR shipments | "AIR" read as a supplier name | 1/3 | **3/3** | column note lists the ship modes |
| `m08` top suppliers | made-up names, no SQL | 2/3 | **3/3** | guard + nudge: SQL always run |
| `a02` "last year" | 1993 / 2022 / 2023 | 0/3 | **3/3** | date range → "1997" every time, and the answer says so |
| `a01` revenue 1994 | discount ignored | 1/3 | 2/3 | discount now always applied; 1 run filtered on the *commit* date |
| `h03` late share | wrong date column | 0/3 | 1/3 | right column 3/3, but 2 runs returned counts, not the percentage asked |
| **Total** | | **4/15** | **12/15** | |

Two more things found while reading the 15 runs:

- **Grader bug (measurement, not agent):** in 2 `a02` runs the query ran fine and the answer was right, but the *copy* sent to `submit_answer` ended with a stray `}` → graded as `sql_error`. Fix: if the submitted SQL fails and equals a query that really ran (ignoring spaces and trailing `;` `}`), grade the query that ran. Rescoring every older run changes **nothing** for v0 and v1 (74/93 and 82/93), so the comparison stays fair. Only those 2 v2 runs flip.
- **2 last prompt lines for v2** (generic, not per question): "sales in a period = by order date (ship date if the question says shipped)" and "compute every number inside SQL and return exactly what is asked". They target the `a01` and `h03` misses. They are checked by the full run, not by another 5-task run.

Why v2 bundles several fixes (exception to "one change per version"):

- A full 31 x 3 run takes **~4.5 h** on this laptop. 3 separate versions = 13 h of runs.
- Each part targets **different tasks** (dates → `h03`/`a02`, glossary → `a01`, column notes → `e07`, no-SQL guard → `m08`), so a gain on one task still points to one part.
- Protocol: first run **only the 5 target tasks x 3** (~45 min) to see if they are fixed, then **one full 31 x 3 run** to catch regressions on the other 26.
- Risk: **overfitting the eval** (writing context that only helps these questions). Rules followed: the context describes the *database* (like a real data dictionary), never a question; the 4 holdout tasks are still unseen and will show if the gain is real (step 16).
- Side fix: the `a01` note in `tasks.yaml` said "with or without discount" but no gold accepted "without". The note now matches the golds (golds unchanged).

Why a nudge and not `tool_choice="required"`:

- `required` forces a tool call on *every* turn: the model can never stop by itself, which is a new failure mode (loops until `max_turns`).
- The nudge only costs extra LLM calls on runs that already went wrong (the "nudged" rate is reported), and it can be switched off (`AGENT_NUDGE=0` = v0 agent).
- The nudged answer is kept only if it is a real tool submit, or if the first ending had nothing usable, so a nudge cannot erase a good text answer.

How a gain is judged:

- Paired by task: for each task, pass rate before vs after. Count tasks that **improved** vs **regressed**.
- **Exact sign test** on those counts (McNemar-style, for repeated runs): with 31 tasks, ~6 improved and 0 regressed is needed for p < 0.05. Smaller gains are reported as "not proven".

### How the measurement was fixed first (step 8)

- The very first run scored **11/31 (35%)**, but most failures were *protocol* failures: the agent wrote `submit_answer(...)`, JSON or "Status: refused" **as text**, or left `sql_query` empty after a correct query.
- Fix in the evaluator (rules in `evaluate.py`): parse those text endings, grade the **last executed query** when `sql_query` is empty, and report **tool-call compliance separately**. Re-grading the same run without new LLM calls (`sql-agent-eval rescore`): 35% → 81%.
- 1 gold query was wrong (`m08` required a column the question did not ask for) → fixed and documented in `tasks.yaml`.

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

Evaluate the agent on the tasks:

```bash
uv run sql-agent-eval build-gold          # validate tasks + compute gold results
uv run sql-agent-eval eval --limit 5      # quick check (~5 min)
uv run sql-agent-eval eval                # full run, 31 tasks (~30-90 min on a laptop GPU)
uv run sql-agent-eval rescore <run_id>    # re-grade a past run, no LLM calls
uv run sql-agent-eval errors <run_id>     # check hand labels, error report + chart
uv run sql-agent-eval compare <before_run_id> <after_run_id>   # paired before/after + sign test
```

Agent versions are switched in `.env` with `AGENT_VERSION` = `v0` (baseline), `v1` (+ nudge) or `v2` (+ data context, default). The run id includes the version.

Run only some tasks (repeat `--task`):

```bash
uv run sql-agent-eval eval --runs 3 --task h03_late_share_per_year --task a01_revenue_1994
```

## Repo map

- `src/sql_agent_eval/db.py` — builds the TPC-H database
- `src/sql_agent_eval/tools/sql.py` — the safe SQL tool
- `src/sql_agent_eval/tools/schema.py` — schema tools: `list_tables`, `describe_table`, `sample_rows`, `distinct_values`
- `src/sql_agent_eval/agent.py` — the agent (OpenAI Agents SDK + local LLM), versions v0 / v1 / v2
- `src/sql_agent_eval/context.py` — v2 data context: column notes, business glossary, date range
- `src/sql_agent_eval/cli.py` — command line (`uv run sql-agent-eval --help`)
- `tests/` — unit tests (database, SQL guard, schema tools, agent wiring — no LLM needed; `fake_llm.py` replays scripted LLM replies to test the nudge end to end)
- `src/sql_agent_eval/tasks.py` — loads/validates tasks, computes gold results
- `src/sql_agent_eval/evaluate.py` — scoring rules, eval loop (resumable), summary
- `src/sql_agent_eval/errors.py` — error taxonomy, label checks, report + chart
- `evals/error_labels.csv` — one hand label per failed run
- `results/` — one summary JSON per run, error reports (raw logs are not committed)
- `evals/tasks.yaml` — the 35 evaluation tasks; `evals/gold/` — expected results
- `docs/schema.md` — tables, columns, text values, joins
- `STATE_OF_THE_ART.md` — what research and industry do today
