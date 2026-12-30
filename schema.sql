DROP VIEW IF EXISTS v_borrower_risk;
DROP VIEW IF EXISTS v_dpd_aging;
DROP TABLE IF EXISTS forecasts;
DROP TABLE IF EXISTS risk_scores;
DROP TABLE IF EXISTS model_metrics;
DROP TABLE IF EXISTS macro_cpi;
DROP TABLE IF EXISTS payments;
DROP TABLE IF EXISTS loans;
DROP TABLE IF EXISTS borrowers;

CREATE TABLE borrowers (
    borrower_id      TEXT PRIMARY KEY,
    name             TEXT NOT NULL,
    stock_code       TEXT,
    industry         TEXT,
    state            TEXT,
    relationship_months INTEGER,
    credit_limit     REAL,
    loan_type        TEXT
);

CREATE TABLE loans (
    loan_id          TEXT PRIMARY KEY,
    borrower_id      TEXT,
    loan_date        TEXT,
    maturity_date    TEXT,
    installment_due_date TEXT,
    principal        REAL,
    interest_rate    REAL,
    tenor_months     INTEGER,
    installment_amount REAL,
    outstanding_balance REAL,
    collateral_value REAL,
    status           TEXT,
    FOREIGN KEY (borrower_id) REFERENCES borrowers(borrower_id)
);

CREATE TABLE payments (
    payment_id       TEXT PRIMARY KEY,
    loan_id          TEXT,
    payment_date     TEXT,
    amount_paid      REAL,
    dpd              INTEGER,
    missed_payment   INTEGER,
    FOREIGN KEY (loan_id) REFERENCES loans(loan_id)
);

CREATE TABLE risk_scores (
    borrower_id      TEXT,
    score_date       TEXT,
    pd_probability   REAL,
    risk_score       REAL,
    priority_tier    TEXT,
    expected_loss    REAL,
    PRIMARY KEY (borrower_id, score_date)
);

CREATE TABLE forecasts (
    forecast_date    TEXT,
    metric           TEXT,
    predicted_value  REAL,
    lower_bound      REAL,
    upper_bound      REAL
);

CREATE TABLE macro_cpi (
    date             TEXT,
    division         TEXT,
    index_value      REAL,
    PRIMARY KEY (date, division)
);

CREATE TABLE model_metrics (
    metric_name      TEXT PRIMARY KEY,
    metric_value     REAL
);

CREATE INDEX idx_loan_borrower ON loans(borrower_id);
CREATE INDEX idx_loan_status   ON loans(status);
CREATE INDEX idx_pay_loan      ON payments(loan_id);

CREATE VIEW v_dpd_aging AS
SELECT
    l.loan_id,
    l.borrower_id,
    b.name,
    b.industry,
    b.state,
    b.loan_type,
    l.outstanding_balance,
    l.installment_due_date,
    CAST(julianday('now') - julianday(l.installment_due_date) AS INTEGER) AS dpd,
    CASE
        WHEN julianday('now') <= julianday(l.installment_due_date) THEN 'Current'
        WHEN julianday('now') - julianday(l.installment_due_date) <= 30 THEN '1-30 DPD'
        WHEN julianday('now') - julianday(l.installment_due_date) <= 60 THEN '31-60 DPD'
        WHEN julianday('now') - julianday(l.installment_due_date) <= 90 THEN '61-90 DPD'
        ELSE '90+ DPD (NPL)'
    END AS dpd_bucket
FROM loans l
JOIN borrowers b ON b.borrower_id = l.borrower_id
WHERE l.status != 'Closed';

CREATE VIEW v_borrower_risk AS
SELECT
    b.borrower_id,
    b.name,
    b.stock_code,
    b.industry,
    b.state,
    b.loan_type,
    b.relationship_months,
    b.credit_limit,
    COUNT(l.loan_id) AS total_loans,
    SUM(CASE WHEN l.status != 'Closed' THEN l.outstanding_balance ELSE 0 END) AS outstanding,
    AVG(COALESCE(p.dpd, 0)) AS avg_dpd,
    MAX(COALESCE(p.dpd, 0)) AS max_dpd,
    SUM(COALESCE(p.missed_payment, 0)) AS missed_payments,
    COALESCE(r.pd_probability, 0) AS pd_probability,
    COALESCE(r.risk_score, 0) AS risk_score,
    COALESCE(r.priority_tier, 'Low') AS priority_tier,
    COALESCE(r.expected_loss, 0) AS expected_loss
FROM borrowers b
LEFT JOIN loans l ON l.borrower_id = b.borrower_id
LEFT JOIN payments p ON p.loan_id = l.loan_id
LEFT JOIN risk_scores r ON r.borrower_id = b.borrower_id
GROUP BY b.borrower_id;