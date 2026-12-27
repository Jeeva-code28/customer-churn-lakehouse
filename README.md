# Customer Churn Lakehouse

An end-to-end, reproducible data engineering and BI analytics project for understanding subscription churn and prioritizing retention work. The sample dataset represents 50,000 synthetic SaaS accounts across four Indian regions and four pricing tiers, with a snapshot date of 27 December 2026.

## Business problem

Subscription teams need a reliable view of who is leaving, when cohorts disengage, how much recurring revenue churn puts at risk, and which active accounts need attention. This project creates a compressed Parquet data lake, transforms it into a DuckDB analytics mart, applies data quality gates, and presents the results in an interactive Streamlit dashboard.

## Architecture

```mermaid
flowchart LR
    A[Python · Faker · Polars] -->|Generate 50k records| B[(Compressed Parquet Data Lake)]
    B -->|SQL transforms + quality gate| C[(DuckDB Star Schema and Marts)]
    C --> D[Streamlit + Plotly Dashboard]
    E[GitHub Actions · daily 06:00 IST] --> A
    E --> C
    E -->|Commit refreshed data artifacts| F[GitHub Repository]
    F --> G[Streamlit Community Cloud]
```

![Customer churn lakehouse data flow](docs/architecture.svg)

## Repository layout

```text
customer-churn-lakehouse/
├── .github/workflows/etl_pipeline.yml
├── data/                         # Generated Parquet and DuckDB artifacts
├── docs/architecture.svg
├── pipeline/
│   ├── ingest.py
│   └── transform.py
├── app.py
├── requirements.txt
└── README.md
```

## Data model and analytics

- `data/raw_subscriptions.parquet`: reproducible synthetic subscription snapshot with customer, plan, revenue, signup/cancellation, churn, tenure, and active-account risk fields.
- `dim_customers`: cleaned customer dimension with monthly signup cohort, tenure months, RFM-style segment, and recommended retention action.
- `mart_cohort_retention`: January–June 2026 cohort matrix with Month 0–6 offsets. Retention cells after the snapshot date are `NULL` because those periods have not completed.
- `mart_churn_drivers`: churn counts and monthly recurring revenue impact by reason, plus estimated lifetime revenue impact.

The data quality gate fails the transformation if customer IDs are null, monthly revenue is not positive, or fewer than 50,000 rows are present.

## Key analytical insights

The generated sample embeds testable business patterns: Basic subscriptions have higher churn propensity than Enterprise, early-tenure accounts have an elevated onboarding risk, and churn reasons follow the configured 34% / 26% / 21% / 19% mix. Since records are synthetic, the dashboard values are illustrative and should not be interpreted as real company findings. Re-run the pipeline to inspect the exact observed tier rates and cohort curves.

## Run locally

Use Python 3.11, then create an environment and install the pinned dependencies:

```powershell
py -3.11 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
python pipeline/ingest.py
python pipeline/transform.py
streamlit run app.py
```

On macOS/Linux, activate with `source .venv/bin/activate`. The generator and warehouse paths are resolved relative to the repository, so commands can also be launched from another current directory.

## Deploy on Streamlit Community Cloud

1. Push this repository to GitHub with the generated files under `data/` committed.
2. In Streamlit Community Cloud, create an app from the repository and select `app.py` as the entry point.
3. Select Python 3.11 and allow the platform to install `requirements.txt`.
4. Keep the DuckDB and Parquet artifacts in the repository, or configure a persistent external data source if the project grows beyond a small demo.
5. The GitHub Actions workflow refreshes the data daily at 00:30 UTC (06:00 IST), or can be started with **Run workflow**. Its repository token needs contents write permission, configured in the workflow.

## Dashboard

The dashboard provides tier, region, and signup date filters; customer, churn, MRR, and LTV KPIs; cohort retention and churn impact charts; an RFM segment breakdown; and a table of high-risk active accounts with recommended actions.

## Figma design tokens

The dashboard uses the supplied light enterprise palette: slate canvas (`#F8FAFC`), white surfaces, deep navy text (`#0F172A`), teal primary (`#0D9488`), ocean blue (`#0284C7`), coral alert (`#E11D48`), amber warning (`#D97706`), and green success (`#059669`). KPI cards use compact spacing, rounded corners, subtle borders, and aligned numeric values for legibility.
