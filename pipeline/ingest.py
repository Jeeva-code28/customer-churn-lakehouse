"""Generate a deterministic, synthetic SaaS subscription snapshot for 2026."""

from __future__ import annotations

import random
from datetime import date, timedelta
from pathlib import Path

import polars as pl
from faker import Faker

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "data" / "raw_subscriptions.parquet"
AS_OF = date(2026, 12, 27)
START = date(2026, 1, 1)
TIERS = ("Basic", "Pro", "Growth", "Enterprise")
PRICES = {"Basic": 499, "Pro": 1499, "Growth": 3999, "Enterprise": 9999}
TIER_WEIGHTS = (0.40, 0.30, 0.20, 0.10)
BASE_CHURN = {"Basic": 0.28, "Pro": 0.23, "Growth": 0.19, "Enterprise": 0.14}
REASONS = (
    "Onboarding Drop-off",
    "Pricing Tier Friction",
    "Support Ticket Delay",
    "Low Feature Adoption",
)
REASON_WEIGHTS = (0.34, 0.26, 0.21, 0.19)


def generate_data(num_rows: int = 50_000) -> Path:
    """Write a reproducible Parquet snapshot and return its path."""
    if num_rows < 50_000:
        raise ValueError("The production snapshot must contain at least 50,000 rows.")

    rng = random.Random(42)
    fake = Faker("en_IN")
    Faker.seed(42)
    records: list[dict[str, object]] = []
    for i in range(1, num_rows + 1):
        signup = fake.date_between_dates(date_start=START, date_end=AS_OF)
        tier = rng.choices(TIERS, weights=TIER_WEIGHTS, k=1)[0]
        region = rng.choice(("South", "West", "North", "East"))
        tenure_at_snapshot = (AS_OF - signup).days

        # Early accounts have an additional onboarding-risk multiplier; the
        # tier baselines keep Basic near 28% and Enterprise near 14% overall.
        early = tenure_at_snapshot < 60
        churn_probability = min(0.92, BASE_CHURN[tier] * (1.30 if early else 0.95))
        churned = rng.random() < churn_probability
        if churned:
            # Most churn occurs early; a smaller tail represents later exits.
            churn_tenure = rng.randint(0, min(tenure_at_snapshot, 365))
            cancel_date = signup + timedelta(days=churn_tenure)
            tenure_days = churn_tenure
            reason = rng.choices(REASONS, weights=REASON_WEIGHTS, k=1)[0]
            risk_score = None
        else:
            cancel_date = None
            tenure_days = tenure_at_snapshot
            reason = None
            # Risk is higher for short tenure and lower-value plans.
            tier_risk = {"Basic": 14, "Pro": 8, "Growth": 3, "Enterprise": 0}[tier]
            risk_score = max(0, min(100, int(78 - min(tenure_days, 365) * 0.15 + tier_risk + rng.randint(-8, 8))))

        records.append({
            "customer_id": f"CUST-{10000 + i}",
            "region": region,
            "plan_tier": tier,
            "monthly_revenue": PRICES[tier],
            "signup_date": signup,
            "cancel_date": cancel_date,
            "is_churned": churned,
            "churn_reason": reason,
            "tenure_days": tenure_days,
            "risk_score": risk_score,
        })

    schema = {
        "customer_id": pl.String,
        "region": pl.String,
        "plan_tier": pl.String,
        "monthly_revenue": pl.Int64,
        "signup_date": pl.Date,
        "cancel_date": pl.Date,
        "is_churned": pl.Boolean,
        "churn_reason": pl.String,
        "tenure_days": pl.Int32,
        "risk_score": pl.Int16,
    }
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    pl.DataFrame(records, schema=schema).write_parquet(OUTPUT, compression="zstd")
    print(f"Ingested {num_rows:,} records to {OUTPUT}")
    return OUTPUT


if __name__ == "__main__":
    generate_data()
