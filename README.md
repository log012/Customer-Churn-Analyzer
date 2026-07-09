# Customer Churn Analyzer

Finds which of your customers are at risk of leaving (churning). Available two
ways: a **web app** you click through in a browser (recommended), or a
**command-line tool** that produces an Excel report.

## Web App

Upload your two CSVs in a browser, see a dashboard, and drill into any
customer - no command line needed after setup.

**[Add a screenshot of the Dashboard page here]**
**[Add a screenshot of the Upload page here]**
**[Add a screenshot of a customer detail view here]**

### Install and run

```
pip install -r requirements.txt
python create_db.py          # creates the database, first time only
streamlit run app/Home.py
```

Then open the browser tab Streamlit points you to. Go to **Upload**, choose
your customer list and order history CSVs, click **Ingest**, then **Run
analysis now**. The **Dashboard**, **Customers**, and **History** pages update
from there.

### Try it instantly with sample data

```
python -m scripts.demo_mode
streamlit run app/Home.py
```

This resets the database and loads the sample CSVs in `data/raw/` so you can
see the whole app working in about 30 seconds, without uploading anything
yourself.

### Where your data lives

Everything - every upload, every analysis run, every customer's score history -
is stored in a single file: `data/churn.db`. To back it up, just copy that
file somewhere safe. To start over completely, delete it and run
`python create_db.py` again (or `python -m scripts.demo_mode` to reload the
sample data).

*Note: this is a single-business, single-user setup for now. Hosted,
multi-business, multi-user deployment (with logins) is planned for a later
version.*

## Command-Line Tool

If you'd rather run one command and get an Excel file back, the original CLI
pipeline still works exactly as before.

## What it does

1. Reads your customer list and order history.
2. Cleans up messy data automatically (weird date formats, currency symbols,
   duplicate rows, typos in city/plan names) and tells you exactly what it
   changed.
3. Works out, per customer, how recently they ordered, how often, how much
   they spend, whether their spending is going up or down, and how many
   refunds they've asked for.
4. Gives every customer a Risk Score from 0 (very safe) to 10 (very much at
   risk of leaving), and a simple Low / Medium / High label.
5. Produces `output/at_risk_customers.xlsx` - open it in Excel - plus two
   charts in `output/charts/`.

## What CSV files it needs

Put two files in `data/raw/`:

**customers.csv** - one row per customer, with these columns:
`customer_id, name, city, signup_date, email, phone, plan`

**transactions.csv** - one row per order, with these columns:
`transaction_id, customer_id, order_date, amount, category, status`

Dates can be in any common format (`2024-01-05`, `05/01/2024`, `05-01-2024`).
Amounts can have a ₹ symbol or extra spaces - they'll be cleaned up
automatically. `status` should be `completed`, `cancelled`, or `refunded`.

You don't need to clean the files yourself first - just drop in what you
have.

## How to run it

Install the requirements once:

```
pip install -r requirements.txt
```

Then run:

```
python main.py
```

This reads from `data/raw/`, writes the report to `output/`, and measures
"how recent" using today's date. To use different folders or a different
reference date:

```
python main.py --input data/raw --output output --analysis-date 2026-07-01
```

Run `python main.py --help` to see all options.

If a file is missing, empty, or has the wrong columns, the tool will stop
and tell you exactly what's wrong instead of crashing with a technical error.
A detailed log of every run is saved to `output/run.log`.

## How to read the report

Open `output/at_risk_customers.xlsx`. It has two tabs:

- **Summary** - how many customers are Low/Medium/High risk, and how much
  revenue is tied up in your High-risk customers (their spend over the last
  6 months) - this is money you stand to lose if they leave.
- **High Risk** - the actual list of at-risk customers, sorted by how much
  they've spent with you, along with a suggested next step for each one
  (e.g. "Win-back offer" for someone who hasn't ordered in months).

The two charts in `output/charts/` show the same risk breakdown and which
cities have the most revenue at risk, if you want a quick visual for a
meeting.

## Running the tests

```
pytest
```
