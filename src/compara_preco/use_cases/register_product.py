"""Register a product and its retailer links."""

from compara_preco.core.money import parse_money
from compara_preco.use_cases.ports import UnitOfWork
from compara_preco.use_cases.products import prepare_product_links


class RegisterProduct:
    def __init__(
        self,
        unit_of_work: UnitOfWork,
    ):
        self.unit_of_work = unit_of_work

    def register(self, name: str, target: str, raw_links: list[str]) -> int:
        name = name.strip()
        if not name:
            raise ValueError("Informe o nome do produto.")
        target_cents = parse_money(target)
        with self.unit_of_work as uow:
            if uow.settings.discord_settings() is None:
                raise ValueError("Configure o Discord antes de cadastrar produtos.")
            links = prepare_product_links(raw_links, uow.products)
            product = uow.products.add(name, target_cents, links)
            uow.commit()
            return product.id
