from compara_preco.check_price import check_magalu_price, create_firefox_driver


def test_magalu_galaxy_s25_price():
    url = (
        "https://www.magazineluiza.com.br/celular-samsung-galaxy-s25-5g-256gb-"
        "galaxy-ai-azul-62-12gb-ram-cam-tripla-50-12-10mp-bateria-4000mah-"
        "dual-chip/p/238922700/te/gs25/"
    )
    driver = create_firefox_driver()
    try:
        price = check_magalu_price(driver, url)
    finally:
        driver.quit()

    # check_magalu_price returns whole and cents with a decimal point.
    assert price == "3499.20"
