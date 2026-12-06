"""Domain primitives and rules, independent of application adapters."""

from compara_preco.core.money import parse_money
from compara_preco.core.entities import (
    DiscordSettings,
    LatestStorePrice,
    Money,
    PriceAlert,
    PriceCheckResult,
    PriceCheckLink,
    PriceSnapshot,
    Product,
    ProductLink,
    ProductListing,
    ProductPriceHistoryRow,
    RetailerLink,
    Store,
)
from compara_preco.core.link_normalizer import normalize_retailer_link

__all__ = [
    "DiscordSettings", "LatestStorePrice", "Money", "PriceAlert", "PriceCheckLink", "PriceCheckResult",
    "PriceSnapshot", "Product", "ProductLink", "ProductListing", "ProductPriceHistoryRow",
    "RetailerLink", "Store", "normalize_retailer_link", "parse_money",
]
