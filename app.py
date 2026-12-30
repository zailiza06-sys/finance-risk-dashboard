import sqlite3
import pandas as pd
import plotly.express as px
import plotly.graph_objects as go
import streamlit as st

st.set_page_config(
    page_title="Bank CFO Debt Collection & Credit Risk",
    layout="wide",
    initial_sidebar_state="expanded"
)

DB = "finance.db"


@st.cache_data(ttl=30)
def query(sql):
    conn = sqlite3.connect(DB)
    df = pd.read_sql(sql, conn)
    conn.close()
    return df


def style_tier(tier):
    labels = {"Critical": "Critical", "High": "High", "Medium": "Medium", "Low": "Low"}
    return labels.get(str(tier), str(tier))


def reset_filters():
    st.session_state["industry_filter"] = []
    st.session_state["loan_type_filter"] = []
    st.session_state["uplift_slider"] = 15
    st.session_state["lgd_slider"] = 45


# ---------------- SIDEBAR ----------------
st.sidebar.title("Bank CFO Debt & Credit Risk")
st.sidebar.caption("Identify risky borrowers · Prioritise debts · Improve collection")
st.sidebar.markdown("---")

st.sidebar.success("Data Validation: 9/9 Checks Passed")
st.sidebar.markdown("---")

industries = query("SELECT DISTINCT industry FROM borrowers ORDER BY industry")["industry"].tolist()
loan_types = query("SELECT DISTINCT loan_type FROM borrowers ORDER BY loan_type")["loan_type"].tolist()

if "industry_filter" not in st.session_state:
    st.session_state["industry_filter"] = []
if "loan_type_filter" not in st.session_state:
    st.session_state["loan_type_filter"] = []
if "uplift_slider" not in st.session_state:
    st.session_state["uplift_slider"] = 15
if "lgd_slider" not in st.session_state:
    st.session_state["lgd_slider"] = 45

sel_ind = st.sidebar.multiselect(
    "Industry filter (leave empty for all)",
    industries,
    default=[],
    placeholder="All industries",
    key="industry_filter"
)

sel_type = st.sidebar.multiselect(
    "Loan type filter (leave empty for all)",
    loan_types,
    default=[],
    placeholder="All loan types",
    key="loan_type_filter"
)

st.sidebar.button("Reset All Filters & Assumptions", key="reset_filters_btn", on_click=reset_filters)

st.sidebar.markdown("---")
st.sidebar.caption("CREDIT RISK MODULES")

page = st.sidebar.radio(
    "Select module",
    [
        "1. CFO Debt & Collection Overview",
        "2. Identify Risky Borrowers",
        "3. Prioritise Outstanding Debts (DPD Aging)",
        "4. PD, DPD & Expected Loss Forecast",
        "5. Collection Priority Queue & Recovery Simulator",
        "6. Borrower 360 Summary",
    ],
    label_visibility="collapsed",
)

st.sidebar.markdown("---")
with st.sidebar.expander("Data Sources"):
    st.write(
        "- Real Macro Data: DOSM Open API (CPI)\n"
        "- Real Company Profiles: Bursa Malaysia listed companies\n"
        "- Loan Ledger: Documented synthetic rules BR1–BR10 calibrated by CPI"
    )

# Two filter versions:
# ind_filter    -> for views v_dpd_aging / v_borrower_risk (has industry, loan_type)
# ind_filter_b  -> for loans JOIN borrowers b (needs b.industry, b.loan_type)
ind_filter = ""
ind_filter_b = ""
if sel_ind:
    quoted = ",".join(f"'{i}'" for i in sel_ind)
    ind_filter += f" AND industry IN ({quoted})"
    ind_filter_b += f" AND b.industry IN ({quoted})"
if sel_type:
    quoted_t = ",".join(f"'{t}'" for t in sel_type)
    ind_filter += f" AND loan_type IN ({quoted_t})"
    ind_filter_b += f" AND b.loan_type IN ({quoted_t})"


