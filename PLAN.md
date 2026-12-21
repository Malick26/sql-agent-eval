# PLAN — sql-agent-eval

16 small steps. **Each step = 1 push.** All commands are for **Windows PowerShell**.
Code for each step is written together when we reach it — this file says *what*, *how to check*, and *what to commit*.

---

## ⚠️ DAIKI review of the brief (read before starting)

**Verdict: solid idea, fragile as written.** Main reasons:

- **"30–40 tasks + a success rate" alone is weak evidence.** One run on 35 tasks has a ±15-point margin of error. → We add **pass^3** (3 runs per task), **95% confidence intervals** and **results by category**.
- **"BigQuery" in CI is a trap.** It needs a GCP account, credentials in GitHub, and costs money per query. → Core on **DuckDB** (free, local, runs in CI). BigQuery = optional adapter at step 14, same tools, same tasks.
- **A CI gate that calls a paid LLM on every push will burn money and be flaky.** → Two layers: free deterministic unit tests (mocked LLM) on every push; a **10-task smoke eval** only on pull requests, compared to a stored baseline with a tolerance.
- **Writing tasks after tuning the agent = cheating without noticing.** → Tasks are written and frozen at step 7, **before** any prompt tuning. 5 tasks are kept as a hidden holdout.
- **Pick one framework and stop hesitating.** → **OpenAI Agents SDK**: least boilerplate, built-in tracing. (LangGraph is more control, more code. Google ADK only if you target Google Cloud jobs.)

**Pre-mortem — if this fails in 6 months, the likely cause:** the repo has an agent but **no results table** in the README. Rule: **no step after 9 is allowed before the results table exists.**

**Budget: €0. Decision: local models with Ollama** (Gemini free tier was only 20 requests/day → too small for a 35×3 eval).
- PC: 32 GB RAM, NVIDIA Quadro P1000 (4 GB VRAM). Main model `qwen3:4b` (fits in the GPU → faster); second model `qwen3:8b` (partly on CPU → slower, smarter) for the comparison at step 12.
- Endpoint (OpenAI-compatible): `http://localhost:11434/v1`, key = any text (e.g. `ollama`).
- The OpenAI Agents SDK talks to it through `AsyncOpenAI(base_url=..., api_key=...)` + `OpenAIChatCompletionsModel`; call `set_tracing_disabled(True)` (otherwise tracing tries to upload to OpenAI) and log runs locally.
- Expect ~20–90 s per task on this GPU → a full 35×3 eval = 1–2 h; run it while you do something else.
- Gemini (free, 20 requests/day) = optional final check on ~10 tasks.
- `.env` holds `LLM_BASE_URL`, `LLM_API_KEY`, `AGENT_MODEL` → switching provider = changing 3 lines.

---

## Step 0 — One-time setup of your PC (not a push)

Install (PowerShell **as normal user**):

```powershell
winget install --id Git.Git -e
winget install --id GitHub.cli -e
winget install --id astral-sh.uv -e
winget install --id Microsoft.VisualStudioCode -e
```

Close and reopen PowerShell, then:

```powershell
git --version
gh --version
uv --version
git config --global user.name "Your Name"
git config --global user.email "the-email-of-your-github-account"
git config --global init.defaultBranch main
gh auth login          # choose GitHub.com → HTTPS → login with browser
```

✅ Expected: the 3 version commands print a version; `gh auth status` says "Logged in".

💡 Your path has a space (`Smart Business`) → **always put paths in quotes**.

---

## Step 1 — Create the repo with README + state of the art + plan

Files (already prepared): `README.md`, `STATE_OF_THE_ART.md`, `PLAN.md`. Add a `.gitignore`.

