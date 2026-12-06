"""Permanently remove a product and its cascaded data."""

from compara_preco.use_cases.ports import UnitOfWork


class DeleteProduct:
    def __init__(self, unit_of_work: UnitOfWork):
        self.unit_of_work = unit_of_work

    def delete(self, product_id: int) -> None:
        with self.unit_of_work as uow:
            uow.products.delete(product_id)
            uow.commit()
