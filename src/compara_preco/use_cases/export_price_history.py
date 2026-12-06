"""Export price history as spreadsheet-friendly CSV."""

import csv
from pathlib import Path

from compara_preco.core.entities import STORE_DISPLAY_NAMES


class ExportPriceHistory:
    def __init__(self, get_history):
        self.get_history = get_history

    def export(self, destination: str | Path) -> int:
        path = Path(destination).expanduser()
        rows = self.get_history.get()
        if not rows:
            raise ValueError("Ainda não há preços consultados para exportar.")
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("w", encoding="utf-8-sig", newline="") as csv_file:
            writer = csv.writer(csv_file, delimiter=";")
            writer.writerow(("Produto", "Loja", "Link", "Preço (R$)", "Data e hora da consulta (UTC)"))
            for row in rows:
                writer.writerow((
                    self._csv_safe(row.product_name),
                    STORE_DISPLAY_NAMES[row.store],
                    self._csv_safe(row.url),
                    f"{row.price.cents / 100:.2f}".replace(".", ","),
                    row.extracted_at.isoformat(),
                ))
        return len(rows)


    @staticmethod
    def _csv_safe(value: str) -> str:
        if value.lstrip().startswith(("=", "+", "-", "@")):
            return "'" + value
        return value
