"""Retrieve latest retailer prices for a product."""

from compara_preco.core.entities import LatestStorePrice
from compara_preco.use_cases.ports import UnitOfWork


class GetProductPrices:
    def __init__(self, unit_of_work: UnitOfWork):
        self.unit_of_work = unit_of_work

    def get(self, product_id: int) -> list[LatestStorePrice]:
        with self.unit_of_work as uow:
            return uow.prices.latest_prices_for_product(product_id)
