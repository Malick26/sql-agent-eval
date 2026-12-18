# State of the art — LLM agents that query databases (text-to-SQL + tool calling)

*Last updated: December 2026. Sources at the end. Numbers move fast: re-check leaderboards before quoting them in an interview.*

---

## 1. From "text-to-SQL" to "data agents"

For years, the problem was framed as **text-to-SQL**: one question in, one SQL query out, scored by comparing the query result to a gold result. Classic benchmarks were **Spider** (2018, cross-domain, clean schemas) and **BIRD** (2023, messy real-world schemas, needs "external knowledge" like business definitions, and adds an efficiency score, VES, that penalises slow-but-correct queries).

Large models have nearly saturated Spider (mid-80s execution accuracy for well-engineered pipelines), which is exactly why the field moved on. On BIRD, the best published agent systems sit in the low 70s on execution accuracy, still clearly below the human expert reference reported by the BIRD authors (~93%). The gap is not "writing SQL syntax"; it is **understanding the data**: which table holds the right concept, which values are encoded how, what the business means by "active customer".

In late 2024, **Spider 2.0** changed the framing again. Its tasks come from real enterprise workflows on BigQuery, Snowflake and similar warehouses, with schemas of hundreds or thousands of columns, multiple SQL dialects, and multi-step work. Even the strongest agent systems report success rates around one third on it. Spider 2.0 is effectively a **data-agent** benchmark: the model must explore the schema, read docs, run intermediate queries and fix its own errors. A 2026 extension, **Spider 2.0-AIFunc**, even adds "AI-native SQL" (calling LLM functions inside SQL, as BigQuery and Snowflake now allow).

**Takeaway for this project:** what impresses in 2026 is not "my LLM writes SQL", it is "my agent explores a schema with tools, is safe, and I can *prove* how reliable it is".

## 2. How much autonomy? (a useful taxonomy)

A 2026 survey ("Agentic-SQL Revisited") classifies systems by **autonomy level**:

- **L0** – single pass with grammar constraints (e.g. PICARD).
- **L1** – single pass driven by prompt + examples (few-shot, DAIL-SQL).
- **L1.5** – single pass from a model fine-tuned to reason internally.
- **L2** – fixed multi-step pipeline: schema linking → decomposition → generation → self-repair (DIN-SQL, DTS-SQL).
- **L3** – true agents: a controller decides what to do next based on intermediate results (MAC-SQL, CHESS, ExeSQL).

Key findings worth repeating in an interview:

- More autonomy buys **a few points on hard benchmarks** but costs **many more tokens, more latency and more complexity**. Routing easy questions to a cheap path and hard ones to the agent is a promising design.
- Chain-of-thought mainly helps **hard** questions and can slightly **hurt easy ones** → always report accuracy **by difficulty band**, not one global number.
- Results depend heavily on the **backbone model** → compare at least two models.
- Very few papers report **cost and latency precisely**. Doing it well is a differentiator.

This project sits at **L3** (tool-calling agent), and its evaluation explicitly measures whether the extra autonomy is worth its cost.

## 3. The hard sub-problems (where agents fail)

1. **Schema linking** — finding the right tables/columns among hundreds. Recent work (e.g. AutoLink, 2025) lets the agent *explore* the schema iteratively with tools instead of stuffing the full schema into the prompt. That is exactly the design here: `list_tables`, `describe_table`, `sample_rows` tools.
2. **Value grounding** — the user says "France", the column stores `"FRANCE"` or `"FR"`. A `sample_rows` / `distinct_values` tool fixes many errors.
3. **Business semantics** — "revenue" = `extendedprice * (1 - discount)`? Industry answer: a **semantic layer** (dbt metrics, LookML, Cube) or a small glossary the agent can read. Adding a `glossary` tool is a cheap, realistic upgrade.
4. **Self-correction** — run the query, read the error, fix it. Execution feedback is one of the most reliable gains in the literature.
5. **Knowing when not to answer** — unanswerable or ambiguous questions. Benchmarks rarely test this; production users care a lot. This project includes such tasks on purpose.

## 4. Tool calling and frameworks in 2026

- **Native tool calling** (structured JSON function calls) is standard across OpenAI, Anthropic, Google and open models. Frameworks wrap it:
  - **OpenAI Agents SDK** — lightweight: agents, tools, handoffs, guardrails, and **built-in tracing** (every LLM call and tool call recorded as spans). OpenAI also documents an "agent evals" workflow built on traces.
  - **LangGraph** — explicit state machines/graphs; best when you need precise control flow.
  - **Google ADK** — agent framework tied to Gemini/Vertex, good BigQuery integration.
- **MCP (Model Context Protocol)** has become the common way to expose tools (including databases) to any agent or IDE. Wrapping your SQL tools as an **MCP server** is a strong, current bonus: the same tools then work in Claude Desktop, Cursor, the OpenAI SDK, etc.
- **Observability standard:** traces exported via **OpenTelemetry** (OpenInference / GenAI semantic conventions) to tools like Arize Phoenix, Langfuse, LangSmith or Grafana. Recruiters in industry recognise "I traced every run" as production thinking.