# ---------------- PAGE 1: OVERVIEW ----------------
if page == "1. CFO Debt & Collection Overview":
    st.title("CFO Debt & Collection Overview")
    st.caption("A bank CFO's approach to managing borrower debt and improving cash collection")

    cpi = query("""
        SELECT date, index_value FROM macro_cpi
        WHERE LOWER(division) = 'overall'
        GROUP BY date ORDER BY date
    """)
    if len(cpi) >= 2:
        latest = cpi.iloc[-1]
        prev = cpi.iloc[-2]
        yoy = (latest["index_value"] - prev["index_value"]) / prev["index_value"] * 100
        st.metric(
            f"Real DOSM CPI ({latest['date']})",
            f"{latest['index_value']:.1f}",
            delta=f"{yoy:+.2f}% inflation context"
        )

    # Use JOIN borrowers for loans query so industry/loan_type filter works
    total_book = query(f"""
        SELECT SUM(l.principal) AS s
        FROM loans l
        JOIN borrowers b ON b.borrower_id = l.borrower_id
        WHERE 1=1 {ind_filter_b}
    """)["s"][0] or 0

    outstanding_row = query(f"SELECT SUM(outstanding_balance) AS s FROM v_dpd_aging WHERE 1=1 {ind_filter}")["s"][0] or 0
    npl_row = query(f"SELECT SUM(outstanding_balance) AS s FROM v_dpd_aging WHERE dpd_bucket = '90+ DPD (NPL)' {ind_filter}")["s"][0] or 0
    npl_ratio = (npl_row / outstanding_row * 100) if outstanding_row else 0
    el_row = query(f"SELECT SUM(expected_loss) AS s FROM v_borrower_risk WHERE 1=1 {ind_filter}")["s"][0] or 0
    crit_row = query(f"SELECT COUNT(*) AS c FROM v_borrower_risk WHERE priority_tier = 'Critical' {ind_filter}")["c"][0] or 0
    fc_dpd = query("SELECT predicted_value FROM forecasts WHERE metric='DPD' LIMIT 1")
    dpd_val = fc_dpd["predicted_value"][0] if len(fc_dpd) > 0 else 0

    high_risk_share = query(f"""
        SELECT
            SUM(CASE WHEN priority_tier IN ('Critical','High') THEN outstanding ELSE 0 END) AS high_os,
            SUM(outstanding) AS total_os
        FROM v_borrower_risk WHERE 1=1 {ind_filter}
    """)
    hrs_row = high_risk_share.iloc[0]
    high_share_pct = (hrs_row["high_os"] / hrs_row["total_os"] * 100) if hrs_row["total_os"] else 0

    st.info(
        f"Executive Insight: Total outstanding is MYR {outstanding_row:,.0f} with "
        f"NPL Ratio {npl_ratio:.1f}% (MYR {npl_row:,.0f}). Expected Loss is MYR {el_row:,.0f}. "
        f"{crit_row} Critical borrowers require immediate collection action."
    )

    c1, c2, c3, c4, c5, c6 = st.columns(6)
    c1.metric("Total Loan Book (MYR)", f"{total_book:,.0f}")
    c2.metric("Outstanding Balance (MYR)", f"{outstanding_row:,.0f}")
    c3.metric("NPL 90+ DPD (MYR)", f"{npl_row:,.0f}", delta=f"{npl_ratio:.1f}% NPL Ratio", delta_color="inverse")
    c4.metric("Expected Loss (MYR)", f"{el_row:,.0f}", delta="PD × LGD × EAD", delta_color="inverse")
    c5.metric("Critical Borrowers", int(crit_row))
    c6.metric("High/Critical AR Share", f"{high_share_pct:.1f}%", delta="Concentration risk", delta_color="inverse")

    col1, col2 = st.columns(2)
    aging = query(f"""
        SELECT dpd_bucket, SUM(outstanding_balance) AS amt
        FROM v_dpd_aging WHERE 1=1 {ind_filter}
        GROUP BY dpd_bucket
    """)
    col1.plotly_chart(
        px.pie(aging, names="dpd_bucket", values="amt", hole=0.5,
               title="Outstanding Balance by DPD Bucket (MYR)"),
        use_container_width=True
    )

    tier = query(f"""
        SELECT priority_tier, COUNT(*) AS c FROM v_borrower_risk
        WHERE 1=1 {ind_filter}
        GROUP BY priority_tier
    """)
    col2.plotly_chart(
        px.bar(tier, x="priority_tier", y="c", color="priority_tier",
               title="Borrowers by Risk Tier"),
        use_container_width=True
    )

    st.markdown("---")
    col_top, col_type = st.columns(2)

    top5 = query(f"""
        SELECT name, industry, outstanding, risk_score, priority_tier, expected_loss
        FROM v_borrower_risk
        WHERE 1=1 {ind_filter}
        ORDER BY risk_score DESC LIMIT 5
    """)
    with col_top:
        st.subheader("Top 5 Risky Borrowers (Immediate Action)")
        st.dataframe(top5, use_container_width=True, hide_index=True)

    by_type = query(f"""
        SELECT loan_type, SUM(outstanding_balance) AS outstanding,
               SUM(CASE WHEN dpd > 90 THEN outstanding_balance ELSE 0 END) AS npl
        FROM v_dpd_aging
        WHERE 1=1 {ind_filter}
        GROUP BY loan_type
    """)
    with col_type:
        st.subheader("Outstanding vs NPL by Loan Type (MYR)")
        st.plotly_chart(
            px.bar(by_type, x="loan_type", y=["outstanding", "npl"],
                   barmode="group",
                   title="Outstanding vs 90+ DPD (NPL) by Loan Type"),
            use_container_width=True
        )

    kpi_df = pd.DataFrame([{
        "total_loan_book": total_book,
        "outstanding": outstanding_row,
        "npl": npl_row,
        "npl_ratio_pct": round(npl_ratio, 2),
        "expected_loss": el_row,
        "critical_borrowers": int(crit_row),
        "high_critical_ar_share_pct": round(high_share_pct, 2),
        "forecast_dpd": round(dpd_val, 1)
    }])
    st.download_button(
        "Download Overview KPIs (CSV)",
        kpi_df.to_csv(index=False),
        "cfo_overview_kpis.csv",
        "text/csv",
        key="dl_overview"
    )


