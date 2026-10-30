CREATE TABLE IF NOT EXISTS pipeline_runs (
    run_id          TEXT PRIMARY KEY,
    started_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    model           TEXT,
    files_processed INT,
    avg_latency_s   NUMERIC(8, 2)
);

CREATE TABLE IF NOT EXISTS invoices (
    file_name        TEXT PRIMARY KEY,
    run_id           TEXT REFERENCES pipeline_runs (run_id),
    invoice_number   TEXT,
    invoice_date     DATE,
    due_date         DATE,
    vendor_name      TEXT,
    vendor_tax_id    TEXT,
    customer_name    TEXT,
    currency         TEXT,
    subtotal         NUMERIC(14, 3),
    tax_rate         NUMERIC(5, 4),
    tax_amount       NUMERIC(14, 3),
    total            NUMERIC(14, 3),
    ocr_confidence   NUMERIC(5, 1),
    llm_latency_s    NUMERIC(8, 2),
    extraction_error TEXT,
    status           TEXT NOT NULL CHECK (status IN ('valid', 'needs_review', 'rejected')),
    quality_score    INT,
    processed_at     TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS invoice_lines (
    id          BIGSERIAL PRIMARY KEY,
    file_name   TEXT REFERENCES invoices (file_name) ON DELETE CASCADE,
    line_no     INT,
    description TEXT,
    quantity    NUMERIC(12, 3),
    unit_price  NUMERIC(14, 3),
    amount      NUMERIC(14, 3)
);

CREATE TABLE IF NOT EXISTS validation_issues (
    id        BIGSERIAL PRIMARY KEY,
    file_name TEXT REFERENCES invoices (file_name) ON DELETE CASCADE,
    rule      TEXT,
    severity  TEXT,
    message   TEXT
);

CREATE INDEX IF NOT EXISTS idx_invoices_vendor ON invoices (vendor_name);
CREATE INDEX IF NOT EXISTS idx_invoices_date ON invoices (invoice_date);

-- Précision de l'extraction par champ (écrite par scripts/evaluate.py), lue par Power BI
CREATE TABLE IF NOT EXISTS model_evaluation (
    model        TEXT NOT NULL,
    field        TEXT NOT NULL,
    pdf_type     TEXT NOT NULL CHECK (pdf_type IN ('native', 'scanned', 'all')),
    accuracy     NUMERIC(5, 4),
    evaluated_at TIMESTAMPTZ NOT NULL DEFAULT now(),
    PRIMARY KEY (model, field, pdf_type)
);
