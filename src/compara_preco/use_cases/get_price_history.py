"""Retrieve all recorded price snapshots."""

from compara_preco.core.entities import ProductPriceHistoryRow
from compara_preco.use_cases.ports import UnitOfWork


class GetPriceHistory:
    def __init__(self, unit_of_work: UnitOfWork):
        self.unit_of_work = unit_of_work

    def get(self) -> list[ProductPriceHistoryRow]:
        with self.unit_of_work as uow:
            return uow.prices.price_history()