## 5. How to evaluate an agent properly

This is the core of the project and where most portfolios are weak.

- **Execution-based scoring, not string matching.** Two different SQL queries can be both correct. Compare **result sets** (order-insensitive unless the question asks for order, float tolerance, column names ignored).
- **Reliability, not one lucky run.** LLM agents are stochastic. τ-bench (Sierra, 2024) introduced **pass^k**: the probability that the agent succeeds on a task in **all k** independent trials. A model at 60% pass^1 can drop below 25% at pass^8. Reporting pass^3 is cheap and impressive.
- **Uncertainty.** With 35 tasks, one task = ~3 points. Report a **95% confidence interval** (Wilson interval) and use **paired tests** (McNemar) when comparing two versions on the same tasks. Saying "v2 is better, but the difference is not significant" is a *senior* signal.
- **Cost and latency as first-class metrics.** Tokens in/out × price per token; p50 and p95 latency; number of tool calls per task. Plot a **cost–accuracy Pareto front** across models.
- **Error taxonomy.** Classify every failure: schema linking, wrong join, wrong aggregation, wrong filter value, bad abstention, tool error, timeout. Fix the biggest bucket, re-measure. This "eval-driven development" loop is how agent teams work in industry.
- **Regression gate in CI.** Evals become tests: on each pull request, run a smoke subset and fail the build if success drops below the stored baseline minus a tolerance. Keep a free, deterministic unit-test layer (mocked LLM) so CI never depends only on a paid API.

## 6. Security and safety

- **Prompt injection** is #1 in the OWASP Top 10 for LLM applications. A data agent is a classic target: text inside the data ("ignore previous instructions…") or in the question can push it to leak or destroy data.
- Defences used in practice (defence in depth):
  - **Read-only database credentials** (the real fix; never rely on the prompt).
  - **SQL parsing allow-list** (e.g. with `sqlglot`: only `SELECT`, no `DROP/INSERT/UPDATE/ATTACH/COPY`, single statement).
  - **Row limits and timeouts** (avoid huge scans → also controls BigQuery cost; BigQuery supports `maximum_bytes_billed`).
  - **Adversarial test tasks** in the eval set, so safety is measured, not assumed.

## 7. What would make this project "state of the art" (ideas beyond the brief)

- pass^k reliability + confidence intervals + paired tests.
- Cost–accuracy Pareto chart across 2–3 models (including one open-weight model via an OpenAI-compatible endpoint).
- Results **by difficulty / category**, not just overall.
- A **router**: cheap single-shot SQL for easy questions, full agent for hard ones; measure the savings.
- Expose the tools as an **MCP server**.
- OpenTelemetry traces + a screenshot of a trace in the README.
- Optional: run the agent on a small external slice (e.g. 50 BIRD mini-dev questions) to show your numbers are comparable with the literature.

## 8. Honest limits to state in the README

- 35 tasks is a **small** benchmark: it detects big regressions, not 2-point improvements.
- Tasks written by the same person who builds the agent → risk of unconscious overfitting. Mitigation: write the tasks **before** tuning the agent, freeze a hidden "holdout" subset.
- TPC-H is widely known and may appear in model training data.

---

## Sources

- Spider 2.0 benchmark and leaderboard — https://spider2-sql.github.io/ · paper: https://arxiv.org/abs/2411.07763
- Spider 2.0-AIFunc (2026) — https://huggingface.co/papers/2607.06229
- "Agentic-SQL Revisited: Autonomy-Based Taxonomy and Empirical Benchmark Analysis" (2026) — https://arxiv.org/pdf/2608.15389
- AutoLink: autonomous schema exploration for text-to-SQL at scale — https://arxiv.org/pdf/2511.17190
- Survey "Reimagining Text-to-SQL" (2026) — https://arxiv.org/pdf/2611.00171
- Text-to-SQL leaderboard snapshot (BIRD / Spider 2.0 top scores, April 2026) — https://awesomeagents.ai/leaderboards/text-to-sql-leaderboard/
- BIRD benchmark — https://bird-bench.github.io/
- τ-bench and pass^k — https://arxiv.org/abs/2406.12045
- OpenAI Agents SDK tracing — https://openai.github.io/openai-agents-python/tracing/
- OpenAI "Evaluate agent workflows" guide — https://developers.openai.com/api/docs/guides/agent-evals/
- OpenTelemetry + OpenAI Agents SDK (Grafana) — https://grafana.com/blog/observing-agentic-ai-workflows-with-grafana-cloud-opentelemetry-and-the-openai-agents-sdk
- Model Context Protocol — https://modelcontextprotocol.io/
- OWASP Top 10 for LLM Applications — https://genai.owasp.org/llm-top-10/
- sqlglot (SQL parser) — https://github.com/tobymao/sqlglot
- DuckDB TPC-H extension — https://duckdb.org/docs/extensions/tpch.html