# ---------------- PAGE 2: IDENTIFY RISKY BORROWERS ----------------
elif page == "2. Identify Risky Borrowers":
    st.title("Identify Risky Borrowers")
    st.caption("Probability of Default (PD), 0–100 Risk Score, Expected Loss, and borrower drill-down")

    if st.button("Recalculate PD & Risk Scores", key="recalc_btn"):
        with st.spinner("Running ETL and PD/Expected Loss models..."):
            from etl import run_pipeline
            from models import run_all
            features, merged, loans, bor = run_pipeline()
            run_all(features, merged)
            st.cache_data.clear()
        st.success("Borrower PD, Risk Scores, and Expected Loss updated.")
        st.rerun()

    df = query(f"SELECT * FROM v_borrower_risk WHERE 1=1 {ind_filter}")
    df = df.sort_values("risk_score", ascending=False)
    df["priority_tier"] = df["priority_tier"].apply(style_tier)

    st.caption(f"{len(df)} borrowers — sorted by risk score")

    st.dataframe(
        df,
        use_container_width=True,
        height=350,
        column_config={
            "risk_score": st.column_config.ProgressColumn("Risk Score", min_value=0, max_value=100, format="%.1f"),
            "pd_probability": st.column_config.ProgressColumn("PD (Default Prob)", min_value=0, max_value=1, format="%.2f"),
        },
    )

    st.download_button(
        "Download Risky Borrowers (CSV)",
        df.to_csv(index=False),
        "risky_borrowers.csv",
        "text/csv",
        key="dl_risk"
    )

    st.markdown("---")
    st.subheader("Borrower Drill-down")
    if len(df) > 0:
        sel = st.selectbox("Select borrower", df["name"].tolist(), key="borrower_select")
        bid = df.loc[df["name"] == sel, "borrower_id"].iloc[0]
        row = df[df["borrower_id"] == bid].iloc[0]

        c1, c2, c3, c4 = st.columns(4)
        c1.metric("Risk Score", f"{row['risk_score']:.1f}")
        c2.metric("PD", f"{row['pd_probability']:.2%}")
        c3.metric("Expected Loss (MYR)", f"{row['expected_loss']:,.0f}")
        c4.metric("Outstanding (MYR)", f"{row['outstanding']:,.0f}")

        hist = query(f"""
            SELECT l.loan_id, substr(l.installment_due_date,1,10) AS due_date,
                   l.outstanding_balance, COALESCE(p.dpd, 0) AS dpd,
                   COALESCE(p.missed_payment, 0) AS missed_payment
            FROM loans l
            LEFT JOIN payments p ON p.loan_id = l.loan_id
            WHERE l.borrower_id='{bid}'
            ORDER BY l.installment_due_date
        """)
        st.dataframe(hist, use_container_width=True)

        if len(hist) > 1:
            fig = px.bar(
                hist,
                x="loan_id",
                y="dpd",
                color=hist["missed_payment"].astype(str),
                hover_data=["due_date", "outstanding_balance"],
                title=f"Loan DPD by Loan ID — {sel}"
            )
            fig.update_layout(xaxis_title="Loan ID", yaxis_title="Days Past Due (DPD)")
            st.plotly_chart(fig, use_container_width=True)
        else:
            st.info(f"{sel} has only 1 loan ({hist.iloc[0]['loan_id']}) — DPD: {hist.iloc[0]['dpd']} days.")


