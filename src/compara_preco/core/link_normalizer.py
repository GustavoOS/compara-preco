"""Core retailer recognition and canonical product-link rules."""

from urllib.parse import urlsplit, urlunsplit

from compara_preco.core.entities import STORE_CANONICAL_HOSTS, STORE_DOMAINS, ProductLink, Store


def normalize_retailer_link(value: str) -> ProductLink:
    value = value.strip()
    if not value:
        raise ValueError("Informe o link do produto.")
    if "://" not in value:
        value = f"https://{value}"
    parsed = urlsplit(value)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise ValueError("O link do produto deve usar http ou https.")
    host = parsed.hostname.lower().removeprefix("www.")
    store = next(
        (
            store for store, domains in STORE_DOMAINS.items()
            if any(host == domain or host.endswith(f".{domain}") for domain in domains)
        ),
        None,
    )
    if store is None:
        raise ValueError("O link deve ser da Magalu, Mercado Livre, Amazon, Netshoes ou Centauro.")
    canonical = urlunsplit(("https", STORE_CANONICAL_HOSTS[store], parsed.path or "/", "", ""))
    return ProductLink(store=store, canonical_url=canonical)
