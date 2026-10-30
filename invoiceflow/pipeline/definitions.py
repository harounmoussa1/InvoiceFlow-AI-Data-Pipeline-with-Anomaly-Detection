from dagster import Definitions, load_assets_from_modules

from invoiceflow.config import settings
from invoiceflow.pipeline import assets
from invoiceflow.pipeline.checks import extraction_success_rate, rejected_share
from invoiceflow.pipeline.resources import OllamaResource, PostgresResource
from invoiceflow.pipeline.sensors import inbox_sensor, invoice_job

defs = Definitions(
    assets=load_assets_from_modules([assets]),
    asset_checks=[extraction_success_rate, rejected_share],
    jobs=[invoice_job],
    sensors=[inbox_sensor],
    resources={
        'postgres': PostgresResource(database_url=settings.database_url),
        'ollama': OllamaResource(base_url=settings.ollama_base_url, model=settings.ollama_model),
    },
)
