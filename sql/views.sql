CREATE OR REPLACE VIEW v_invoices_bi AS
SELECT i.*,
       date_trunc('month', i.invoice_date)::date AS invoice_month,
       (i.due_date - CURRENT_DATE)               AS days_to_due,
       (SELECT count(*) FROM validation_issues v WHERE v.file_name = i.file_name) AS issue_count
FROM invoices i;

CREATE OR REPLACE VIEW v_quality_daily AS
SELECT processed_at::date                                AS day,
       count(*)                                          AS invoices,
       round(avg((status = 'valid')::int) * 100, 1)      AS valid_pct,
       round(avg(quality_score), 1)                      AS avg_quality_score,
       round(avg(ocr_confidence), 1)                     AS avg_ocr_confidence,
       round(avg(llm_latency_s), 2)                      AS avg_llm_latency_s
FROM invoices
GROUP BY 1;

CREATE OR REPLACE VIEW v_issues_by_rule AS
SELECT rule, severity, count(*) AS occurrences
FROM validation_issues
GROUP BY rule, severity;
