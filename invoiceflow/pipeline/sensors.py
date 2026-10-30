import hashlib
from pathlib import Path

from dagster import (AssetSelection, DefaultSensorStatus, RunRequest, SkipReason,
                     define_asset_job, sensor)

from invoiceflow.config import settings

invoice_job = define_asset_job('invoice_job', selection=AssetSelection.groups('invoices'))


# Actif dès le démarrage de `dagster dev` : déposer un PDF suffit à lancer un run
@sensor(job=invoice_job, minimum_interval_seconds=30, default_status=DefaultSensorStatus.RUNNING)
def inbox_sensor(context):
    files = sorted(p.name for p in Path(settings.inbox_dir).glob('*.pdf'))
    if not files:
        return SkipReason("Aucune facture dans l'inbox")
    # Même lot de fichiers = même run_key : Dagster ne lance pas deux runs pour le même lot
    run_key = hashlib.sha1('|'.join(files).encode()).hexdigest()
    return RunRequest(run_key=run_key, tags={'files': str(len(files))})
