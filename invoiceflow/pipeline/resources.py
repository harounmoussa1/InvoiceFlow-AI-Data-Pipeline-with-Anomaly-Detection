from dagster import ConfigurableResource
from sqlalchemy import create_engine

from invoiceflow.core.extract import build_chain


class PostgresResource(ConfigurableResource):
    database_url: str

    def engine(self):
        return create_engine(self.database_url)


class OllamaResource(ConfigurableResource):
    base_url: str
    model: str

    def chain(self):
        return build_chain(self.model, self.base_url)
