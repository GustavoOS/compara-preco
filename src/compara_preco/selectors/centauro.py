from compara_preco.extractors import by_text


CENTAURO_SELECTORS = {
    "price": '[data-testid="new-price-current"]'
}

CENTAURO_EXTRACTOR = by_text