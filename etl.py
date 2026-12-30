import sqlite3
import pandas as pd
from generate_data import generate_data
from real_data import fetch_cpi

DB = "finance.db"


def init_database(db=DB):
    conn = sqlite3.connect(db)
    conn.executescript(open("schema.sql").read())
    conn.commit()
    conn.close()


def load_raw(bor, loans, pay, db=DB):
    conn = sqlite3.connect(db)
    for tbl in ["borrowers", "loans", "payments"]:
        conn.execute(f"DROP TABLE IF EXISTS {tbl}")
    bor.to_sql("borrowers", conn, if_exists="replace", index=False)
    loans.to_sql("loans", conn, if_exists="replace", index=False)
    pay.to_sql("payments", conn, if_exists="replace", index=False)
    conn.commit()
    conn.close()


def load_macro_data(db=DB):
    cpi = fetch_cpi()
    cpi = cpi.loc[:, ~cpi.columns.duplicated()].copy()
    cpi["index_value"] = pd.to_numeric(cpi["index_value"], errors="coerce").fillna(100.0)
    conn = sqlite3.connect(db)
    conn.execute("DROP TABLE IF EXISTS macro_cpi")
    cpi.to_sql("macro_cpi", conn, if_exists="replace", index=False)
    conn.commit()
    conn.close()
    print(f"Loaded real DOSM CPI: {len(cpi)} rows")


def fetch_and_clean(db=DB):
    conn = sqlite3.connect(db)
    loans = pd.read_sql("SELECT * FROM loans", conn)
    pay = pd.read_sql("SELECT * FROM payments", conn)
    bor = pd.read_sql("SELECT * FROM borrowers", conn)
    conn.close()

    loans["loan_date"] = pd.to_datetime(loans["loan_date"])
    loans["maturity_date"] = pd.to_datetime(loans["maturity_date"])
    loans["installment_due_date"] = pd.to_datetime(loans["installment_due_date"])
    loans["principal"] = loans["principal"].clip(lower=0)
    loans["outstanding_balance"] = loans["outstanding_balance"].clip(lower=0)
    loans.drop_duplicates(subset="loan_id", inplace=True)
    loans.dropna(subset=["borrower_id", "principal", "outstanding_balance"], inplace=True)

    merged = loans.merge(pay, on="loan_id", how="left")
    merged["dpd"] = merged["dpd"].fillna(0)
    merged["missed_payment"] = merged["missed_payment"].fillna(0)
    merged["is_delinquent"] = (merged["dpd"] > 0).astype(int)

    agg = merged.groupby("borrower_id").agg(
        total_loans=("loan_id", "count"),
        avg_dpd=("dpd", "mean"),
        max_dpd=("dpd", "max"),
        missed_rate=("is_delinquent", "mean"),
        missed_payments=("missed_payment", "sum"),
    ).reset_index()

    features = bor.merge(agg, on="borrower_id", how="left").fillna(0)

    out = loans[loans["status"] != "Closed"].groupby("borrower_id")["outstanding_balance"].sum()
    features = features.merge(
        out.rename("outstanding").reset_index(),
        on="borrower_id", how="left"
    ).fillna({"outstanding": 0})

    loans_clean = loans.copy()
    loans_clean["loan_date"] = loans_clean["loan_date"].dt.strftime("%Y-%m-%d")
    loans_clean["maturity_date"] = loans_clean["maturity_date"].dt.strftime("%Y-%m-%d")
    loans_clean["installment_due_date"] = loans_clean["installment_due_date"].dt.strftime("%Y-%m-%d")

    conn = sqlite3.connect(db)
    loans_clean.to_sql("loans", conn, if_exists="replace", index=False)
    conn.commit()
    conn.close()

    return features, merged, loans


def validate(features, merged, loans):
    checks = {
        "No duplicate loan IDs": loans["loan_id"].duplicated().sum() == 0,
        "No negative principal": (loans["principal"] < 0).sum() == 0,
        "No negative outstanding": (loans["outstanding_balance"] < 0).sum() == 0,
        "No missing borrower_id": loans["borrower_id"].isna().sum() == 0,
        "Dates parsed": str(loans["loan_date"].dtype).startswith("datetime"),
        "dpd filled": merged["dpd"].isna().sum() == 0,
        "is_delinquent 0/1": set(merged["is_delinquent"].unique()).issubset({0, 1}),
        "features has 200 rows": len(features) == 200,
        "features no NaN": features.isna().sum().sum() == 0,
    }
    print("\n" + "=" * 50)
    print("DATA CLEANING VALIDATION")
    print("=" * 50)
    for name, passed in checks.items():
        print(f"{'✓' if passed else '✗'} {name}")
    print("=" * 50)
    print(f"All passed: {all(checks.values())}")
    return all(checks.values())


def run_pipeline():
    print("Generating bank loan data (Bursa borrowers + DOSM CPI)...")
    bor, loans, pay = generate_data()
    print(f"  borrowers={len(bor)} loans={len(loans)} payments={len(pay)}")

    print("Initialising SQLite schema...")
    init_database()

    print("Loading raw data...")
    load_raw(bor, loans, pay)

    print("Loading real DOSM CPI data...")
    load_macro_data()

    print("Running data cleaning & feature engineering...")
    features, merged, loans_clean = fetch_and_clean()
    print(f"  feature rows={len(features)} merged rows={len(merged)}")

    validate(features, merged, loans_clean)
    return features, merged, loans_clean, bor


if __name__ == "__main__":
    features, merged, loans, bor = run_pipeline()
    print("\nSample cleaned borrower features:")
    print(features.head())
    print("\nPipeline complete.")