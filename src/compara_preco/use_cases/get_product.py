"""Retrieve one product by identifier."""

from compara_preco.core.entities import ProductListing
from compara_preco.use_cases.ports import UnitOfWork


class GetProduct:
    def __init__(self, unit_of_work: UnitOfWork):
        self.unit_of_work = unit_of_work

    def get(self, product_id: int) -> ProductListing:
        with self.unit_of_work as uow:
            listing = uow.products.product_view(product_id)
        if listing is None:
            raise ValueError("Produto não encontrado.")
        return listing
