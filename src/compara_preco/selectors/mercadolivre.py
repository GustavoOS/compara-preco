from compara_preco.extractors import by_attribute

MERCADOLIVRE_SELECTORS = {
    "price": "meta[itemprop=price]"
}

MERCADOLIVRE_EXTRACTOR = by_attribute("content")