from selenium.webdriver.remote.webelement import WebElement
from selenium.webdriver.common.by import By

def by_attribute(attribute):
    return lambda element: element.get_attribute(attribute)

def by_text(element):
    return element.text

def by_whole_and_fraction(element: WebElement, whole, fraction):
    whole = element.find_element(by=By.CSS_SELECTOR, value=whole).text.replace(".", "")
    fraction = element.find_element(by=By.CSS_SELECTOR, value=fraction).text
    return f"{whole}.{fraction}"

