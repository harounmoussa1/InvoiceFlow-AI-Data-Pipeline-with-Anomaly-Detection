"""La validation détecte-t-elle les anomalies injectées, sans fausses alertes ?

Rejoue l'étape 4 sur les extractions de scripts/evaluate.py (reports/predictions.jsonl),
sans relancer le LLM, et compare à la vérité terrain.
Sortie : reports/validation.csv (statut et règles déclenchées par facture).
"""
import json
from pathlib import Path

import pandas as pd

from invoiceflow.core.ocr import ocr_pdf
from invoiceflow.core.validate import standardize, validate

PRED, GT = Path('reports/predictions.jsonl'), Path('data/ground_truth')


def main(pdf_dir: str = 'data/inbox') -> None:
    records, truth, extraction_ok = [], {}, {}
    for line in PRED.read_text(encoding='utf-8').splitlines():
        p = json.loads(line)
        conf = p.get('ocr_confidence')
        if conf is None:  # anciennes prédictions : on relit le PDF (OCR seul, pas de LLM)
            conf = ocr_pdf(Path(pdf_dir) / f"{p['file']}.pdf").mean_confidence
        records.append({'file_name': f"{p['file']}.pdf", 'ocr_confidence': conf,
                        'extraction_error': p['error'], 'llm_latency_s': p['latency_s'],
                        **p['prediction']})
        extraction_ok[f"{p['file']}.pdf"] = not p['wrong_fields']
        truth[f"{p['file']}.pdf"] = json.loads((GT / f"{p['file']}.json").read_text(encoding='utf-8'))

    invoices, issues = validate(standardize(records))
    rules = issues.groupby('file_name')['rule'].apply(lambda r: ', '.join(sorted(r)))
    invoices['rules'] = invoices['file_name'].map(rules).fillna('')
    invoices['injected_anomaly'] = invoices['file_name'].map(lambda f: truth[f]['anomaly'])
    invoices['scanned'] = invoices['file_name'].map(lambda f: truth[f]['scanned'])
    invoices['extraction_ok'] = invoices['file_name'].map(extraction_ok)

    injected = invoices['injected_anomaly'].notna()
    caught = invoices['rules'].str.contains('total_mismatch') & (invoices['status'] == 'rejected')
    flagged = ~injected & (invoices['status'] != 'valid')
    caught_extraction = flagged & ~invoices['extraction_ok']   # facture saine, mais mal lue
    false_alarm = flagged & invoices['extraction_ok']           # facture saine et bien lue

    Path('reports').mkdir(exist_ok=True)
    cols = ['file_name', 'scanned', 'injected_anomaly', 'extraction_ok', 'status', 'quality_score', 'rules']
    invoices[cols].to_csv('reports/validation.csv', index=False)

    print(invoices['status'].value_counts().to_string(), '\n')
    print(f'Anomalies injectées détectées : {(caught & injected).sum()}/{injected.sum()}')
    bad_reads = ~injected & ~invoices['extraction_ok']
    print(f"Erreurs d'extraction attrapées : {caught_extraction.sum()}/{bad_reads.sum()} "
          f"(factures saines mais mal lues)")
    print(f'Fausses alertes               : {false_alarm.sum()}/{(~injected & invoices["extraction_ok"]).sum()}')
    if flagged.any():
        print(invoices.loc[flagged, ['file_name', 'scanned', 'extraction_ok', 'status', 'rules']].to_string(index=False))
    missed = injected & ~caught
    if missed.any():
        print('Manquées :\n', invoices.loc[missed, ['file_name', 'status', 'rules']].to_string(index=False))


if __name__ == '__main__':
    main()
