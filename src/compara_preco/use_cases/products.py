"""Product-specific rules for submitted retailer links."""

from compara_preco.core.entities import ProductLink
from compara_preco.use_cases.ports import ProductRepository


def prepare_product_links(raw_links: list[str], repository: ProductRepository) -> list[ProductLink]:
    links = [repository.clean_product_link(value) for value in raw_links if value.strip()]
    if not links:
        raise ValueError("Adicione pelo menos um link de produto.")
    if len({link.canonical_url for link in links}) != len(links):
        raise ValueError("O produto contém links duplicados.")
    return links
