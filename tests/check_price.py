import pytest
from selenium import webdriver
from compara_preco.check_price import check_magalu_price, check_price, check_amazon_price, create_firefox_driver
from compara_preco.selectors.netshoes import NETSHOES_SELECTORS, NETSHOES_EXTRACTOR
from compara_preco.selectors.centauro import CENTAURO_SELECTORS, CENTAURO_EXTRACTOR
from compara_preco.selectors.mercadolivre import (
    MERCADOLIVRE_EXTRACTOR,
    MERCADOLIVRE_SELECTORS,
)
import re

driver = create_firefox_driver()

no_currency_regex = r"(?:\d{1,3}(?:\.\d{3})+|\d+)(?:\.\d{2})?"
with_currency_symbol_regex = r"R\$\s*(?:\d{1,3}(?:\.\d{3})+|\d+),\d{2}"



def test_mercado_livre_promo():
    price = check_price(driver,
        "https://www.mercadolivre.com.br/samsung-galaxy-s25-5g-256gb-12gb-camera-tripla-verde-claro/p/MLB45502235",
        MERCADOLIVRE_SELECTORS["price"],
        MERCADOLIVRE_EXTRACTOR)
    print(price)
    assert re.fullmatch(no_currency_regex, price)

def test_mercado_livre_no_promo():
    url = "https://www.mercadolivre.com.br/sal-de-cura-1-frescal-para-linguica-e-embutidos-500g/up/MLBU4028881299"
    price = check_price(driver,
            url,
            MERCADOLIVRE_SELECTORS["price"],
            MERCADOLIVRE_EXTRACTOR)
    print(price)
    assert re.fullmatch(no_currency_regex, price)

def test_netshoes_promo():
    url = "https://www.netshoes.com.br/p/tenis-tommy-hilfiger-masculino-couro-harrison-5d5-branco-I6J-3514-014"
    price = check_price(driver,
        url,
        NETSHOES_SELECTORS["price"],
        NETSHOES_EXTRACTOR)
    print(price)
    assert "R$ 499,99" == price
    assert re.fullmatch(with_currency_symbol_regex, price)

def test_netshoes_no_promo():
    url = "https://www.netshoes.com.br/p/regata-feminina-hit-com-bordado-9NC-6781-018"
    price = check_price(driver,
        url,
        NETSHOES_SELECTORS["price"],
        NETSHOES_EXTRACTOR)
    assert "R$ 89,99" == price
    assert re.fullmatch(with_currency_symbol_regex, price)

def test_centauro_product():
    url = "https://www.centauro.com.br/camisa-flamengo-iii-2026-27-adidas-torcedor-masculina-9976JE.html"
    price = check_price(driver,
        url,
        CENTAURO_SELECTORS["price"],
        CENTAURO_EXTRACTOR)
    assert "R$ 240,10" == price
    assert re.fullmatch(with_currency_symbol_regex, price)

def test_amazon_product_promo():
    url = "https://www.amazon.com.br/M%C3%A1scara-Capilar-Morte-S%C3%BAbita-Anos/dp/B0H6GJ48BP/"
    price = check_amazon_price(driver, url)
    assert "45.98" == price
    assert re.fullmatch(no_currency_regex, price)

def test_amazon_product_no_promo():
    url = "https://www.amazon.com.br/Fuma%C3%A7a-Glutamato-Monoss%C3%B3dico-Ziplock-Chicasha/dp/B0HHFHPTS1/"
    price = check_amazon_price(driver, url)
    assert "35.90" == price
    assert re.fullmatch(no_currency_regex, price)

def test_amazon_product_book():
    url = "https://www.amazon.com.br/Arte-Guerra-Acompanha-marcador-p%C3%A1ginas/dp/6584956237/"
    price = check_amazon_price(driver, url)
    assert "13.94" == price
    assert re.fullmatch(no_currency_regex, price)

def test_amazon_product_book_kindle():
    url = "https://www.amazon.com.br/ARTE-GUERRA-Estrat%C3%A9gias-controlar-relacionamentos-ebook/dp/B0H6XGRBDP/"
    price = check_amazon_price(driver, url)
    assert "1.99" == price
    assert re.fullmatch(no_currency_regex, price)

def test_magalu_product():
    url = "https://www.magazineluiza.com.br/celular-samsung-galaxy-s26-violeta-5g-256gb-galaxy-ai-63-12gb-ram-cam-tripla-50-12-10mp-bateria-4300mah-dual-chip/p/241149100/te/gs26/"
    price = check_magalu_price(driver, url)
    assert "3998.70" == price
    assert re.fullmatch(no_currency_regex, price)

def test_magalu_product():
    url = "https://www.magazineluiza.com.br/sal-de-cura-r-s-linguica-frescal-cura-rapida-conatril-1kg/p/jg0cf8a2cb/me/ssal/"
    price = check_magalu_price(driver, url)
    assert "26.45" == price
    assert re.fullmatch(no_currency_regex, price)

# driver.quit()


# def setup():
#     driver = webdriver.Chrome()
#     driver.get("https://www.selenium.dev/selenium/web/web-form.html")
#     return driver

def teardown(driver):
    driver.quit()
