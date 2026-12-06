"""Update a product's name, target price, and retailer links."""

from compara_preco.core.money import parse_money
from compara_preco.use_cases.ports import UnitOfWork
from compara_preco.use_cases.products import prepare_product_links


class UpdateProduct:
    def __init__(self, unit_of_work: UnitOfWork):
        self.unit_of_work = unit_of_work

    def update(self, product_id: int, name: str, target: str, raw_links: list[str]) -> None:
        name = name.strip()
        if not name:
            raise ValueError("Informe o nome do produto.")
        target_cents = parse_money(target)
        with self.unit_of_work as uow:
            links = prepare_product_links(raw_links, uow.products)
            uow.products.update(product_id, name, target_cents, links)
            uow.commit()
