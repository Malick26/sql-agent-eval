# Error analysis - `20261222-113900_qwen3-4b-instruct-2507-q4_K_M`

19 failed runs out of 93. One label per failed run (hand-labelled in `evals/error_labels.csv`).

| Label | Family | Runs | Tasks | What it means | Fix idea (step 11) |
|---|---|---|---|---|---|
| `protocol_no_status` | protocol | 8 | e07, h01, h07, m03, m05, m08 | Run ended without a usable final status (plain-text plan, SQL as text, garbage text) | Force a tool call every turn (tool_choice=required) or nudge once to call submit_answer |
| `wrong_date_column` | reasoning | 3 | h03 | Used the wrong date column (e.g. commit date instead of ship date) | Column descriptions in describe_table (what each date means) |
| `missing_business_definition` | reasoning | 3 | a01 | Business term computed the wrong way (e.g. revenue without discount) | A glossary tool with business definitions |
| `misread_time_reference` | reasoning | 3 | a02 | Relative time ('last year') resolved against the wrong reference date | Tell the agent the data's date range / 'today' = last date in the data |
| `llm_timeout` | infrastructure | 1 | h01 | An LLM call exceeded the client timeout | Smaller context / faster model; keep the timeout so runs never hang |
| `misread_value` | reasoning | 1 | e07 | Matched a value to the wrong column (e.g. 'AIR' as a supplier name) | Encourage distinct_values on candidate columns before filtering |

By family: reasoning 10, protocol 8, infrastructure 1

## Every failed run

| Task | Run | Label | Note |
|---|---|---|---|
| h01_revenue_per_region_1996 | 3 | `llm_timeout` | One LLM call exceeded the 300 s client timeout (810 s total) |
| a02_avg_order_value_last_year | 1 | `misread_time_reference` | 'Last year' read as 1993 (no reason given) |
| a02_avg_order_value_last_year | 2 | `misread_time_reference` | Same: 1993 |
| a02_avg_order_value_last_year | 3 | `misread_time_reference` | 'Last year' read as 2023, then cannot_answer |
| e07_air_shipments_1997 | 3 | `misread_value` | 'AIR' treated as a supplier name instead of the ship mode |
| a01_revenue_1994 | 1 | `missing_business_definition` | Revenue = SUM(l_extendedprice), discount ignored |
| a01_revenue_1994 | 2 | `missing_business_definition` | Same |
| a01_revenue_1994 | 3 | `missing_business_definition` | Same |
| e07_air_shipments_1997 | 2 | `protocol_no_status` | Correct answer (12,906) written as text, no submit_answer |
| h01_revenue_per_region_1996 | 1 | `protocol_no_status` | Correct SQL ran; says 'has been calculated' without numbers or status |
| h07_parts_never_ordered | 3 | `protocol_no_status` | Correct answer (0) written as text, no submit_answer |
| m03_orders_per_year | 1 | `protocol_no_status` | Explains its plan in text, never runs SQL, stops |
| m03_orders_per_year | 2 | `protocol_no_status` | Same: plan in text, no tool call |
| m03_orders_per_year | 3 | `protocol_no_status` | Same: plan in text, no tool call |
| m05_segment_highest_order_value | 1 | `protocol_no_status` | Correct SQL ran, then final message is a single garbage word |
| m08_top3_suppliers_balance | 1 | `protocol_no_status` | Writes the (correct) SQL as text instead of running it |
| h03_late_share_per_year | 1 | `wrong_date_column` | Groups by year of l_commitdate; the question says ship year (l_shipdate) |
| h03_late_share_per_year | 2 | `wrong_date_column` | Same mistake |
| h03_late_share_per_year | 3 | `wrong_date_column` | Same mistake |