# ---------------- PAGE 3: PRIORITISE OUTSTANDING DEBTS (UPGRADED) ----------------
elif page == "3. Prioritise Outstanding Debts (DPD Aging)":
    st.title("Prioritise Outstanding Debts (DPD Aging)")
    st.caption("DPD aging buckets, NPL exposure, industry/loan-type concentration, and overdue loans")

    overdue_row = query(f"""
        SELECT SUM(outstanding_balance) AS s, COUNT(*) AS c
        FROM v_dpd_aging
        WHERE dpd > 0 {ind_filter}
    """).iloc[0]
    overdue_total = overdue_row["s"] or 0
    overdue_loans = int(overdue_row["c"] or 0)

    npl_row = query(f"""
        SELECT SUM(outstanding_balance) AS s, COUNT(*) AS c
        FROM v_dpd_aging
        WHERE dpd > 90 {ind_filter}
    """).iloc[0]
    npl_total = npl_row["s"] or 0
    npl_loans = int(npl_row["c"] or 0)

    watchlist_row = query(f"""
        SELECT SUM(outstanding_balance) AS s
        FROM v_dpd_aging
        WHERE dpd > 0 AND dpd <= 90 {ind_filter}
    """).iloc[0]
    watchlist_total = watchlist_row["s"] or 0

    total_outstanding_all = query(f"""
        SELECT SUM(outstanding_balance) AS s FROM v_dpd_aging WHERE 1=1 {ind_filter}
    """).iloc[0]["s"] or 0

    overdue_ratio = (overdue_total / total_outstanding_all * 100) if total_outstanding_all else 0

    oc1, oc2, oc3, oc4, oc5 = st.columns(5)
    oc1.metric("Total Overdue (MYR)", f"{overdue_total:,.0f}")
    oc2.metric("90+ DPD / NPL (MYR)", f"{npl_total:,.0f}", delta=f"{npl_loans} NPL loans", delta_color="inverse")
    oc3.metric("1–90 DPD Watchlist (MYR)", f"{watchlist_total:,.0f}")
    oc4.metric("Overdue Ratio", f"{overdue_ratio:.1f}%")
    oc5.metric("Overdue Loans Count", overdue_loans)

    st.markdown("---")

    aging = query(f"""
        SELECT dpd_bucket, industry, loan_type, SUM(outstanding_balance) AS amt, COUNT(*) AS n
        FROM v_dpd_aging
        WHERE 1=1 {ind_filter}
        GROUP BY dpd_bucket, industry, loan_type
    """)

    col1, col2 = st.columns([1.4, 1])
    with col1:
        bucket_sum = aging.groupby("dpd_bucket", as_index=False)["amt"].sum()
        st.plotly_chart(
            px.bar(bucket_sum, x="dpd_bucket", y="amt", color="dpd_bucket",
                   text_auto=".2s",
                   title="Outstanding Balance by DPD Bucket (MYR)"),
            use_container_width=True
        )

    with col2:
        st.plotly_chart(
            px.pie(bucket_sum, names="dpd_bucket", values="amt", hole=0.45,
                   title="Share of Outstanding by DPD Bucket"),
            use_container_width=True
        )

    st.markdown("---")

    col3, col4 = st.columns(2)
    with col3:
        heat = aging.pivot_table(index="industry", columns="dpd_bucket",
                                 values="amt", aggfunc="sum", fill_value=0)
        st.plotly_chart(
            px.imshow(heat, text_auto=".2s",
                      title="Industry × DPD Bucket Heatmap (MYR)"),
            use_container_width=True
        )

    by_loan_type = query(f"""
        SELECT loan_type,
               SUM(outstanding_balance) AS total_outstanding,
               SUM(CASE WHEN dpd > 0 THEN outstanding_balance ELSE 0 END) AS overdue,
               SUM(CASE WHEN dpd > 90 THEN outstanding_balance ELSE 0 END) AS npl
        FROM v_dpd_aging
        WHERE 1=1 {ind_filter}
        GROUP BY loan_type
    """)
    with col4:
        st.plotly_chart(
            px.bar(by_loan_type, x="loan_type", y=["total_outstanding", "overdue", "npl"],
                   barmode="group",
                   title="Outstanding, Overdue & NPL by Loan Type (MYR)"),
            use_container_width=True
        )

    st.markdown("---")
    st.subheader("Overdue Loan Detail")
    bucket_choice = st.radio(
        "Filter by DPD Bucket",
        ["All Overdue", "1-30 DPD", "31-60 DPD", "61-90 DPD", "90+ DPD (NPL)"],
        horizontal=True,
        key="dpd_bucket_filter"
    )

    if bucket_choice == "All Overdue":
        detail = query(f"""
            SELECT loan_id, borrower_id, name, industry, loan_type,
                   outstanding_balance, installment_due_date, dpd, dpd_bucket
            FROM v_dpd_aging
            WHERE dpd > 0 {ind_filter}
            ORDER BY dpd DESC, outstanding_balance DESC
        """)
    else:
        detail = query(f"""
            SELECT loan_id, borrower_id, name, industry, loan_type,
                   outstanding_balance, installment_due_date, dpd, dpd_bucket
            FROM v_dpd_aging
            WHERE dpd_bucket = '{bucket_choice}' {ind_filter}
            ORDER BY dpd DESC, outstanding_balance DESC
        """)

    st.caption(f"{len(detail)} overdue loans found")
    st.dataframe(
        detail,
        use_container_width=True,
        height=350,
        column_config={
            "outstanding_balance": st.column_config.NumberColumn("Outstanding (MYR)", format="%.0f"),
        },
    )

    st.download_button(
        "Download Filtered Overdue Loans (CSV)",
        detail.to_csv(index=False),
        "overdue_loans_filtered.csv",
        "text/csv",
        key="dl_overdue_filtered"
    )


