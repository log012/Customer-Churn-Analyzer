# Claude Code Prompt Playbook — Customer Churn Analyzer

Paste these prompts into Claude Code **one at a time, in order**. Don't skip the checkpoints — they're where you learn.

Before starting: create your project folder, put `customers.csv` and `transactions.csv` into `data/raw/`, and create the `CLAUDE.md` file from Step 0.

---

## Step 0 — CLAUDE.md (create this file yourself in the project root)

```markdown
# Customer Churn Analyzer

A tool for small businesses to identify customers at risk of churning,
built with Python + pandas. Will add scikit-learn ML models later.

## Structure
- data/raw/       - input CSVs (customers.csv, transactions.csv) - never modify these
- data/processed/ - cleaned data output
- src/            - pipeline modules (data_loader, cleaner, features, analyzer, report)
- output/         - Excel reports and charts
- tests/          - pytest tests

## Rules
- Python 3.10+, pandas. Keep functions small, single-purpose, and testable.
- Never silently drop or guess data — log every cleaning decision with counts.
- Input data is messy: dates in mixed formats (YYYY-MM-DD, DD-MM-YYYY, DD/MM/YYYY),
  amounts may contain ₹ symbols, whitespace, or be missing entirely.
  Refunds are negative amounts. Statuses include cancelled/refunded orders.
- Currency is INR (₹).
- I am learning pandas: add short comments explaining non-obvious pandas operations.
- After writing any module, summarize the key design decisions for me.
- Always make a plan and wait for my approval before writing code for a new phase.
```

---

## Phase 1 — Project skeleton

**Prompt 1.1:**
```
Read CLAUDE.md. Create the full project structure described there: all folders,
empty module files in src/ with docstrings describing what each will do,
a main.py that wires the pipeline together (loader -> cleaner -> features ->
analyzer -> report) with placeholder function calls, a requirements.txt,
and a .gitignore suitable for a Python data project.
Don't implement any logic yet. Then show me a tree of what you created.
```

**✅ Checkpoint:** Open `main.py`. Can you follow the flow? If anything is unclear, ask:
```
Explain how main.py connects the modules and why you structured it this way.
```

---

## Phase 2 — Data loading + quality report

**Prompt 2.1:**
```
Plan first, don't code yet: how would you implement src/data_loader.py?
It must load data/raw/customers.csv and data/raw/transactions.csv and print
a DATA QUALITY REPORT covering: row counts, exact duplicate rows,
duplicate customer_ids, missing values per column, transactions whose
customer_id doesn't exist in customers.csv (orphans), and how many values
in the amount column fail numeric conversion. No cleaning yet — report only.
```

Review the plan. If it looks good:

**Prompt 2.2:**
```
The plan looks good, implement it. Then run it on the real files in data/raw/
and show me the quality report output.
```

