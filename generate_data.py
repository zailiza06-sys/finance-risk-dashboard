import random
from datetime import date, timedelta
import numpy as np
import pandas as pd
from real_data import fetch_cpi

np.random.seed(42)
random.seed(42)

REAL_COMPANIES = [
    ("SCOMNET", "SUPERCOMNET TECHNOLOGIES BHD", "HEALTH CARE"),
    ("KOTRA", "KOTRA INDUSTRIES BHD", "HEALTH CARE"),
    ("UCREST", "UCREST BERHAD", "TECHNOLOGY"),
    ("PINEAPP", "PINEAPPLE RESOURCES BHD", "TECHNOLOGY"),
    ("WILLOW", "WILLOWGLEN MSC BHD", "TECHNOLOGY"),
    ("IRIS", "IRIS CORPORATION BHD", "TECHNOLOGY"),
    ("BTECH", "BRITE-TECH BHD", "UTILITIES"),
    ("3A", "THREE-A RESOURCES BHD", "CONSUMER PRODUCTS & SERVICES"),
    ("JAG", "JAG BERHAD", "INDUSTRIAL PRODUCTS & SERVICES"),
    ("SCOPE", "SCOPE INDUSTRIES BHD", "INDUSTRIAL PRODUCTS & SERVICES"),
    ("REXT", "REXT BHD", "TECHNOLOGY"),
    ("MIKROMB", "MIKRO MSC BERHAD", "TECHNOLOGY"),
    ("SMRT", "SMRT HOLDINGS BERHAD", "TECHNOLOGY"),
    ("LUXCHEM", "LUXCHEM CORPORATION BHD", "INDUSTRIAL PRODUCTS & SERVICES"),
    ("MFLOUR", "MALAYAN FLOUR MILLS BHD", "CONSUMER PRODUCTS & SERVICES"),
    ("MHB", "MALAYSIA MARINE AND HEAVY ENG", "ENERGY"),
    ("MAYBULK", "MALAYSIAN BULK CARRIERS BHD", "TRANSPORTATION & LOGISTICS"),
    ("MSC", "MALAYSIA SMELTING CORPORATION", "INDUSTRIAL PRODUCTS & SERVICES"),
    ("MASTEEL", "MALAYSIA STEEL WORKS (KL) BHD", "INDUSTRIAL PRODUCTS & SERVICES"),
    ("MALTON", "MALTON BHD", "PROPERTY"),
    ("MANULFE", "MANULIFE HOLDINGS BERHAD", "FINANCIAL SERVICES"),
    ("MATRIX", "MATRIX CONCEPTS HOLDINGS BHD", "PROPERTY"),
    ("MBMR", "MBM RESOURCES BHD", "CONSUMER PRODUCTS & SERVICES"),
    ("MENANG", "MENANG CORPORATION (M) BHD", "PROPERTY"),
    ("MGB", "MGB BERHAD", "CONSTRUCTION"),
    ("MICROLN", "MICROLINK SOLUTIONS BHD", "TECHNOLOGY"),
    ("MIECO", "MIECO CHIPBOARD BHD", "INDUSTRIAL PRODUCTS & SERVICES"),
    ("MINETEC", "MINETECH RESOURCES BHD", "INDUSTRIAL PRODUCTS & SERVICES"),
    ("MNRB", "MNRB HOLDINGS BHD", "FINANCIAL SERVICES"),
    ("NSOP", "NEGRI SEMBILAN OIL PALMS BHD", "PLANTATION"),
    ("NTPM", "NTPM HOLDINGS BHD", "CONSUMER PRODUCTS & SERVICES"),
    ("PANSAR", "PANSAR BERHAD", "INDUSTRIAL PRODUCTS & SERVICES"),
]

STATES = ["Selangor", "Kuala Lumpur", "Johor", "Penang", "Perak", "Sabah", "Sarawak"]
LOAN_TYPES = ["SME Loan", "Corporate Loan", "Term Loan", "Working Capital Loan"]
TERMS = [12, 24, 36, 48, 60, 72, 84]


