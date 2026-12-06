from contextlib import AbstractContextManager

import pytest

from compara_preco.core.entities import DiscordSettings, Product, ProductLink, Store
from compara_preco.core.entities import PriceCheckResult
from compara_preco.storage import PriceStore
from compara_preco.use_cases.get_price_check_status import GetPriceCheckStatus
from compara_preco.use_cases.register_product import RegisterProduct
from compara_preco.use_cases.run_price_check import RunPriceCheck


class ProductRepositoryFake:
    def __init__(self):
        self.added = None

    def clean_product_link(self, value: str) -> ProductLink:
        from compara_preco.core.link_normalizer import normalize_retailer_link

        return normalize_retailer_link(value)

    def add(self, name: str, target_cents: int, links: list[ProductLink]) -> Product:
        self.added = (name, target_cents, links)
        return Product(42, name, target_cents)


class SettingsRepositoryFake:
    def __init__(self, configured: bool):
        self.configured = configured

    def discord_settings(self) -> DiscordSettings | None:
        if not self.configured:
            return None
        return DiscordSettings("https://discord.com/api/webhooks/123/token", "alerts")


class UnitOfWorkFake(AbstractContextManager):
    def __init__(self, configured: bool):
        self.products = ProductRepositoryFake()
        self.settings = SettingsRepositoryFake(configured)
        self.commits = 0

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc_value, traceback):
        return False

    def commit(self):
        self.commits += 1


def test_register_product_normalizes_links_and_commits_through_unit_of_work():
    uow = UnitOfWorkFake(configured=True)

    product_id = RegisterProduct(uow).register(
        "  Tênis  ", "299,90", ["http://www.amazon.com.br/dp/ABC?tag=tracking"]
    )

    name, target_cents, links = uow.products.added
    assert product_id == 42
    assert name == "Tênis"
    assert target_cents == 29990
    assert links == [ProductLink(Store.AMAZON, "https://www.amazon.com.br/dp/ABC")]
    assert uow.commits == 1


def test_register_product_requires_discord_before_writing():
    uow = UnitOfWorkFake(configured=False)

    with pytest.raises(ValueError, match="Configure o Discord"):
        RegisterProduct(uow).register("Tênis", "299,90", ["amazon.com.br/dp/ABC"])

    assert uow.products.added is None
    assert uow.commits == 0


def test_price_check_status_is_visible_while_run_is_active_and_cleared_afterward(tmp_path):
    unit_of_work = PriceStore(tmp_path / "check-status.sqlite3").unit_of_work()
    status = GetPriceCheckStatus(unit_of_work)

    def checker():
        assert status.is_running()
        return PriceCheckResult(2, 0)

    result = RunPriceCheck(checker, unit_of_work)()

    assert result == PriceCheckResult(2, 0)
    assert not status.is_running()
