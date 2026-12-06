"""Domain entities and the price-alert policy."""

from dataclasses import dataclass
from datetime import datetime
from enum import StrEnum


class Store(StrEnum):
    MAGALU = "magalu"
    MERCADO_LIVRE = "mercadolivre"
    AMAZON = "amazon"
    NETSHOES = "netshoes"
    CENTAURO = "centauro"

    @property
    def display_name(self) -> str:
        return {
            Store.MAGALU: "Magalu",
            Store.MERCADO_LIVRE: "Mercado Livre",
            Store.AMAZON: "Amazon",
            Store.NETSHOES: "Netshoes",
            Store.CENTAURO: "Centauro",
        }[self]


STORE_CANONICAL_HOSTS: dict[Store, str] = {
    Store.MAGALU: "www.magazineluiza.com.br",
    Store.MERCADO_LIVRE: "www.mercadolivre.com.br",
    Store.AMAZON: "www.amazon.com.br",
    Store.NETSHOES: "www.netshoes.com.br",
    Store.CENTAURO: "www.centauro.com.br",
}
STORE_DOMAINS: dict[Store, tuple[str, ...]] = {
    Store.MAGALU: ("magazineluiza.com.br", "magalu.com"),
    Store.MERCADO_LIVRE: ("mercadolivre.com.br", "mercadolivre.com"),
    Store.AMAZON: ("amazon.com.br",),
    Store.NETSHOES: ("netshoes.com.br",),
    Store.CENTAURO: ("centauro.com.br",),
}


@dataclass(frozen=True)
class Money:
    cents: int

    def __post_init__(self) -> None:
        if self.cents <= 0:
            raise ValueError("O valor monetário deve ser maior que zero.")


@dataclass(frozen=True)
class DiscordSettings:
    webhook_url: str
    channel_name: str

    def __post_init__(self) -> None:
        if not self.webhook_url or not self.channel_name:
            raise ValueError("Webhook e canal do Discord são obrigatórios.")


@dataclass(frozen=True)
class Product:
    id: int
    name: str
    target_cents: int
    tracking_enabled: bool = True

    def __post_init__(self) -> None:
        if self.target_cents <= 0:
            raise ValueError("O preço desejado deve ser maior que zero.")
        if not self.name.strip():
            raise ValueError("O nome do produto não pode ficar vazio.")

    def price_alert(self, price_cents: int) -> "PriceAlert | None":
        if price_cents <= self.target_cents:
            return PriceAlert.AT_OR_BELOW_TARGET
        if price_cents * 10 <= self.target_cents * 11:
            return PriceAlert.WITHIN_TEN_PERCENT_ABOVE_TARGET
        return None

    def price_alert_for(self, price: Money) -> "PriceAlert | None":
        return self.price_alert(price.cents)


@dataclass(frozen=True)
class RetailerLink:
    id: int
    product_id: int
    retailer: Store
    url: str


@dataclass(frozen=True)
class PriceCheckLink:
    """Read projection joining a product, retailer link, and alert threshold."""

    id: int
    product_id: int
    store: Store
    url: str
    product_name: str
    target_cents: int


@dataclass(frozen=True)
class ProductLink:
    store: Store
    canonical_url: str

    def __post_init__(self) -> None:
        if not self.canonical_url.startswith("https://"):
            raise ValueError("Link canônico de produto deve usar HTTPS.")


@dataclass(frozen=True)
class LatestStorePrice:
    store: Store
    url: str
    price: Money | None
    extracted_at: datetime | None


@dataclass(frozen=True)
class ProductListing:
    product: Product
    link_count: int
    cheapest_price: Money | None
    cheapest_store: Store | None
    cheapest_url: str | None

    @classmethod
    def create(
        cls,
        product: Product,
        link_count: int,
        cheapest_price_cents: int | None,
        cheapest_store: Store | None,
        cheapest_url: str | None,
    ) -> "ProductListing":
        return cls(
            product=product,
            link_count=link_count,
            cheapest_price=Money(cheapest_price_cents) if cheapest_price_cents is not None else None,
            cheapest_store=cheapest_store,
            cheapest_url=cheapest_url,
        )


@dataclass(frozen=True)
class PriceSnapshot:
    id: int
    link_id: int
    price_cents: int
    extracted_at: datetime

    def __post_init__(self) -> None:
        if self.price_cents <= 0:
            raise ValueError("O preço extraído deve ser maior que zero.")


class PriceAlert(StrEnum):
    AT_OR_BELOW_TARGET = "low"
    WITHIN_TEN_PERCENT_ABOVE_TARGET = "high"


STORE_DISPLAY_NAMES = {store: store.display_name for store in Store}


@dataclass(frozen=True)
class ProductPriceHistoryRow:
    product_name: str
    store: Store
    url: str
    price: Money
    extracted_at: datetime


@dataclass(frozen=True)
class PriceCheckResult:
    checked_count: int
    failed_count: int

    def __iter__(self):
        # Compatibility for older callers that unpacked (checked, failed).
        yield self.checked_count
        yield self.failed_count

    @property
    def succeeded(self) -> bool:
        return self.failed_count == 0