def get_cpi_multiplier():
    try:
        df = fetch_cpi()
        overall = df[df["division"].astype(str).str.lower() == "overall"] if "division" in df.columns else df
        vals = overall["index_value"].astype(float).dropna().tail(12).values
        if len(vals) < 2:
            vals = df["index_value"].astype(float).dropna().tail(12).values
        vals = np.abs(vals)
        if len(vals) < 2 or vals.max() == vals.min():
            return np.linspace(1.00, 1.25, 12)
        vals = np.resize(vals, 12)
        return 1.0 + (vals - vals.min()) / (vals.max() - vals.min() + 1e-9) * 0.25
    except Exception:
        return np.linspace(1.00, 1.22, 12)


def generate_data():
    cpi_mult = get_cpi_multiplier()

    borrowers = []
    for i in range(200):
        code, name, industry = REAL_COMPANIES[i % len(REAL_COMPANIES)]
        borrowers.append({
            "borrower_id": f"B{i+1:04d}",
            "name": f"{name} ({code}-{i+1})",
            "stock_code": code,
            "industry": industry,
            "state": random.choice(STATES),
            "relationship_months": random.randint(6, 180),
            "credit_limit": round(random.uniform(50_000, 2_000_000), 2),
            "loan_type": random.choice(LOAN_TYPES),
        })
    bor_df = pd.DataFrame(borrowers)

    loans, payments = [], []
    loan_id = 5000
    today = date.today()

    for idx_b, b in bor_df.iterrows():
        is_high_risk_borrower = (idx_b % 2 == 0)
        n_loans = random.randint(3, 6)

        for _ in range(n_loans):
            loan_id += 1
            principal = round(b["credit_limit"] * random.uniform(0.2, 1.0), 2)
            tenor = random.choice(TERMS)
            rate = round(random.uniform(4.0, 12.0), 2)
            collateral = round(principal * random.uniform(0.5, 1.5), 2) if random.random() < 0.6 else 0.0

            r = (rate / 100) / 12
            n = tenor
            if r > 0:
                installment = round(principal * (r * (1 + r) ** n) / ((1 + r) ** n - 1), 2)
            else:
                installment = round(principal / n, 2)

            loan_date = today - timedelta(days=random.randint(60, 720))
            maturity = loan_date + timedelta(days=int(tenor * 30.4))
            due_date = today - timedelta(days=random.randint(0, 150))

            if is_high_risk_borrower:
                base_late = random.uniform(0.50, 0.85)
            else:
                base_late = random.uniform(0.00, 0.20)

            if b["industry"] in ("CONSTRUCTION", "INDUSTRIAL PRODUCTS & SERVICES"):
                base_late += 0.10
            if b["relationship_months"] < 12:
                base_late += 0.08
            base_late *= cpi_mult[random.randint(0, 11)]
            base_late = min(max(base_late, 0.02), 0.95)

            is_late = random.random() < base_late
            dpd = random.randint(5, 120) if is_late else 0
            missed = 1 if is_late else 0
            status = "Closed" if random.random() < 0.15 else ("NPL" if dpd > 90 else ("Overdue" if dpd > 0 else "Current"))

            if status == "Closed":
                outstanding = 0.0
            else:
                outstanding = round(principal * random.uniform(0.25, 0.90), 2)

            loans.append({
                "loan_id": f"L{loan_id}",
                "borrower_id": b["borrower_id"],
                "loan_date": loan_date.isoformat(),
                "maturity_date": maturity.isoformat(),
                "installment_due_date": due_date.isoformat(),
                "principal": principal,
                "interest_rate": rate,
                "tenor_months": tenor,
                "installment_amount": installment,
                "outstanding_balance": outstanding,
                "collateral_value": collateral,
                "status": status,
            })

            if status != "Closed":
                payments.append({
                    "payment_id": f"P{loan_id}",
                    "loan_id": f"L{loan_id}",
                    "payment_date": due_date.isoformat(),
                    "amount_paid": 0.0 if missed else installment,
                    "dpd": dpd,
                    "missed_payment": missed,
                })

    return bor_df, pd.DataFrame(loans), pd.DataFrame(payments)


if __name__ == "__main__":
    b, l, p = generate_data()
    print(f"Borrowers: {len(b)}")
    print(f"Loans    : {len(l)}")
    print(f"Payments : {len(p)}")