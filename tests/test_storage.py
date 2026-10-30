"""Tests d'intégration PostgreSQL : sautés si aucune base n'est joignable.

En local : docker compose up -d. En CI : service postgres du workflow.
Chaque test travaille dans une transaction annulée à la fin : la base n'est pas modifiée.
"""
import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import OperationalError

from invoiceflow.config import settings
from invoiceflow.core.storage import save_results
from invoiceflow.core.validate import standardize, validate
from tests.test_validate import record


@pytest.fixture
def conn():
    if not settings.database_url:
        pytest.skip('DATABASE_URL non défini')
    engine = create_engine(settings.database_url)
    try:
        connection = engine.connect()
    except OperationalError:
        pytest.skip('PostgreSQL non joignable')
    trans = connection.begin()
    yield connection
    trans.rollback()
    connection.close()


class _Bound:
    """Fait passer une connexion pour un Engine : save_results reste dans la transaction du test."""

    def __init__(self, connection):
        self.connection = connection

    def begin(self):
        nested = self.connection.begin_nested()

        class _Ctx:
            def __enter__(_):
                return self.connection

            def __exit__(_, exc_type, *__):
                nested.rollback() if exc_type else nested.commit()

        return _Ctx()


def count(conn, table: str, prefix: str = 'test_') -> int:
    col = 'file_name'
    return conn.execute(text(f"SELECT count(*) FROM {table} WHERE {col} LIKE :p"), {'p': prefix + '%'}).scalar()


def batch():
    return validate(standardize([
        record(file_name='test_a.pdf', invoice_number='T-1'),
        record(file_name='test_b.pdf', invoice_number='T-2', total=125.0),  # rejetée
    ]))


def test_save_writes_invoices_lines_and_issues(conn):
    invoices, issues = batch()
    assert save_results(_Bound(conn), 'test_run_1', 'fake', invoices, issues) == 2
    assert count(conn, 'invoices') == 2
    assert count(conn, 'invoice_lines') == 2
    assert count(conn, 'validation_issues') == 1
    status = conn.execute(text("SELECT status FROM invoices WHERE file_name = 'test_b.pdf'")).scalar()
    assert status == 'rejected'


def test_save_is_idempotent(conn):
    invoices, issues = batch()
    save_results(_Bound(conn), 'test_run_1', 'fake', invoices, issues)
    save_results(_Bound(conn), 'test_run_2', 'fake', invoices, issues)
    assert count(conn, 'invoices') == 2
    assert count(conn, 'invoice_lines') == 2
    assert count(conn, 'validation_issues') == 1


def test_failed_extraction_is_stored_with_nulls(conn):
    invoices, issues = validate(standardize([record(
        file_name='test_c.pdf', extraction_error='ValidationError', invoice_number=None, invoice_date=None,
        due_date=None, vendor_name=None, subtotal=None, tax_rate=None, tax_amount=None, total=None,
        line_items=[])]))
    save_results(_Bound(conn), 'test_run_3', 'fake', invoices, issues)
    row = conn.execute(text("SELECT invoice_date, total, status FROM invoices WHERE file_name = 'test_c.pdf'")).one()
    assert row.invoice_date is None and row.total is None and row.status == 'rejected'
