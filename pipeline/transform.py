"""Build the DuckDB analytics mart and enforce source data quality."""

from __future__ import annotations

from pathlib import Path

import duckdb

ROOT = Path(__file__).resolve().parents[1]
PARQUET = ROOT / "data" / "raw_subscriptions.parquet"
WAREHOUSE = ROOT / "data" / "analytics_warehouse.duckdb"
AS_OF = "2026-12-27"


def run_transformations() -> None:
    if not PARQUET.exists():
        raise FileNotFoundError(f"Raw Parquet input not found: {PARQUET}. Run pipeline/ingest.py first.")
    WAREHOUSE.parent.mkdir(parents=True, exist_ok=True)
    con = duckdb.connect(str(WAREHOUSE))
    try:
        parquet_path = PARQUET.as_posix().replace("'", "''")
        con.execute(f"CREATE OR REPLACE VIEW raw_subscriptions AS SELECT * FROM read_parquet('{parquet_path}')")
        source_count = con.execute("SELECT COUNT(*) FROM raw_subscriptions").fetchone()[0]
        null_ids = con.execute("SELECT COUNT(*) FROM raw_subscriptions WHERE customer_id IS NULL").fetchone()[0]
        invalid_revenue = con.execute("SELECT COUNT(*) FROM raw_subscriptions WHERE monthly_revenue IS NULL OR monthly_revenue <= 0").fetchone()[0]
        assert null_ids == 0, f"Data Quality Failed: {null_ids} NULL customer_id values found."
        assert invalid_revenue == 0, f"Data Quality Failed: {invalid_revenue} rows have NULL or non-positive monthly_revenue."
        assert source_count >= 50_000, f"Data Quality Failed: expected at least 50,000 source rows; found {source_count:,}."

        con.execute("""
            CREATE OR REPLACE TABLE dim_customers AS
            WITH cleaned AS (
                SELECT
                    customer_id, region, plan_tier, monthly_revenue,
                    CAST(signup_date AS DATE) AS signup_date,
                    CAST(cancel_date AS DATE) AS cancel_date,
                    CAST(is_churned AS BOOLEAN) AS is_churned,
                    churn_reason, tenure_days, CAST(risk_score AS INTEGER) AS risk_score,
                    DATE_TRUNC('month', CAST(signup_date AS DATE))::DATE AS cohort_month,
                    GREATEST(0, DATE_DIFF('month', CAST(signup_date AS DATE),
                        COALESCE(CAST(cancel_date AS DATE), DATE '2026-12-27'))) AS tenure_months
                FROM raw_subscriptions
                WHERE customer_id IS NOT NULL AND monthly_revenue > 0
            ), ranked AS (
                SELECT *, PERCENT_RANK() OVER (ORDER BY tenure_months) AS tenure_percentile
                FROM cleaned
            ), scored AS (
                SELECT *,
                    CASE
                        WHEN is_churned = FALSE AND tenure_percentile >= 0.80 AND risk_score < 45 THEN 'Champions'
                        WHEN is_churned = FALSE AND tenure_percentile >= 0.55 AND risk_score < 60 THEN 'Loyal Customers'
                        WHEN is_churned = FALSE AND tenure_months < 3 AND risk_score < 65 THEN 'Need Attention'
                        WHEN is_churned = FALSE AND risk_score >= 75 THEN 'At Risk'
                        ELSE 'About to Sleep'
                    END AS rfm_segment
                FROM ranked
            )
            SELECT *,
                CASE
                    WHEN is_churned THEN NULL
                    WHEN risk_score >= 80 THEN 'Contact within 24 hours; assign a retention specialist'
                    WHEN risk_score >= 65 THEN 'Schedule a success check-in and review feature adoption'
                    WHEN tenure_days < 60 THEN 'Offer guided onboarding and monitor activation'
                    ELSE 'Continue regular account health monitoring'
                END AS recommended_action
            FROM scored
        """)

        # Every cohort has Month 0..6 rows. Months not yet observable at the
        # snapshot date are NULL, which the dashboard renders as blank cells.
        con.execute("""
            CREATE OR REPLACE TABLE mart_cohort_retention AS
            WITH cohorts AS (
                SELECT cohort_month, COUNT(*) AS cohort_size
                FROM dim_customers
                WHERE cohort_month BETWEEN DATE '2026-01-01' AND DATE '2026-06-01'
                GROUP BY cohort_month
            ), offsets AS (
                SELECT UNNEST(RANGE(0, 7))::INTEGER AS month_offset
            ), grid AS (
                SELECT c.cohort_month, c.cohort_size, o.month_offset,
                       (c.cohort_month + INTERVAL (o.month_offset) MONTH)::DATE AS checkpoint_month
                FROM cohorts c CROSS JOIN offsets o
            ), activity AS (
                SELECT g.cohort_month, g.cohort_size, g.month_offset,
                       CASE WHEN LAST_DAY(g.checkpoint_month) > DATE '2026-12-27' THEN NULL
                            ELSE COUNT(*) FILTER (WHERE d.cancel_date IS NULL OR d.cancel_date > LAST_DAY(g.checkpoint_month))
                       END AS active_users
                FROM grid g JOIN dim_customers d USING (cohort_month)
                GROUP BY g.cohort_month, g.cohort_size, g.month_offset, g.checkpoint_month
            )
            SELECT STRFTIME(cohort_month, '%b %Y') AS cohort_label,
                   cohort_month, cohort_size, month_offset, active_users,
                   CASE WHEN active_users IS NULL THEN NULL
                        ELSE ROUND(100.0 * active_users / NULLIF(cohort_size, 0), 1) END AS retention_pct
            FROM activity ORDER BY cohort_month, month_offset
        """)

        con.execute("""
            CREATE OR REPLACE TABLE mart_churn_drivers AS
            SELECT churn_reason,
                   COUNT(*) AS churned_customers,
                   SUM(monthly_revenue) AS monthly_revenue_impact,
                   SUM(monthly_revenue * GREATEST(1, tenure_months + 1)) AS estimated_ltv_impact
            FROM dim_customers
            WHERE is_churned AND churn_reason IS NOT NULL
            GROUP BY churn_reason
            ORDER BY monthly_revenue_impact DESC
        """)

        row_count = con.execute("SELECT COUNT(*) FROM dim_customers").fetchone()[0]
        null_ids = con.execute("SELECT COUNT(*) FROM dim_customers WHERE customer_id IS NULL").fetchone()[0]
        invalid_revenue = con.execute("SELECT COUNT(*) FROM dim_customers WHERE monthly_revenue IS NULL OR monthly_revenue <= 0").fetchone()[0]
        assert null_ids == 0, f"Data Quality Failed: {null_ids} NULL customer_id values in dim_customers."
        assert invalid_revenue == 0, f"Data Quality Failed: {invalid_revenue} invalid monthly_revenue values in dim_customers."
        assert row_count >= 50_000, f"Data Quality Failed: expected at least 50,000 dimension rows; found {row_count:,}."
        print(f"Transformation and data quality checks passed. Warehouse rows: {row_count:,}")
    finally:
        con.close()


if __name__ == "__main__":
    run_transformations()
