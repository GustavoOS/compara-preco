import os

from compara_preco.logging_config import configure_logging
from compara_preco.composition import build_database_adapters


def main() -> None:
    from compara_preco.ui.app import PriceTrackerApp

    configure_logging()
    database = os.environ.get("COMPARA_PRECO_DB", "compara-preco.sqlite3")
    operations = build_database_adapters(database)
    PriceTrackerApp(operations).run()
