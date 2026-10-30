"""Étape 5 : écriture idempotente dans PostgreSQL.

Retraiter un fichier remplace ses lignes au lieu de les dupliquer : on efface les
factures du lot (ON DELETE CASCADE nettoie lignes et anomalies) puis on réécrit,
le tout dans une seule transaction (tout ou rien).
"""
import math

import pandas as pd
from sqlalchemy import text
from sqlalchemy.engine import Engine

INVOICE_COLS = ['file_name', 'invoice_number', 'invoice_date', 'due_date', 'vendor_name',
                'vendor_tax_id', 'customer_name', 'currency', 'subtotal', 'tax_rate',
                'tax_amount', 'total', 'ocr_confidence', 'llm_latency_s',
                'extraction_error', 'status', 'quality_score']
LINE_COLS = ['description', 'quantity', 'unit_price', 'amount']
ISSUE_COLS = ['file_name', 'rule', 'severity', 'message']


def _nulls(df: pd.DataFrame) -> pd.DataFrame:
    """NaN, NaT et NA deviennent None, donc NULL en base."""
    return df.astype(object).where(df.notna(), None)


def save_results(engine: Engine, run_id: str, model: str,
                 invoices: pd.DataFrame, issues: pd.DataFrame) -> int:
    """Enregistre un lot de factures validées ; renvoie le nombre de factures écrites."""
    if invoices.empty:
        return 0
    files = invoices['file_name'].tolist()
    lines = [
        {'file_name': row.file_name, 'line_no': n, **{k: item.get(k) for k in LINE_COLS}}
        for row in invoices.itertuples()
        for n, item in enumerate(row.line_items or [], start=1)
    ]
    latency = invoices['llm_latency_s'].mean()

    with engine.begin() as conn:  # une seule transaction : tout ou rien
        conn.execute(text(
            'INSERT INTO pipeline_runs (run_id, model, files_processed, avg_latency_s) '
            'VALUES (:run_id, :model, :n, :lat) '
            'ON CONFLICT (run_id) DO UPDATE SET model = EXCLUDED.model, '
            'files_processed = EXCLUDED.files_processed, avg_latency_s = EXCLUDED.avg_latency_s'),
            {'run_id': run_id, 'model': model, 'n': len(files),
             'lat': None if math.isnan(latency) else round(float(latency), 2)})
        conn.execute(text('DELETE FROM invoices WHERE file_name = ANY(:files)'), {'files': files})
        _nulls(invoices[INVOICE_COLS].assign(run_id=run_id)).to_sql(
            'invoices', conn, if_exists='append', index=False)
        if lines:
            pd.DataFrame(lines).to_sql('invoice_lines', conn, if_exists='append', index=False)
        if not issues.empty:
            issues[ISSUE_COLS].to_sql('validation_issues', conn, if_exists='append', index=False)
    return len(files)