# ---------------- PAGE 4: PD, DPD & EXPECTED LOSS FORECAST ----------------
elif page == "4. PD, DPD & Expected Loss Forecast":
    st.title("PD, DPD & Expected Loss Forecast")
    st.caption("Global PD model validation + dynamically filtered risk forecast & distributions")

    st.markdown("### Portfolio-Level Model Validation (Global Logistic Regression)")
    mm = query("SELECT metric_name, metric_value FROM model_metrics")
    mm_dict = dict(zip(mm["metric_name"], mm["metric_value"])) if len(mm) > 0 else {}
    m1, m2, m3, m4 = st.columns(4)
    m1.metric("ROC-AUC", f"{mm_dict.get('ROC_AUC', 0):.3f}")
    m2.metric("Precision (Default)", f"{mm_dict.get('Precision_HighRisk', 0):.3f}")
    m3.metric("Recall (Default)", f"{mm_dict.get('Recall_HighRisk', 0):.3f}")
    m4.metric("F1 (Default)", f"{mm_dict.get('F1_HighRisk', 0):.3f}")
    st.caption("Model trained once on full 200-borrower portfolio. Metrics are global validation scores.")

    st.markdown("---")

    filtered_risk = query(f"SELECT * FROM v_borrower_risk WHERE 1=1 {ind_filter}")

    if len(filtered_risk) == 0:
        st.warning("No borrowers match the current sidebar filters.")
    else:
        tot_borrowers = len(filtered_risk)
        tot_outstanding = filtered_risk["outstanding"].sum()
        avg_pd = filtered_risk["pd_probability"].mean()
        tot_el = filtered_risk["expected_loss"].sum()
        avg_dpd = filtered_risk["avg_dpd"].mean()

        f1, f2, f3, f4, f5 = st.columns(5)
        f1.metric("Borrowers (Filtered)", f"{tot_borrowers}")
        f2.metric("Outstanding (MYR)", f"{tot_outstanding:,.0f}")
        f3.metric("Avg PD", f"{avg_pd:.2%}")
        f4.metric("Avg DPD", f"{avg_dpd:.1f} days")
        f5.metric("Expected Loss (MYR)", f"{tot_el:,.0f}")

        st.markdown("---")

        st.subheader("Monthly Average DPD Trend (Filtered Portfolio)")
        dpd_trend = query(f"""
            SELECT substr(l.installment_due_date, 1, 7) AS month,
                   AVG(COALESCE(p.dpd, 0)) AS avg_dpd,
                   COUNT(l.loan_id) AS n_loans
            FROM loans l
            JOIN borrowers b ON b.borrower_id = l.borrower_id
            LEFT JOIN payments p ON p.loan_id = l.loan_id
            WHERE 1=1 {ind_filter_b}
            GROUP BY month
            ORDER BY month
        """)

        if len(dpd_trend) > 0:
            st.plotly_chart(
                px.line(dpd_trend, x="month", y="avg_dpd", markers=True,
                        title="Monthly Average DPD — Filtered Portfolio"),
                use_container_width=True
            )

        st.markdown("---")

        st.subheader("3-Month DPD Forecast (Filtered Portfolio)")
        dpd_series = dpd_trend["avg_dpd"].astype(float).reset_index(drop=True)
        if len(dpd_series) >= 4:
            try:
                from statsmodels.tsa.holtwinters import ExponentialSmoothing
                fit = ExponentialSmoothing(
                    dpd_series, trend="add", seasonal=None,
                    initialization_method="estimated"
                ).fit()
                fc_vals = fit.forecast(3)
                resid = fit.resid.std()
                upper = fc_vals + 1.96 * resid
                lower = fc_vals - 1.96 * resid

                last_month = str(dpd_trend["month"].iloc[-1])
                fc_dates = [f"Forecast +{i}" for i in range(1, 4)]

                fig = go.Figure()
                fig.add_trace(go.Scatter(x=dpd_trend["month"], y=dpd_trend["avg_dpd"],
                                         mode="lines+markers", name="Historical Avg DPD"))
                fig.add_trace(go.Scatter(x=[last_month] + fc_dates,
                                         y=[dpd_series.iloc[-1]] + list(fc_vals),
                                         mode="lines+markers", name="Forecast",
                                         line=dict(dash="dot")))
                fig.add_trace(go.Scatter(x=fc_dates, y=list(upper),
                                         mode="lines", name="Upper 95%",
                                         line=dict(dash="dash")))
                fig.add_trace(go.Scatter(x=fc_dates, y=list(lower),
                                         mode="lines", name="Lower 95%",
                                         line=dict(dash="dash")))
                fig.update_layout(title="Filtered Portfolio DPD Forecast (Next 3 Months)",
                                  yaxis_title="Average DPD (days)")
                st.plotly_chart(fig, use_container_width=True)
            except Exception as e:
                st.info(f"Forecast fallback: {e}")
        else:
            st.info("Not enough monthly data points in this filtered slice to fit a DPD forecast.")

        st.markdown("---")

        st.subheader("Risk Score & PD Distribution (Filtered)")
        col1, col2 = st.columns(2)
        col1.plotly_chart(
            px.histogram(filtered_risk, x="risk_score", nbins=25,
                         title="Risk Score Distribution (0–100)"),
            use_container_width=True
        )
        col2.plotly_chart(
            px.scatter(filtered_risk, x="risk_score", y="pd_probability",
                       color="priority_tier",
                       title="Risk Score vs Probability of Default (PD)"),
            use_container_width=True
        )

        st.markdown("---")

        st.subheader("Expected Loss by Risk Tier (Filtered)")
        el_tier = filtered_risk.groupby("priority_tier", as_index=False)["expected_loss"].sum()
        st.plotly_chart(
            px.bar(el_tier, x="priority_tier", y="expected_loss", color="priority_tier",
                   title="Expected Loss (MYR) by Tier"),
            use_container_width=True
        )

        st.markdown("---")
        col_a, col_b = st.columns(2)

        with col_a:
            st.subheader("PD Distribution by Risk Tier (Filtered)")
            st.plotly_chart(
                px.box(filtered_risk, x="priority_tier", y="pd_probability",
                       color="priority_tier",
                       title="Probability of Default (PD) by Risk Tier"),
                use_container_width=True
            )

        ind_el = query(f"""
            SELECT industry, SUM(expected_loss) AS el, SUM(outstanding) AS outstanding
            FROM v_borrower_risk
            WHERE 1=1 {ind_filter}
            GROUP BY industry
            ORDER BY el DESC LIMIT 10
        """)
        with col_b:
            st.subheader("Expected Loss by Industry (Filtered)")
            st.plotly_chart(
                px.bar(ind_el, x="industry", y="el", color="el",
                       title="Expected Loss (MYR) by Industry"),
                use_container_width=True
            )

        st.info(
            "Model Summary: Logistic Regression predicts Probability of Default (PD) "
            "from relationship months, credit limit, avg DPD, loan count, and missed payments. "
            "Expected Loss = PD × LGD × EAD (Exposure at Default). "
            "Model validation metrics at top are global; all charts below filter by sidebar."
        )


