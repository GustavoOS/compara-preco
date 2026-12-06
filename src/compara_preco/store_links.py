"""Presentation labels for domain stores."""

from compara_preco.core.entities import Store
from compara_preco.core.link_normalizer import normalize_retailer_link

RETAILER_NAMES = {store.value: store.display_name for store in Store}


def clean_product_link(value: str) -> tuple[str, str]:
    """Compatibility helper for callers using the original tuple shape."""
    link = normalize_retailer_link(value)
    return link.canonical_url, link.store.value
