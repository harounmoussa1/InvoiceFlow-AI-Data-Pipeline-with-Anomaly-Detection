from invoiceflow.core.validate import standardize, validate


def record(**overrides) -> dict:
    base = {
        'file_name': 'a.pdf', 'ocr_confidence': 92.0, 'extraction_error': None, 'llm_latency_s': 3.2,
        'invoice_number': 'FAC-1', 'invoice_date': '2026-05-01', 'due_date': '2026-05-31',
        'vendor_name': 'Sotupa', 'vendor_tax_id': '1234567/A/M/000', 'customer_name': 'Client',
        'currency': 'TND', 'subtotal': 100.0, 'tax_rate': 0.19, 'tax_amount': 19.0, 'total': 119.0,
        'line_items': [{'description': 'x', 'quantity': 1, 'unit_price': 100.0, 'amount': 100.0}],
    }
    base.update(overrides)
    return base


def run(*records):
    return validate(standardize(list(records)))


def rules(issues) -> set:
    return set(issues['rule'])


def test_clean_invoice_is_valid():
    df, issues = run(record())
    assert df.loc[0, 'status'] == 'valid'
    assert df.loc[0, 'quality_score'] == 100
    assert issues.empty


def test_wrong_total_is_rejected():
    df, issues = run(record(total=125.0))
    assert df.loc[0, 'status'] == 'rejected'
    assert rules(issues) == {'total_mismatch'}


def test_rounding_within_tolerance_is_accepted():
    df, _ = run(record(total=119.004))
    assert df.loc[0, 'status'] == 'valid'


def test_duplicate_is_rejected():
    df, issues = run(record(file_name='a.pdf'), record(file_name='b.pdf'))
    assert list(df['status']) == ['valid', 'rejected']
    assert list(issues['file_name']) == ['b.pdf']


def test_duplicate_ignores_case_and_spaces_in_vendor_name():
    df, _ = run(record(file_name='a.pdf', vendor_name='Sotupa  SA'),
                record(file_name='b.pdf', vendor_name='sotupa sa'))
    assert list(df['status']) == ['valid', 'rejected']


def test_vendor_name_is_not_title_cased():
    df, _ = run(record(vendor_name='  Goncalves Pinto S.A.R.L. '))
    assert df.loc[0, 'vendor_name'] == 'Goncalves Pinto S.A.R.L.'


def test_percentage_vat_rate_is_standardized():
    df, issues = run(record(tax_rate=19))
    assert df.loc[0, 'tax_rate'] == 0.19
    assert issues.empty


def test_unknown_vat_rate_needs_review():
    df, issues = run(record(tax_rate=0.18, tax_amount=18.0, total=118.0))
    assert df.loc[0, 'status'] == 'needs_review'
    assert rules(issues) == {'unknown_vat_rate'}


def test_lines_mismatch_needs_review():
    df, issues = run(record(line_items=[{'description': 'x', 'quantity': 1, 'unit_price': 90.0, 'amount': 90.0}]))
    assert df.loc[0, 'status'] == 'needs_review'
    assert rules(issues) == {'lines_mismatch'}


def test_misread_quantity_needs_review():
    # Cas réel : l'OCR a lu 1 au lieu de 14 ; le montant de la ligne, lui, est juste
    df, issues = run(record(line_items=[{'description': 'x', 'quantity': 1, 'unit_price': 7.143, 'amount': 100.0}]))
    assert df.loc[0, 'status'] == 'needs_review'
    assert rules(issues) == {'line_arithmetic'}


def test_line_arithmetic_tolerates_rounding():
    df, issues = run(record(line_items=[{'description': 'x', 'quantity': 3, 'unit_price': 33.333, 'amount': 100.0}]))
    assert 'line_arithmetic' not in rules(issues)


def test_due_before_issue_needs_review():
    df, issues = run(record(due_date='2026-04-01'))
    assert rules(issues) == {'due_before_issue'}


def test_future_date_needs_review():
    df, issues = run(record(invoice_date='2099-01-01', due_date='2099-01-31'))
    assert rules(issues) == {'future_date'}


def test_low_ocr_confidence_needs_review():
    df, _ = run(record(ocr_confidence=55.0))
    assert df.loc[0, 'status'] == 'needs_review'
    assert df.loc[0, 'quality_score'] == 90


def test_failed_extraction_is_rejected():
    df, issues = run(record(extraction_error='ValidationError', invoice_number=None, invoice_date=None,
                            due_date=None, vendor_name=None, vendor_tax_id=None, customer_name=None,
                            currency=None, subtotal=None, tax_rate=None, tax_amount=None, total=None,
                            line_items=[]))
    assert df.loc[0, 'status'] == 'rejected'
    assert rules(issues) == {'extraction_failed', 'missing_required'}
    assert df.loc[0, 'quality_score'] == 50  # 2 erreurs


def test_missing_values_do_not_trigger_arithmetic_rules():
    df, issues = run(record(subtotal=None, tax_amount=None))
    assert 'total_mismatch' not in rules(issues)
    assert 'tax_mismatch' not in rules(issues)
