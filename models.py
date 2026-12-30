import sqlite3
import numpy as np
import pandas as pd
from datetime import date
from sklearn.linear_model import LogisticRegression
from sklearn.model_selection import train_test_split
from sklearn.metrics import roc_auc_score, classification_report, confusion_matrix
from sklearn.preprocessing import StandardScaler
from statsmodels.tsa.holtwinters import ExponentialSmoothing

DB = "finance.db"


def train_pd_model(features):
    df = features.copy()
    df["is_default"] = (df["missed_rate"] > 0.30).astype(int)
    if df["is_default"].nunique() < 2:
        df["is_default"] = (df["missed_rate"] > df["missed_rate"].median()).astype(int)
    if df["is_default"].nunique() < 2:
        df["is_default"] = (df["avg_dpd"] > df["avg_dpd"].median()).astype(int)

    feats = ["relationship_months", "credit_limit", "avg_dpd", "total_loans", "missed_payments"]
    X = df[feats].values
    y = df["is_default"].values

    Xtr, Xte, ytr, yte = train_test_split(X, y, test_size=0.2, random_state=42, stratify=y)
    scaler = StandardScaler().fit(Xtr)
    model = LogisticRegression(max_iter=1000)
    model.fit(scaler.transform(Xtr), ytr)

    proba = model.predict_proba(scaler.transform(Xte))[:, 1]
    auc = roc_auc_score(yte, proba)
    cm = confusion_matrix(yte, (proba > 0.5).astype(int))
    report = classification_report(yte, (proba > 0.5).astype(int), output_dict=True)

    df["pd_probability"] = model.predict_proba(scaler.transform(X))[:, 1]

    metrics = {
        "auc": auc,
        "confusion_matrix": cm.tolist(),
        "report": report,
        "feature_names": feats,
        "coefficients": model.coef_[0].tolist(),
    }
    return model, scaler, df, metrics


def compute_risk_score(df):
    df = df.copy()

    def norm(s):
        rng = s.max() - s.min()
        return (s - s.min()) / (rng if rng > 0 else 1)

    df["s_dpd"] = norm(df["avg_dpd"]) * 0.35
    df["s_missed"] = norm(df["missed_rate"]) * 0.25
    df["s_rel"] = (1 - norm(df["relationship_months"])) * 0.15
    df["s_loans"] = norm(df["total_loans"]) * 0.10
    df["s_exposure"] = norm(df["outstanding"]) * 0.15

    raw = df[["s_dpd", "s_missed", "s_rel", "s_loans", "s_exposure"]].sum(axis=1)
    df["risk_score"] = (norm(raw) * 100).round(1)

    df["priority_tier"] = pd.cut(
        df["risk_score"],
        bins=[-1, 25, 50, 75, 100],
        labels=["Low", "Medium", "High", "Critical"]
    )
    return df


def compute_expected_loss(df, lgd=0.45):
    df = df.copy()
    ead = df["outstanding"].astype(float)
    pd_val = df["pd_probability"].astype(float)
    df["expected_loss"] = (pd_val * lgd * ead).round(2)
    return df


def forecast_dpd(merged, periods=3):
    m = merged.copy()
    m["month"] = pd.to_datetime(m["installment_due_date"]).dt.to_period("M")
    monthly = m.groupby("month").agg(avg_dpd=("dpd", "mean")).reset_index()
    series = monthly["avg_dpd"].astype(float).reset_index(drop=True)

    if len(series) < 4:
        fc = pd.Series([series.mean()] * periods)
        out = pd.DataFrame({
            "metric": "DPD",
            "predicted_value": fc.values,
            "lower_bound": fc.values * 0.9,
            "upper_bound": fc.values * 1.1,
            "forecast_date": [str(monthly["month"].iloc[-1] + i + 1) for i in range(periods)],
        })
        return series, out

    try:
        fit = ExponentialSmoothing(series, trend="add", seasonal=None, initialization_method="estimated").fit()
        fc = fit.forecast(periods)
        resid = fit.resid.std()
        upper = fc + 1.96 * resid
        lower = fc - 1.96 * resid
    except Exception:
        fc = pd.Series([series.mean()] * periods)
        upper = fc * 1.1
        lower = fc * 0.9

    out = pd.DataFrame({
        "metric": "DPD",
        "predicted_value": fc.values,
        "lower_bound": lower.values,
        "upper_bound": upper.values,
        "forecast_date": [str(monthly["month"].iloc[-1] + i + 1) for i in range(periods)],
    })
    return series, out


def persist_scores(df, dpd_fc, metrics, db=DB):
    conn = sqlite3.connect(db)
    score_df = df[[
        "borrower_id", "pd_probability", "risk_score",
        "priority_tier", "expected_loss"
    ]].copy()
    score_df["score_date"] = date.today().isoformat()
    score_df["priority_tier"] = score_df["priority_tier"].astype(str)
    score_df.to_sql("risk_scores", conn, if_exists="replace", index=False)
    dpd_fc.to_sql("forecasts", conn, if_exists="replace", index=False)

    r1 = metrics["report"].get("1", {}) if isinstance(metrics["report"], dict) else {}
    metrics_df = pd.DataFrame([
        {"metric_name": "ROC_AUC", "metric_value": float(metrics["auc"])},
        {"metric_name": "Precision_HighRisk", "metric_value": float(r1.get("precision", 0))},
        {"metric_name": "Recall_HighRisk", "metric_value": float(r1.get("recall", 0))},
        {"metric_name": "F1_HighRisk", "metric_value": float(r1.get("f1-score", 0))},
    ])
    metrics_df.to_sql("model_metrics", conn, if_exists="replace", index=False)
    conn.commit()
    conn.close()


def run_all(features, merged):
    print("Training PD Logistic Regression...")
    model, scaler, df, metrics = train_pd_model(features)
    print(f"  AUC = {metrics['auc']:.3f}")

    print("Computing 0-100 Risk Scores...")
    df = compute_risk_score(df)

    print("Computing Expected Loss (PD × LGD × EAD)...")
    df = compute_expected_loss(df)

    print("Forecasting DPD...")
    series, dpd_fc = forecast_dpd(merged)

    print("Persisting to SQLite...")
    persist_scores(df, dpd_fc, metrics)
    return df, metrics, series, dpd_fc


if __name__ == "__main__":
    from etl import run_pipeline
    features, merged, loans, bor = run_pipeline()
    df, metrics, series, fc = run_all(features, merged)
    print("\nMetrics AUC:", metrics["auc"])
    print("\nTop 5 risky borrowers:")
    print(df.sort_values("risk_score", ascending=False)[
        ["borrower_id", "name", "risk_score", "priority_tier", "expected_loss"]
    ].head())