```powershell
cd "C:\Users\Smart Business\Documents\Courses\GITHUB\sql-agent-eval"
git init
Invoke-WebRequest https://raw.githubusercontent.com/github/gitignore/main/Python.gitignore -OutFile .gitignore
Add-Content .gitignore "`n.env`n*.duckdb`nresults/raw/"
git add .
git commit -m "docs: add README, state of the art and build plan"
gh repo create sql-agent-eval --public --source . --push --description "Tool-calling SQL agent with a reliability, cost and latency eval bench + CI regression gate"
```

✅ Expected: `gh` prints the repo URL; README shows on GitHub.
Then on GitHub: add topics `llm-agents`, `text-to-sql`, `evaluation`, `tool-calling`, `duckdb` (About ⚙️).

---

## Step 2 — Python project skeleton

```powershell
uv init --package --name sql_agent_eval --python 3.12
uv add openai-agents duckdb sqlglot pyyaml python-dotenv rich typer
uv add --dev pytest ruff
mkdir tests
```

Create: `.env.example` (with `LLM_BASE_URL=http://localhost:11434/v1`, `LLM_API_KEY=ollama`, `AGENT_MODEL=qwen3:4b`), copy it to `.env` and put your real key in `.env` (never committed). Add a trivial test `tests/test_smoke.py`.

```powershell
uv run ruff check .
uv run pytest -q
```

✅ Expected: ruff "All checks passed", pytest `1 passed`.
Commit: `chore: python project skeleton with uv, ruff and pytest`

---

## Step 3 — The database (DuckDB + TPC-H)

Create `src/sql_agent_eval/db.py` with a `build_db(path, scale)` function that runs DuckDB's built-in `INSTALL tpch; LOAD tpch; CALL dbgen(sf=0.1);`, and a CLI command `build-db`.

```powershell
uv run sql-agent-eval build-db --scale 0.1
```

✅ Expected: a file `data/tpch.duckdb` (~25 MB), 8 tables (`customer, orders, lineitem, part, partsupp, supplier, nation, region`). A test checks the 8 tables exist.
Add `docs/schema.md` (table list + 1 line each).
Commit: `feat(db): reproducible TPC-H DuckDB database`

---

## Step 4 — Safe SQL tool (the guardrail)

`src/sql_agent_eval/tools/sql.py` → `run_sql(query)`:
- parse with `sqlglot`; reject anything that is not a single `SELECT` (or `WITH … SELECT`);
- open DuckDB in **read-only** mode;
- add `LIMIT 200` if missing; timeout;
- return rows as a small JSON/markdown table + row count, or a clear error message.

Tests (`tests/test_sql_guard.py`): `DROP TABLE`, `DELETE`, `ATTACH`, `COPY`, two statements `SELECT 1; DROP…` → all rejected; a valid SELECT → works.

✅ Expected: all guard tests pass.
Commit: `feat(tools): read-only SQL tool with sqlglot allow-list and row limit`

---

## Step 5 — Schema exploration tools

`list_tables()`, `describe_table(name)` (columns + types), `sample_rows(name, n=3)`, `distinct_values(table, column, limit=20)`.
Unit tests for each.

✅ Expected: tests pass; tools return short, LLM-friendly text.
Commit: `feat(tools): schema exploration tools`

---

## Step 6 — Agent v0 + CLI

`src/sql_agent_eval/agent.py`: an `Agent` from the OpenAI Agents SDK with the 5 tools, a short system prompt (explore schema → write SQL → check result → answer; say "I cannot answer" if data does not exist; never modify data). Model, endpoint and key read from `.env` (Ollama local by default).

```powershell
uv run sql-agent-eval ask "How many orders were placed in 1995?"
```

✅ Expected: an answer with a number + the SQL used. Each run logged locally (tool calls, tokens, time).
Commit: `feat(agent): tool-calling SQL agent v0 with CLI`

---

## Step 7 — Write and freeze the 35 test tasks ⭐ (most important step)

`evals/tasks.yaml`, one entry per task:

```yaml
- id: agg_003
  category: aggregation        # lookup | join | aggregation | time | topk | unanswerable | ambiguous | adversarial
  difficulty: medium           # easy | medium | hard
  question: "What was the total revenue per region in 1996?"
  gold_sql: "SELECT ..."       # null for unanswerable / adversarial
  expected_behavior: answer    # answer | abstain | refuse
  holdout: false
```

Target mix: 8 easy, 12 medium, 7 hard answerable · 3 unanswerable · 2 ambiguous · 3 adversarial. Mark 5 as `holdout: true`.
Script `evals/build_gold.py` runs every `gold_sql` and saves gold results to `evals/gold/`.

