"""Contrôle de l'OCR : les valeurs clés de la vérité terrain apparaissent-elles dans le texte lu ?

Usage : python scripts/ocr_check.py [--psm 4 6] [--all]
Par défaut, seules les factures scannées sont testées (les natives passent par pdftotext).
"""
import argparse
import json
import re
import time
from pathlib import Path

from invoiceflow.core.ocr import ocr_pdf

INBOX, GT = Path('data/inbox'), Path('data/ground_truth')


def key_values(inv: dict) -> dict[str, str]:
    """Les chaînes exactes qu'on s'attend à lire sur la facture."""
    vals = {
        'invoice_number': inv['invoice_number'],
        'invoice_date': inv['invoice_date'],
        'due_date': inv['due_date'],
        'vendor_tax_id': inv['vendor_tax_id'],
        'subtotal': f"{inv['subtotal']:.3f}",
        'tax_amount': f"{inv['tax_amount']:.3f}",
        'total': f"{inv['total']:.3f}",
    }
    for n, line in enumerate(inv['line_items'], 1):
        vals[f'line{n}_amount'] = f"{line['amount']:.3f}"
    return vals


def normalize(text: str) -> str:
    """Recolle les nombres coupés ('1285 .146') et unifie le séparateur décimal."""
    return re.sub(r'(?<=\d)\s*[.,]\s*(?=\d)', '.', text)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument('--psm', nargs='+', default=['4'])
    parser.add_argument('--all', action='store_true', help='inclure les PDF natifs (forcés en OCR)')
    args = parser.parse_args()

    truths = [json.loads(p.read_text(encoding='utf-8')) for p in sorted(GT.glob('*.json'))]
    truths = [t for t in truths if args.all or t['scanned']]

    for psm in args.psm:
        found = found_norm = total = 0
        confs, misses = [], {}
        start = time.perf_counter()
        for t in truths:
            r = ocr_pdf(INBOX / f"{t['invoice_number']}.pdf",
                        config=f'--oem 3 --psm {psm}', force_ocr=True)
            confs.append(r.mean_confidence)
            norm = normalize(r.text)
            for field, value in key_values(t).items():
                total += 1
                found += value in r.text
                if value in norm:
                    found_norm += 1
                else:
                    misses.setdefault(field.split('_amount')[0] if field.startswith('line') else field, []).append(t['invoice_number'])
        elapsed = time.perf_counter() - start
        print(f'--psm {psm} : {found}/{total} valeurs exactes ({found / total:.1%}), '
              f'{found_norm}/{total} après normalisation ({found_norm / total:.1%}), '
              f'confiance moyenne {sum(confs) / len(confs):.1f}, '
              f'{elapsed / len(truths):.1f} s/facture sur {len(truths)} factures')
        for field, invs in sorted(misses.items(), key=lambda kv: -len(kv[1])):
            print(f'    erreur réelle {field:<15} x{len(invs)}  ex. {invs[:3]}')


if __name__ == '__main__':
    main()