**✅ Checkpoint:** The report should catch ALL of these (they're really in the data):
duplicate transactions, duplicate customers, ~25 orphan transactions, missing
amounts/emails/phones, and non-numeric amount values. If it misses any, tell
Claude Code what it missed and make it fix the report.

**Learning prompt (ask it, seriously):**
```
Explain line by line how you detected the orphan transactions. Why did you
use that pandas approach instead of a loop?
```

---

## Phase 3 — Cleaning

**Prompt 3.1:**
```
Plan first: src/cleaner.py must produce clean DataFrames from the raw ones.
Requirements:
1. Parse order_date and signup_date handling all three formats. The formats
   are day-first when ambiguous (this is Indian data: 01/03/2026 = 1 March).
2. Convert amount to numeric: strip ₹ and whitespace. Propose what to do with
   missing amounts and justify it.
3. Standardize plan, category, status, city: strip whitespace, consistent casing.
4. Drop exact duplicate transactions; deduplicate customers where the same
   customer_id appears twice (names differ only by casing) keeping one row.
5. Decide and justify how to handle orphan transactions.
6. Keep refunds and cancelled orders in the data but make it easy to exclude
   them from revenue later (do NOT delete them).
7. Log every action with before/after counts, e.g. "Dropped 40 duplicate
   transactions (6378 -> 6338)".
Return cleaned DataFrames and save them to data/processed/.
```

Approve or push back on the plan (especially the missing-amounts decision — make sure YOU agree with it), then:

**Prompt 3.2:**
```
Implement it, run on the real data, show me the cleaning log, and then
explain: how exactly did you resolve the ambiguous date formats, and what
could still go wrong with a different client's data?
```

**✅ Checkpoint:** Verify yourself in a Python shell or notebook:
`df['order_date'].min()` and `.max()` should be sensible (nothing in year 2030),
`df['amount'].dtype` should be float, and `df['category'].unique()` should have
no duplicates like both "Grocery" and "grocery".

---

## Phase 4 — Feature engineering (RFM + trends)

**Prompt 4.1:**
```
Plan first: src/features.py builds one row per customer with these features,
using only completed orders for monetary metrics:
- recency_days: days since last order (relative to an analysis_date parameter,
  default = today)
- frequency_90d: orders in the last 90 days
- total_orders, total_spend, avg_order_value
- tenure_days: days since signup
- spend_trend: total spend in last 90 days vs the previous 90 days (pct change;
  handle division by zero)
- refund_rate: refunded orders / total orders
Merge with customer info (name, city, plan). Explain which groupby/agg
operations you'll use.
```

Then:

**Prompt 4.2:**
```
Implement and run it. Show me the first 10 rows and df.describe() of the
features table. Then explain the groupby-aggregate-merge pattern you used,
step by step, like I'm new to pandas.
```

**✅ Checkpoint:** Sanity-check 2–3 customers by hand: pick one customer_id,
filter their transactions yourself, and verify recency and total_spend match
the features table. If you can't do this check yourself yet, that's a sign to
slow down and learn the filtering — ask Claude Code to walk you through it.

---

## Phase 5 — Risk scoring + Excel report

**Prompt 5.1:**
```
Implement src/analyzer.py: a transparent rule-based risk score (0-10) using
recency, frequency drop, negative spend trend, short tenure, and high refund
rate. Add a risk_level column (Low/Medium/High) using pd.cut. The scoring
rules must live in one clearly-named dict or config section at the top so a
non-programmer could read and adjust the thresholds. Show me the distribution
of risk levels on our data.
```

**Prompt 5.2:**
```
Implement src/report.py: export output/at_risk_customers.xlsx with:
- Sheet "Summary": total customers, count and % per risk level, and total
  revenue at risk (last-6-months spend of High-risk customers, in ₹)
- Sheet "High Risk": high-risk customers sorted by revenue, with name, city,
  plan, recency, total spend, risk score, and a "suggested action" column
  (e.g. recency > 120 days -> "win-back offer")
- Basic formatting: bold headers, readable column widths, ₹ number format
Also save 2 matplotlib charts to output/charts/: risk level distribution and
revenue at risk by city.
```

**✅ Checkpoint:** Open the Excel file. Would a shop owner who has never heard
of Python understand it in 30 seconds? If not, tell Claude Code what's
confusing and iterate. This file IS your product.

---

## Phase 6 — Production hardening (the sellable part)

Run these one at a time:

```
Add error handling across the pipeline: if a CSV is missing, empty, or lacks
required columns, exit with a clear plain-English message telling the user
exactly what's wrong and what to do. Never show a raw traceback to the user.
```

```
Replace all print statements with the logging module: INFO for progress,
WARNING for data issues, ERROR for failures. Log to both console and
output/run.log.
```

```
Add a CLI with argparse so users can run:
python main.py --input data/raw --output output --analysis-date 2026-07-01
with sensible defaults and a helpful --help message.
```

```
Write pytest tests in tests/ for cleaner.py and features.py using small
hand-made DataFrames covering the edge cases: mixed date formats, ₹ amounts,
missing amounts, refunds, orphan transactions, duplicate rows. Run the tests
and show me the results.
```

```
Break something on purpose: create a copy of transactions.csv with a renamed
column and an empty customers.csv, run the pipeline against them, and show me
that the error messages are clear. Fix anything that produces a raw traceback.
```

```
Write a README.md aimed at a non-technical small business owner: what the
tool does, what CSV columns it needs, how to run it, and how to read the
Excel report.
```

---

## Phase 7 — Prove it works (your job, not Claude Code's)

1. Run the full pipeline end-to-end on the messy CSVs.
2. Check the numbers: does "revenue at risk" exclude refunds and cancelled orders?
3. Ask Claude Code: `Review the whole codebase as a strict senior engineer.
   List the top 5 weaknesses and what you'd fix before selling this.` Then
   decide yourself which fixes are worth doing.
4. Put it on GitHub. A public repo with tests, a README, and clean commits is
   your portfolio — often worth more than the first sale.

---

## Rules for yourself while using this playbook

- One prompt at a time. Read the code after every step.
- If you can't explain a line, ask Claude Code to explain it before moving on.
- You approve every plan. You are the engineer; Claude Code is your (very fast) junior developer.
- When something breaks on the messy data — good. That's the practice.