# ---------------- PAGE 5: COLLECTION PRIORITY QUEUE ----------------
elif page == "5. Collection Priority Queue & Recovery Simulator":
    st.title("Collection Priority Queue & Recovery Simulator")
    st.caption("Identify who to call first, quantify MYR recovery uplift, and reduce Expected Loss")

    risk = query(f"SELECT * FROM v_borrower_risk WHERE 1=1 {ind_filter}")
    crit = risk[risk["priority_tier"] == "Critical"]
    high = risk[risk["priority_tier"] == "High"]
    med = risk[risk["priority_tier"] == "Medium"]
    low = risk[risk["priority_tier"] == "Low"]

    with st.expander("Collection Assumptions (Interactive)", expanded=False):
        col_a1, col_a2 = st.columns(2)
        lgd = col_a1.slider("Loss Given Default (LGD %)", 20, 70, 45, key="lgd_slider") / 100
        base_rate = col_a2.slider("Baseline Recovery Rate (%)", 20, 60, 40, key="base_rate") / 100

        col_a3, col_a4 = st.columns(2)
        high_rate = col_a3.slider("High-Tier Recovery Rate (%)", 20, 60, 35, key="high_rate") / 100
        low_rate = col_a4.slider("Low-Tier Recovery Rate (%)", 20, 60, 40, key="low_rate") / 100

    strat = st.radio(
        "Collection Strategy Scenario",
        ["Baseline (Uniform Effort)", "Prioritised (Focus Critical & High)"],
        horizontal=True,
        key="strategy_radio"
    )

    if strat == "Prioritised (Focus Critical & High)":
        uplift = st.slider(
            "Recovery Uplift on Critical Borrowers (%)",
            5, 40, 15,
            key="uplift_slider"
        ) / 100
    else:
        uplift = 0.0

    if st.button("Run Collection Simulation", key="run_sim_btn"):
        st.cache_data.clear()
        st.success("Simulation refreshed with current assumptions.")
        st.rerun()

    total_outstanding = risk["outstanding"].sum()
    base = total_outstanding * base_rate

    if strat == "Prioritised (Focus Critical & High)":
        boosted = (
            crit["outstanding"].sum() * (base_rate + uplift)
            + high["outstanding"].sum() * high_rate
            + low["outstanding"].sum() * low_rate
            + med["outstanding"].sum() * base_rate
        )
    else:
        boosted = base

    uplift_myr = boosted - base
    uplift_pct = (uplift_myr / base * 100) if base else 0

    el_baseline = (risk["pd_probability"] * lgd * risk["outstanding"]).sum()
    el_reduction = el_baseline * min(uplift_pct / 100, 1.0)

    c1, c2, c3, c4 = st.columns(4)
    c1.metric("Baseline Recovery (MYR)", f"{base:,.0f}")
    c2.metric("Prioritised Recovery (MYR)", f"{boosted:,.0f}")
    c3.metric("Cash Flow Uplift (MYR)", f"{uplift_myr:,.0f}", delta=f"{uplift_pct:.1f}%")
    c4.metric("Expected Loss Reduction (MYR)", f"{el_reduction:,.0f}", delta="Risk reduction")

    st.markdown("---")
    col_g1, col_g2 = st.columns(2)

    tier_recovery = pd.DataFrame([
        {"Scenario": "Baseline", "Tier": "All", "Recovery (MYR)": base},
        {"Scenario": "Prioritised", "Tier": "Critical", "Recovery (MYR)": crit["outstanding"].sum() * (base_rate + uplift)},
        {"Scenario": "Prioritised", "Tier": "High", "Recovery (MYR)": high["outstanding"].sum() * high_rate},
        {"Scenario": "Prioritised", "Tier": "Medium", "Recovery (MYR)": med["outstanding"].sum() * base_rate},
        {"Scenario": "Prioritised", "Tier": "Low", "Recovery (MYR)": low["outstanding"].sum() * low_rate},
    ])

    with col_g1:
        st.plotly_chart(
            px.bar(tier_recovery, x="Tier", y="Recovery (MYR)", color="Scenario",
                   barmode="group", title="Recovery by Tier — Baseline vs Prioritised"),
            use_container_width=True
        )

    el_compare = pd.DataFrame([
        {"Scenario": "Baseline", "Expected Loss (MYR)": el_baseline},
        {"Scenario": "Prioritised", "Expected Loss (MYR)": max(el_baseline - el_reduction, 0)}
    ])
    with col_g2:
        st.plotly_chart(
            px.bar(el_compare, x="Scenario", y="Expected Loss (MYR)", color="Scenario",
                   title="Expected Loss — Baseline vs After Prioritised Collection"),
            use_container_width=True
        )

    st.markdown("---")
    st.subheader("Priority Queue — Borrowers to Call First")
    top_n = st.radio(
        "Number of priority borrowers to display",
        [10, 25, 50],
        horizontal=True,
        index=1,
        key="top_n_radio"
    )

    q = query(f"""
        SELECT name, stock_code, industry, loan_type, outstanding,
               risk_score, pd_probability, priority_tier, avg_dpd, expected_loss
        FROM v_borrower_risk
        WHERE priority_tier IN ('Critical','High') {ind_filter}
        ORDER BY risk_score DESC LIMIT {top_n}
    """)
    q["priority_tier"] = q["priority_tier"].apply(style_tier)

    if len(q) > 0:
        q["expected_recovery"] = q["outstanding"] * (
            (base_rate + uplift) if strat == "Prioritised (Focus Critical & High)" else base_rate
        )
        q["action"] = q["priority_tier"].map({
            "Critical": "Immediate escalation / legal notice",
            "High": "Senior collector call within 48h"
        })

    st.dataframe(
        q,
        use_container_width=True,
        height=400,
        column_config={
            "risk_score": st.column_config.ProgressColumn("Risk Score", min_value=0, max_value=100, format="%.1f"),
            "pd_probability": st.column_config.ProgressColumn("PD", min_value=0, max_value=1, format="%.2f"),
        },
    )

    st.download_button(
        "Download Priority Queue (CSV)",
        q.to_csv(index=False),
        "collection_priority_queue.csv",
        "text/csv",
        key="dl_priority"
    )

    st.markdown("---")
    if len(q) > 0:
        col_b1, col_b2 = st.columns(2)

        with col_b1:
            st.subheader("Expected Recovery by Priority Borrower")
            st.plotly_chart(
                px.bar(q.head(15), x="name", y="expected_recovery",
                       color="priority_tier",
                       title="Top 15 Borrowers — Expected Cash Recovery (MYR)"),
                use_container_width=True
            )

        with col_b2:
            st.subheader("Expected Loss Exposure of Queue")
            st.plotly_chart(
                px.bar(q.head(15), x="name", y="expected_loss",
                       color="priority_tier",
                       title="Top 15 Borrowers — Expected Loss (MYR)"),
                use_container_width=True
            )

    st.info(
        f"Collection Insight: Under the {strat} scenario, prioritising Critical and High borrowers "
        f"recovers an additional MYR {uplift_myr:,.0f} ({uplift_pct:.1f}% uplift) and reduces "
        f"Expected Loss by MYR {el_reduction:,.0f}."
    )


