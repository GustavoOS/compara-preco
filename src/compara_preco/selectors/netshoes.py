from compara_preco.extractors import by_text


NETSHOES_SELECTORS = {
    "price": '[class="saleInCents-value"]'
}

NETSHOES_EXTRACTOR = by_text