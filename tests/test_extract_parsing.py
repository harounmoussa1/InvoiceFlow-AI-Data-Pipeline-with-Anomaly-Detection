"""Tests de l'extraction sans Ollama : on remplace le LLM par un faux modèle."""
import pytest
from pydantic import ValidationError

from invoiceflow.core.extract import PROMPT, SYSTEM, extract_invoice
from invoiceflow.core.schema import Invoice


class FakeChain:
    """Renvoie (ou lève) les réponses prévues, dans l'ordre."""

    def __init__(self, *responses):
        self.responses = list(responses)
        self.calls = 0

    def invoke(self, _inputs):
        self.calls += 1
        r = self.responses.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


def test_prompt_has_only_the_ocr_variable():
    # Une accolade dans le prompt système serait prise pour une variable par LangChain
    assert '{' not in SYSTEM and '}' not in SYSTEM
    assert PROMPT.input_variables == ['ocr_text']


def test_line_items_is_required_in_json_schema():
    # Facultatif, le petit modèle omettait les lignes sur 70 % des factures
    assert 'line_items' in Invoice.model_json_schema()['required']


def test_invoice_parses_llm_json():
    inv = Invoice.model_validate({
        'invoice_number': 'FAC-2026-0001', 'invoice_date': '2026-05-01', 'total': 119.0,
        'line_items': [{'description': 'x', 'quantity': 1, 'unit_price': 100, 'amount': 100}],
    })
    assert inv.invoice_date.isoformat() == '2026-05-01'
    assert inv.model_dump(mode='json')['invoice_date'] == '2026-05-01'


def test_invalid_date_is_rejected():
    with pytest.raises(ValidationError):
        Invoice.model_validate({'invoice_date': 'pas une date', 'line_items': []})


def test_extract_retries_then_succeeds():
    good = Invoice(invoice_number='FAC-1', line_items=[])
    chain = FakeChain(ValueError('JSON invalide'), good)
    res = extract_invoice(chain, 'texte', max_attempts=2)
    assert res.invoice == good and res.error is None and res.attempts == 2


def test_extract_reports_error_after_max_attempts():
    chain = FakeChain(ValueError('boom'), ValueError('boom'))
    res = extract_invoice(chain, 'texte', max_attempts=2)
    assert res.invoice is None and 'ValueError: boom' in res.error and chain.calls == 2
