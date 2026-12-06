from collections.abc import Callable
from compara_preco.extractors import by_whole_and_fraction
from compara_preco.selectors.magalu import MAGALU_SELECTORS
from compara_preco.selectors.amazon import AMAZON_SELECTORS

from selenium.webdriver.remote.webdriver import WebDriver
from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.common.by import By
from selenium.webdriver.firefox.options import Options
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import WebDriverWait
from selenium import webdriver


def create_firefox_driver() -> WebDriver:
    """Create a visible Firefox session for price checks."""
    options = Options()
    driver = webdriver.Firefox(options=options)
    driver.set_window_size(1920, 1080)
    return driver

def check_price(
    driver: WebDriver,
    url,
    price_location,
    extractor: Callable[[WebElement], str],
):
    driver.implicitly_wait(2)
    driver.get(url)
    price_element = driver.find_element(by=By.CSS_SELECTOR, value=price_location)
    return extractor(price_element)


def check_amazon_price(
    driver: WebDriver,
    url
):
    driver.implicitly_wait(0.5)
    driver.get(url)
    continue_shopping_button = find_by_xpath_or_none(driver, AMAZON_SELECTORS["continue_shopping_button"])
    if continue_shopping_button is not None:
        continue_shopping_button.click()
        print("Clicou no botão Continuar comprando")
        driver.get(url)
    price_element = driver.find_element(by=By.CSS_SELECTOR, value=AMAZON_SELECTORS["price"])
    return by_whole_and_fraction(price_element, AMAZON_SELECTORS["price_whole"], AMAZON_SELECTORS["price_fraction"])


def check_magalu_price(
    driver: WebDriver,
    url
):
    driver.get(url)

    price_element = WebDriverWait(driver, 10).until(
        EC.visibility_of_element_located((By.CSS_SELECTOR, MAGALU_SELECTORS["price"]))
    )
    return by_whole_and_fraction(price_element, MAGALU_SELECTORS["price_whole"], MAGALU_SELECTORS["price_fraction"])

def find_by_xpath_or_none(driver: WebDriver, xpath: str):
    try:
        return driver.find_element(by=By.XPATH, value=xpath)
    except Exception:
        return None
