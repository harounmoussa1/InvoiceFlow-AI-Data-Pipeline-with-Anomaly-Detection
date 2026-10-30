from scripts.generate_invoices import make_invoice


def test_generated_invoice_is_consistent_unless_anomaly():
    for i in range(1, 200):
        inv = make_invoice(i)
        assert round(sum(l['amount'] for l in inv['line_items']), 3) == inv['subtotal']
        gap = abs(inv['total'] - inv['subtotal'] - inv['tax_amount'])
        if inv['anomaly'] is None:
            assert gap <= 0.001
        else:
            assert gap > 0.01