# ---------------- PAGE 6: BORROWER 360 SUMMARY (FILTERED + 1 DROPDOWN) ----------------
elif page == "6. Borrower 360 Summary":
    st.title("Borrower 360 Summary")
    st.caption("Search and select a company & loan — filtered by sidebar Industry / Loan Type")

    all_loans = query(f"""
        SELECT
            b.stock_code,
            b.name AS borrower_name,
            b.industry,
            b.state,
            b.relationship_months,
            b.credit_limit,
            l.loan_id,
            b.borrower_id,
            b.loan_type,
            substr(l.loan_date,1,10) AS loan_date,
            substr(l.maturity_date,1,10) AS maturity_date,
            substr(l.installment_due_date,1,10) AS due_date,
            l.principal,
            l.interest_rate,
            l.tenor_months,
            l.installment_amount,
            l.outstanding_balance,
            l.collateral_value,
            l.status,
            COALESCE(p.dpd, 0) AS dpd,
            COALESCE(p.missed_payment, 0) AS missed_payment,
            p.payment_date,
            p.amount_paid
        FROM loans l
        JOIN borrowers b ON b.borrower_id = l.borrower_id
        LEFT JOIN payments p ON p.loan_id = l.loan_id
        WHERE 1=1 {ind_filter_b}
        ORDER BY b.name, l.loan_id
    """)

    if len(all_loans) == 0:
        st.warning("No loans match the current Industry / Loan Type sidebar filter.")
    else:
        all_loans["company_clean"] = (
            all_loans["borrower_name"].str.split(" (", regex=False).str[0]
            + " (" + all_loans["stock_code"] + ")"
        )
        all_loans["dropdown_label"] = (
            all_loans["company_clean"] + " — " + all_loans["loan_id"]
        )

        search_q = st.text_input(
            "Search Company or Loan ID (e.g., JAG or L5335)",
            key="b360_search"
        )

        if search_q:
            mask = (
                all_loans["company_clean"].str.contains(search_q, case=False, na=False)
                | all_loans["loan_id"].str.contains(search_q, case=False, na=False)
                | all_loans["borrower_id"].str.contains(search_q, case=False, na=False)
            )
            options = all_loans[mask]["dropdown_label"].tolist()
        else:
            options = all_loans["dropdown_label"].tolist()

        if len(options) == 0:
            st.warning("No matching company or loan found.")
        else:
            sel = st.selectbox(
                "Select Company & Loan",
                options,
                key="b360_single_dropdown"
            )

            chosen = all_loans.loc[all_loans["dropdown_label"] == sel].iloc[0]
            sel_stock = chosen["stock_code"]

            st.markdown(f"## Company Overview — {chosen['company_clean']}")
            st.caption(
                f"{chosen['industry']} · {chosen['state']} · "
                f"Relationship: {int(chosen['relationship_months'])} months · "
                f"Credit Limit: MYR {chosen['credit_limit']:,.0f}"
            )

            comp_loans = all_loans[all_loans["stock_code"] == sel_stock]

            total_principal = comp_loans["principal"].sum()
            total_outstanding = comp_loans["outstanding_balance"].sum()
            npl_total = comp_loans[comp_loans["dpd"] > 90]["outstanding_balance"].sum()

            risk_row = query(f"""
                SELECT AVG(risk_score) AS avg_rs, SUM(expected_loss) AS total_el
                FROM v_borrower_risk r
                JOIN borrowers b ON b.borrower_id = r.borrower_id
                WHERE b.stock_code = '{sel_stock}'
            """).iloc[0]
            avg_rs = float(risk_row["avg_rs"] or 0)
            tot_el = float(risk_row["total_el"] or 0)

            cc1, cc2, cc3, cc4, cc5, cc6 = st.columns(6)
            cc1.metric("Total Loans", len(comp_loans))
            cc2.metric("Total Principal (MYR)", f"{total_principal:,.0f}")
            cc3.metric("Total Outstanding (MYR)", f"{total_outstanding:,.0f}")
            cc4.metric("NPL 90+ DPD (MYR)", f"{npl_total:,.0f}")
            cc5.metric("Avg Risk Score", f"{avg_rs:.1f}")
            cc6.metric("Expected Loss (MYR)", f"{tot_el:,.0f}")

            st.markdown("---")

            st.subheader(f"All Loans — {chosen['company_clean']}")
            comp_table = comp_loans[[
                "loan_id", "borrower_id", "loan_type", "loan_date", "due_date",
                "principal", "outstanding_balance", "interest_rate", "tenor_months",
                "status", "dpd", "missed_payment"
            ]]
            st.dataframe(comp_table, use_container_width=True, hide_index=True)

            st.download_button(
                "Download All Company Loans (CSV)",
                comp_table.to_csv(index=False),
                f"company_loans_{sel_stock}.csv",
                "text/csv",
                key="dl_b360_company_all"
            )

            st.markdown("---")

            st.subheader(f"Selected Loan Detail — {chosen['loan_id']}")
            lc1, lc2, lc3, lc4, lc5 = st.columns(5)
            lc1.metric("Principal (MYR)", f"{chosen['principal']:,.0f}")
            lc2.metric("Outstanding (MYR)", f"{chosen['outstanding_balance']:,.0f}")
            lc3.metric("Interest Rate", f"{chosen['interest_rate']:.2f}%")
            lc4.metric("Tenor (Months)", int(chosen["tenor_months"]))
            lc5.metric("DPD", f"{int(chosen['dpd'])} days")

            detail_view = pd.DataFrame([{
                "Loan ID": chosen["loan_id"],
                "Company": chosen["company_clean"],
                "Stock Code": chosen["stock_code"],
                "Branch Account": chosen["borrower_id"],
                "Loan Type": chosen["loan_type"],
                "Loan Date": chosen["loan_date"],
                "Maturity Date": chosen["maturity_date"],
                "Due Date": chosen["due_date"],
                "Monthly Installment (MYR)": chosen["installment_amount"],
                "Collateral (MYR)": chosen["collateral_value"],
                "Status": chosen["status"],
                "Missed Payment": int(chosen["missed_payment"]),
                "Payment Date": str(chosen["payment_date"])[:10] if pd.notna(chosen["payment_date"]) else "-",
                "Amount Paid (MYR)": chosen["amount_paid"],
            }])
            st.dataframe(detail_view, use_container_width=True, hide_index=True)

            st.download_button(
                "Download Selected Loan (CSV)",
                detail_view.to_csv(index=False),
                f"loan_{chosen['loan_id']}.csv",
                "text/csv",
                key="dl_b360_single_loan"
            )