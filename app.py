"""Executive Streamlit dashboard for the customer churn lakehouse."""
from pathlib import Path
import duckdb
import plotly.express as px
import streamlit as st

WAREHOUSE = Path(__file__).resolve().parent / "data" / "analytics_warehouse.duckdb"
st.set_page_config(page_title="Customer Retention & Churn Analytics Dashboard", layout="wide")
st.markdown("""<style>
.stApp { background: #F8FAFC; color: #0F172A; }
[data-testid="stMetric"] { background: #FFFFFF; border: 1px solid #E2E8F0; border-radius: 12px; padding: 18px 20px; box-shadow: 0 1px 3px rgba(15,23,42,.06); }
h1, h2, h3 { color: #0F172A; }
</style>""", unsafe_allow_html=True)
st.title("Customer Retention & Churn Analytics Dashboard")
st.caption("Executive overview · Subscription health, cohort retention, and actionable account risk")

if not WAREHOUSE.exists():
    st.error("Analytics warehouse not found. Run `python pipeline/ingest.py` and `python pipeline/transform.py` first.")
    st.stop()

@st.cache_data(show_spinner=False)
def load_data(path: str):
    con = duckdb.connect(path, read_only=True)
    try:
        return (con.execute("SELECT * FROM dim_customers").df(),
                con.execute("SELECT * FROM mart_cohort_retention").df(),
                con.execute("SELECT * FROM mart_churn_drivers").df())
    finally:
        con.close()

customers, cohorts, drivers = load_data(str(WAREHOUSE))
customers["signup_date"] = customers["signup_date"].dt.date
st.sidebar.header("Filters")
tier_options = sorted(customers["plan_tier"].dropna().unique().tolist())
region_options = sorted(customers["region"].dropna().unique().tolist())
tiers = st.sidebar.multiselect("Subscription Tier", tier_options, default=tier_options)
regions = st.sidebar.multiselect("Region", region_options, default=region_options)
min_date, max_date = min(customers["signup_date"]), max(customers["signup_date"])
date_range = st.sidebar.date_input("Date Range", value=(min_date, max_date), min_value=min_date, max_value=max_date)
start_date, end_date = date_range if isinstance(date_range, (tuple, list)) and len(date_range) == 2 else (date_range, date_range)
filtered = customers[customers["plan_tier"].isin(tiers) & customers["region"].isin(regions) & customers["signup_date"].between(start_date, end_date)].copy()

st.subheader("Executive Overview")
k1, k2, k3, k4 = st.columns(4)
total = len(filtered)
churned = filtered[filtered["is_churned"]]
active = filtered[~filtered["is_churned"]]
k1.metric("Total Customers", f"{total:,}")
k2.metric("Monthly Churn Rate", f"{len(churned) / total * 100:.1f}%" if total else "0.0%")
k3.metric("Monthly Recurring Revenue (MRR)", f"₹{int(active['monthly_revenue'].sum()) if not active.empty else 0:,}")
ltv = (filtered["monthly_revenue"] * (filtered["tenure_months"] + 1)).mean() if total else 0
k4.metric("Avg Customer Lifetime Value (LTV)", f"₹{ltv:,.0f}")

left, right = st.columns(2, gap="large")
with left:
    st.subheader("Monthly Cohort Retention")
    cohort_view = cohorts.pivot(index="cohort_label", columns="month_offset", values="retention_pct").reindex(columns=list(range(7)))
    fig = px.imshow(cohort_view, text_auto=".1f", aspect="auto", zmin=0, zmax=100,
                    color_continuous_scale=[[0, "#DDF3F1"], [0.5, "#38A7A4"], [1, "#075985"]],
                    labels={"x": "Months Since Signup", "y": "Signup Cohort", "color": "Retention %"})
    fig.update_layout(margin=dict(l=8, r=8, t=16, b=8), paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, use_container_width=True)
with right:
    st.subheader("Top Churn Drivers by Impact")
    fig = px.bar(drivers.sort_values("monthly_revenue_impact"), x="monthly_revenue_impact", y="churn_reason",
                 orientation="h", text="churned_customers", color="monthly_revenue_impact",
                 color_continuous_scale=[[0, "#7DD3FC"], [1, "#0284C7"]],
                 labels={"monthly_revenue_impact": "Monthly Revenue Impact (₹)", "churn_reason": ""})
    fig.update_layout(showlegend=False, coloraxis_showscale=False, margin=dict(l=8, r=8, t=16, b=8), paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, use_container_width=True)

bottom_left, bottom_right = st.columns(2, gap="large")
with bottom_left:
    st.subheader("Customer RFM Segmentation")
    segments = filtered["rfm_segment"].value_counts().rename_axis("Segment").reset_index(name="Customers")
    fig = px.bar(segments, x="Segment", y="Customers", color="Segment", text_auto=True,
                 category_orders={"Segment": ["Champions", "Loyal Customers", "Need Attention", "At Risk", "About to Sleep"]},
                 color_discrete_map={"Champions": "#059669", "Loyal Customers": "#0D9488", "Need Attention": "#D97706", "At Risk": "#E11D48", "About to Sleep": "#64748B"})
    fig.update_layout(showlegend=False, margin=dict(l=8, r=8, t=16, b=8), paper_bgcolor="rgba(0,0,0,0)")
    st.plotly_chart(fig, use_container_width=True)
with bottom_right:
    st.subheader("High-Risk Active Accounts")
    risks = filtered[(~filtered["is_churned"]) & (filtered["risk_score"].fillna(0) >= 60)].copy()
    risks = risks.sort_values(["risk_score", "tenure_months"], ascending=[False, True]).head(25)
    risks = risks[["customer_id", "plan_tier", "tenure_months", "risk_score", "recommended_action"]]
    risks.columns = ["Customer ID", "Plan", "Tenure Months", "Risk Score", "Recommended Action"]
    st.dataframe(risks, hide_index=True, use_container_width=True,
                 column_config={"Risk Score": st.column_config.ProgressColumn("Risk Score", min_value=0, max_value=100, format="%d")})
st.caption("Synthetic sample data · Snapshot date: 27 Dec 2026")