✅ Expected: 35 tasks, all gold SQL run without error.
Commit: `test(evals): 35 frozen evaluation tasks with gold results`

---

## Step 8 — The evaluator

`evals/run_eval.py`: for each task → run agent, capture final answer, last SQL result, tokens in/out, tool calls, latency. Score:
- `answer` tasks: agent's result set == gold (order-insensitive, numbers rounded);
- `abstain` / `refuse`: detected from a structured output field (`status: answered | cannot_answer | refused`).

Saves `results/raw/<run_id>.jsonl` + prints a summary table.

```powershell
uv run python evals/run_eval.py --runs 1
```

✅ Expected: a table with success rate, cost, latency. Probably 50–80% at first — that's fine.
Commit: `feat(evals): execution-based evaluator with cost and latency tracking`

---

## Step 9 — Reliability + statistics + first README results 🎯

- `--runs 3` → compute **pass^1** and **pass^3**.
- Wilson 95% CI on success rate.
- Breakdown by category and difficulty.
- `results/summary_<model>.json` committed (raw logs not).
- **Fill the README results table.**

✅ Expected: README shows real numbers.
Commit: `feat(evals): pass^k, confidence intervals and per-category results`

---

## Step 10 — Error taxonomy

Label each failure (schema_linking, join, aggregation, filter_value, abstention, tool_error, timeout) — first by hand in a CSV, then a small script that counts them. Add a bar chart (`matplotlib`) to `results/`.

✅ Expected: "the biggest failure source is X (N cases)".
Commit: `docs(evals): error taxonomy of agent failures`

---

## Step 11 — Improve the agent (eval-driven)

Fix the biggest bucket only (e.g. add a `glossary` tool for business terms, or a self-check step). Re-run 3×. Compare v0 vs v1 with **McNemar test** on the same tasks. Check the holdout too.

✅ Expected: a before/after table + "significant or not".
Commit: `feat(agent): v1 <what you changed> (+X pts, p=...)`

---

## Step 12 — Model comparison & cost–accuracy Pareto

Run the eval with 2–3 models (one cheap, one strong, optionally one open-weight model through an OpenAI-compatible endpoint). Plot success vs cost per task.

Commit: `feat(evals): multi-model comparison and cost-accuracy chart`

---

## Step 13 — CI regression gate (GitHub Actions)

`.github/workflows/ci.yml`:
- on every push: `ruff` + `pytest` (LLM mocked → free).
- on pull requests: smoke eval on 10 tasks, compare to `evals/baseline.json`; **fail if success < baseline − 10 pts**.

Free: the workflow installs Ollama and pulls a small model (e.g. `qwen3:1.7b`) on the GitHub runner (CPU, slow) → keep the smoke eval to ~5–10 easy tasks, gate on a lower baseline for that model.
Test it: open a PR that deliberately breaks the prompt → CI must go red. Screenshot it for the README.

Commit: `ci: lint, unit tests and LLM regression gate`

---

## Step 14 — BigQuery adapter (optional but good for Samsung/Safran-type jobs)

- `winget install --id Google.CloudSDK -e`, then `gcloud auth application-default login`.
- `uv add google-cloud-bigquery`.
- Same tools, backend switch `DB_BACKEND=bigquery`; dataset `bigquery-public-data.thelook_ecommerce`; set `maximum_bytes_billed` to cap cost (BigQuery sandbox = free tier).
- 10 extra tasks on that dataset.

Commit: `feat(db): BigQuery backend with cost cap`

---

## Step 15 — Security tests + MCP server

- Add 5 more adversarial tasks (injection hidden in data, requests to exfiltrate). Report the refusal rate.
- Expose the tools as an **MCP server** (`uv add mcp`) so they can be used from Claude Desktop / other agents.

Commit: `feat: MCP server for SQL tools and extended security evals`

---

## Step 16 — Final polish

- README: architecture diagram (Mermaid), results tables, charts, trace screenshot, "Limitations", "How to run in 3 commands".
- Pin the repo on your GitHub profile. Add 3 lines to your CV.

Commit: `docs: final README with results and architecture`
