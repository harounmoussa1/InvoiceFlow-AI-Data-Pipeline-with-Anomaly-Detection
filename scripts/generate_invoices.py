"""Étape 1 : génère 50 factures PDF synthétiques et leur JSON de vérité terrain."""
import json
import random
from datetime import date, timedelta
from pathlib import Path

import numpy as np
from faker import Faker
from pdf2image import convert_from_path
from PIL import Image
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

N_INVOICES = 50
VAT_RATES = [0.19, 0.13, 0.07]  # taux de TVA tunisiens en vigueur (à revérifier)
ANOMALY_RATE = 0.10
SCANNED_RATE = 0.30
# Période fixe (et non relative à aujourd'hui) pour que la génération soit reproductible
DATE_START, DATE_END = date(2025, 11, 1), date(2026, 10, 30)

fake = Faker('fr_FR')
random.seed(42)
np.random.seed(42)
Faker.seed(42)
INBOX, GT = Path('data/inbox'), Path('data/ground_truth')


def make_invoice(i: int) -> dict:
    lines = []
    for _ in range(random.randint(1, 6)):
        qty = random.randint(1, 20)
        price = round(random.uniform(5, 500), 3)
        lines.append({'description': fake.catch_phrase()[:34], 'quantity': qty,
                      'unit_price': price, 'amount': round(qty * price, 3)})
    subtotal = round(sum(l['amount'] for l in lines), 3)
    rate = random.choice(VAT_RATES)
    tax = round(subtotal * rate, 3)
    inv_date = fake.date_between(start_date=DATE_START, end_date=DATE_END)
    inv = {
        'invoice_number': f'FAC-2026-{i:04d}',
        'invoice_date': inv_date.isoformat(),
        'due_date': (inv_date + timedelta(days=30)).isoformat(),
        'vendor_name': fake.company(),
        'vendor_tax_id': f'{random.randint(1000000, 9999999)}/A/M/000',
        'customer_name': fake.company(),
        'currency': 'TND',
        'subtotal': subtotal, 'tax_rate': rate, 'tax_amount': tax,
        'total': round(subtotal + tax, 3),
        'line_items': lines,
        'anomaly': None,
    }
    if random.random() < ANOMALY_RATE:  # anomalie volontaire
        inv['total'] = round(inv['total'] * 1.05, 3)
        inv['anomaly'] = 'wrong_total'
    return inv


def draw_pdf(inv: dict, path: Path) -> None:
    c = canvas.Canvas(str(path), pagesize=A4)
    y = 800

    def line(text, size=10, dy=16, font='Helvetica'):
        nonlocal y
        c.setFont(font, size)
        c.drawString(50, y, text)
        y -= dy

    line(inv['vendor_name'], 14, 20, 'Helvetica-Bold')
    line(f"Matricule fiscal : {inv['vendor_tax_id']}")
    line(f"FACTURE N° {inv['invoice_number']}", 12, 20, 'Helvetica-Bold')
    line(f"Date : {inv['invoice_date']}     Échéance : {inv['due_date']}")
    line(f"Client : {inv['customer_name']}", dy=28)
    # Police à chasse fixe pour que les colonnes du tableau restent alignées
    line(f"{'Désignation':<34}{'Qté':>5}{'P.U.':>12}{'Montant':>14}", font='Courier-Bold')
    for l in inv['line_items']:
        line(f"{l['description']:<34}{l['quantity']:>5}"
             f"{l['unit_price']:>12.3f}{l['amount']:>14.3f}", font='Courier')
    y -= 12
    line(f"Total HT : {inv['subtotal']:.3f} TND")
    line(f"TVA {int(round(inv['tax_rate'] * 100))} % : {inv['tax_amount']:.3f} TND")
    line(f"Total TTC : {inv['total']:.3f} TND", 12, font='Helvetica-Bold')
    c.save()


def make_scanned(path: Path) -> None:
    """Remplace le PDF par une image penchée et bruitée, sans couche texte."""
    img = convert_from_path(str(path), dpi=150)[0].convert('L')
    img = img.rotate(random.uniform(-2, 2), expand=True, fillcolor=255)
    arr = np.array(img, dtype=np.int16)
    arr = np.clip(arr + np.random.normal(0, 12, arr.shape), 0, 255).astype(np.uint8)
    Image.fromarray(arr).save(path, 'PDF', resolution=150)


def main() -> None:
    INBOX.mkdir(parents=True, exist_ok=True)
    GT.mkdir(parents=True, exist_ok=True)
    n_scanned = n_anomalies = 0
    for i in range(1, N_INVOICES + 1):
        inv = make_invoice(i)
        pdf = INBOX / f"{inv['invoice_number']}.pdf"
        draw_pdf(inv, pdf)
        inv['scanned'] = random.random() < SCANNED_RATE
        if inv['scanned']:
            make_scanned(pdf)
        n_scanned += inv['scanned']
        n_anomalies += inv['anomaly'] is not None
        (GT / f"{inv['invoice_number']}.json").write_text(
            json.dumps(inv, indent=2, ensure_ascii=False), encoding='utf-8')
    print(f'{N_INVOICES} factures générées : {n_scanned} scannées, {n_anomalies} anomalies')


if __name__ == '__main__':
    main()
