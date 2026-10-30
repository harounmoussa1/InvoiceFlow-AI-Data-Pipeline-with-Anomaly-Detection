"""Tests Dagster sans Ollama ni Tesseract : définitions et sensor."""
import dataclasses

from dagster import RunRequest, SkipReason, build_sensor_context

from invoiceflow.config import settings
from invoiceflow.pipeline import sensors
from invoiceflow.pipeline.definitions import defs


def test_definitions_load_with_five_assets_and_two_checks():
    repo = defs.get_repository_def()
    keys = {k.to_user_string() for k in repo.asset_graph.get_all_asset_keys()}
    assert keys == {'inbox_files', 'ocr_results', 'extracted_invoices', 'validated_invoices', 'invoices_table'}
    assert len(repo.asset_graph.asset_check_keys) == 2
    assert defs.resolve_job_def('invoice_job') is not None


def _sensor_with_inbox(monkeypatch, inbox):
    monkeypatch.setattr(sensors, 'settings', dataclasses.replace(settings, inbox_dir=str(inbox)))
    return sensors.inbox_sensor(build_sensor_context())


def test_sensor_skips_empty_inbox(monkeypatch, tmp_path):
    assert isinstance(_sensor_with_inbox(monkeypatch, tmp_path), SkipReason)


def test_sensor_requests_run_and_key_depends_on_files(monkeypatch, tmp_path):
    (tmp_path / 'a.pdf').write_bytes(b'%PDF')
    first = _sensor_with_inbox(monkeypatch, tmp_path)
    again = _sensor_with_inbox(monkeypatch, tmp_path)
    assert isinstance(first, RunRequest)
    assert first.run_key == again.run_key  # même lot : pas de second run

    (tmp_path / 'b.pdf').write_bytes(b'%PDF')
    assert _sensor_with_inbox(monkeypatch, tmp_path).run_key != first.run_key
