"""Évaluation de l'extraction contre la vérité terrain : précision par champ, natif vs scanné.

Usage : python scripts/evaluate.py [--pdf-dir data/processed] [--model qwen2.5:3b]
        python scripts/evaluate.py --from-csv   # recharge reports/eval.csv en base, sans LLM
Sorties : reports/eval.csv (précision par champ), reports/predictions.jsonl (détail par facture),
          table model_evaluation (lue par Power BI) si la base est joignable.
"""
import argparse
import json
from pathlib import Path

import pandas as pd
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from invoiceflow.config import settings
from invoiceflow.core.extract import build_chain, extract_invoice
from invoiceflow.core.ocr import ocr_pdf

FIELDS = ['invoice_number', 'invoice_date', 'due_date', 'vendor_name', 'vendor_tax_id',
          'customer_name', 'currency', 'subtotal', 'tax_rate', 'tax_amount', 'total']
NUMERIC = {'subtotal', 'tax_rate', 'tax_amount', 'total'}
TOL = 0.0015  # le dinar a 3 décimales : un montant arrondi au centime est compté faux


def same(field, pred, truth) -> bool:
    if pred is None:
        return False
    if field in NUMERIC:
        return abs(float(pred) - float(truth)) <= TOL
    return str(pred).strip().lower() == str(truth).strip().lower()


def same_lines(pred_lines: list, truth_lines: list) -> bool:
    """Toutes les lignes retrouvées, avec quantité et montant exacts."""
    if len(pred_lines) != len(truth_lines):
        return False
    return all(abs(p['quantity'] - t['quantity']) <= TOL and abs(p['amount'] - t['amount']) <= TOL
               for p, t in zip(pred_lines, truth_lines))


def save_to_db(report: pd.DataFrame, model: str) -> None:
    """Écrit le rapport en format long dans model_evaluation (remplace l'évaluation précédente du modèle)."""
    if not settings.database_url:
        return
    long = (report.rename(columns={'natif': 'native', 'scanne': 'scanned', 'global': 'all'})
            .rename_axis('field').reset_index()
            .melt(id_vars='field', var_name='pdf_type', value_name='accuracy')
            .assign(model=model))
    try:
        with create_engine(settings.database_url).begin() as conn:
            conn.execute(text('DELETE FROM model_evaluation WHERE model = :m'), {'m': model})
            long.to_sql('model_evaluation', conn, if_exists='append', index=False)
        print(f'model_evaluation : {len(long)} lignes écrites pour {model}')
    except OperationalError:
        print('Base non joignable : model_evaluation non mise à jour')


def main(pdf_dir: str = 'data/inbox', gt_dir: str = 'data/ground_truth', model: str | None = None) -> None:
    model = model or settings.ollama_model
    chain = build_chain(model, settings.ollama_base_url)
    rows, invoices = [], []
    gt_paths = sorted(Path(gt_dir).glob('*.json'))
    for n, gt_path in enumerate(gt_paths, 1):
        truth = json.loads(gt_path.read_text(encoding='utf-8'))
        ocr = ocr_pdf(Path(pdf_dir) / f'{gt_path.stem}.pdf')
        result = extract_invoice(chain, ocr.text)
        pred = result.invoice.model_dump(mode='json') if result.invoice else {}
        fields_ok = {f: same(f, pred.get(f), truth[f]) for f in FIELDS}
        lines_ok = same_lines(pred.get('line_items') or [], truth['line_items'])
        for f, ok in [*fields_ok.items(), ('line_items', lines_ok)]:
            rows.append({'field': f, 'scanned': truth['scanned'], 'correct': ok})
        invoices.append({'file': gt_path.stem, 'scanned': truth['scanned'], 'ocr_method': ocr.method,
                         'ocr_confidence': ocr.mean_confidence,
                         'json_valid': result.invoice is not None, 'latency_s': result.latency_s,
                         'attempts': result.attempts, 'error': result.error,
                         'wrong_fields': [f for f, ok in fields_ok.items() if not ok] + ([] if lines_ok else ['line_items']),
                         'prediction': pred})
        print(f'[{n:>2}/{len(gt_paths)}] {gt_path.stem} {result.latency_s:>5.1f} s  '
              f'erreurs: {invoices[-1]["wrong_fields"] or "-"}', flush=True)

    df = pd.DataFrame(rows)
    report = (df.groupby(['field', 'scanned'])['correct'].mean().unstack()
              .rename(columns={False: 'natif', True: 'scanne'}))
    report['global'] = df.groupby('field')['correct'].mean()
    report = report.reindex(FIELDS + ['line_items'])

    Path('reports').mkdir(exist_ok=True)
    report.round(3).to_csv('reports/eval.csv')
    save_to_db(report.round(4), model)
    with open('reports/predictions.jsonl', 'w', encoding='utf-8') as fh:
        for inv in invoices:
            fh.write(json.dumps(inv, ensure_ascii=False) + '\n')

    inv_df = pd.DataFrame(invoices)
    header = df[df['field'] != 'line_items']
    print('\n' + report.round(3).to_string())
    print(f'\nModèle               : {model}')
    print(f'JSON valides         : {inv_df["json_valid"].mean():.1%}')
    print(f'Précision champs     : {header["correct"].mean():.1%} '
          f'(natif {header[~header["scanned"]]["correct"].mean():.1%}, '
          f'scanné {header[header["scanned"]]["correct"].mean():.1%})')
    print(f'Factures 100 % justes: {(inv_df["wrong_fields"].str.len() == 0).mean():.1%}')
    # Le 1er appel inclut le chargement du modèle : on le sort de la moyenne
    print(f'Latence LLM médiane  : {inv_df["latency_s"].median():.1f} s/facture '
          f'(moyenne hors 1er appel {inv_df["latency_s"].iloc[1:].mean():.1f} s)')


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--pdf-dir', default='data/inbox')
    parser.add_argument('--model', default=None)
    parser.add_argument('--from-csv', action='store_true', help='recharger reports/eval.csv en base sans relancer le LLM')
    args = parser.parse_args()
    if args.from_csv:
        save_to_db(pd.read_csv('reports/eval.csv', index_col='field'), args.model or settings.ollama_model)
    else:
        main(pdf_dir=args.pdf_dir, model=args.model)
