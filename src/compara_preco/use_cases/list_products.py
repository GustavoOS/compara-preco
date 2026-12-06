"""List registered products."""

from compara_preco.core.entities import ProductListing
from compara_preco.use_cases.ports import UnitOfWork


class ListProducts:
    def __init__(self, unit_of_work: UnitOfWork):
        self.unit_of_work = unit_of_work

    def list(self) -> list[ProductListing]:
        with self.unit_of_work as uow:
            return uow.products.product_views()
