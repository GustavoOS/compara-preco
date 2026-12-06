"""Retrieve retailer links for a product."""

from compara_preco.core.entities import RetailerLink
from compara_preco.use_cases.ports import UnitOfWork


class GetProductLinks:
    def __init__(self, unit_of_work: UnitOfWork):
        self.unit_of_work = unit_of_work

    def get(self, product_id: int) -> list[RetailerLink]:
        with self.unit_of_work as uow:
            return uow.links.links_for_product(product_id)
