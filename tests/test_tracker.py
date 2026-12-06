import asyncio
import sqlite3
import threading
import time
from unittest.mock import patch

from compara_preco import monitor
from compara_preco.check_price import create_firefox_driver
from compara_preco.core.money import parse_money
from compara_preco.composition import build_database_adapters
from compara_preco.monitor import PriceMonitor, price_to_cents
from compara_preco.logging_config import configure_logging
from compara_preco.storage import PriceStore
from compara_preco.store_links import clean_product_link
from compara_preco.ui.app import (
    HomeScreen,
    ProductFormScreen,
    ProductListScreen,
    PriceTrackerApp,
    ScheduleScreen,
)


def test_firefox_driver_is_visible_by_default(monkeypatch):
    captured = {}

    class FakeDriver:
        def set_window_size(self, *_args):
            pass

    def create_driver(options):
        captured["options"] = options
        return FakeDriver()

    monkeypatch.setattr("compara_preco.check_price.webdriver.Firefox", create_driver)

    create_firefox_driver()

    assert "-headless" not in captured["options"].arguments


def test_clean_product_link_strips_tracking_and_identifies_store():
    url, retailer = clean_product_link(
        "http://www.amazon.com.br/dp/B000123456?tag=tracking#details"
    )

    assert url == "https://www.amazon.com.br/dp/B000123456"
    assert retailer == "amazon"


def test_clean_product_link_rejects_unrecognized_domains():
    import pytest

    with pytest.raises(ValueError, match="O link deve ser"):
        clean_product_link("https://example.com/product/1")


def test_price_formats_are_stored_as_exact_cents():
    assert price_to_cents("R$ 1.234,56") == 123456
    assert price_to_cents("3998.70") == 399870


def test_price_check_status_treats_oserror_as_stale_pid(tmp_path, monkeypatch):
    tracker = build_database_adapters(tmp_path / "stale-price-check.sqlite3")
    tracker.database.set_setting("price_check_running_pid", "4692")

    def inaccessible_pid(*_args):
        raise OSError(11, "invalid process handle")

    monkeypatch.setattr(
        "compara_preco.use_cases.get_price_check_status.os.kill", inaccessible_pid
    )

    assert not tracker.get_price_check_status.is_running()


def test_core_money_parser_converts_brazilian_currency_to_cents():
    assert parse_money("R$ 2.000,00") == 200000
    assert parse_money("299,90") == 29990
    assert parse_money("3499.20") == 349920


def test_core_money_parser_rejects_invalid_and_nonpositive_values():
    import pytest

    with pytest.raises(ValueError, match="preço válido"):
        parse_money("valor inválido")
    with pytest.raises(ValueError, match="maior que zero"):
        parse_money("0,00")


def test_price_tracker_use_cases_work_without_textual(tmp_path):
    tracker = build_database_adapters(tmp_path / "use-cases.sqlite3")
    webhook = "https://discord.com/api/webhooks/123456/secret-token"
    tracker.save_discord_settings.save(webhook, "#alertas")
    assert tracker.get_discord_settings.is_configured()

    product_id = tracker.register_product.register(
        "Console",
        "2.000,00",
        [
            "https://www.amazon.com.br/dp/B000123456?ref=tracking",
            "https://www.magazineluiza.com.br/p/produto/123/",
        ],
    )
    assert tracker.get_product.get(product_id).product.name == "Console"
    assert {link.retailer.value for link in tracker.get_product_links.get(product_id)} == {"amazon", "magalu"}

    tracker.update_product.update(
        product_id,
        "Console atualizado",
        "2.100,00",
        ["https://www.amazon.com.br/dp/B000123456"],
    )
    assert tracker.get_product.get(product_id).product.target_cents == 210000
    assert len(tracker.get_product_links.get(product_id)) == 1

    tracker.save_schedule.save("*/15 * * * *")
    assert tracker.get_schedule.get() == "*/15 * * * *"
    tracker.cancel_schedule.cancel()
    assert tracker.get_schedule.get() == ""


def test_price_tracker_exports_history_without_textual(tmp_path):
    tracker = build_database_adapters(tmp_path / "export-api.sqlite3")
    tracker.save_discord_settings.save("https://discord.com/api/webhooks/123456/token", "alertas")
    product_id = tracker.register_product.register(
        "Console", "2.000,00", ["https://www.amazon.com.br/dp/B000123456"]
    )
    link_id = tracker.get_product_links.get(product_id)[0].id
    tracker.database.record_price(link_id, 199900)

    csv_path = tmp_path / "api" / "historico.csv"
    row_count = tracker.export_price_history.export(csv_path)

    assert row_count == 1
    contents = csv_path.read_text(encoding="utf-8-sig")
    assert "Console;Amazon;https://www.amazon.com.br/dp/B000123456;1999,00;" in contents


def test_logging_configuration_writes_timestamped_log_and_is_repeatable(tmp_path, monkeypatch):
    log_path = tmp_path / "logs" / "app.log"
    monkeypatch.setenv("COMPARA_PRECO_LOG_FILE", str(log_path))
    monkeypatch.setenv("COMPARA_PRECO_LOG_LEVEL", "DEBUG")

    configure_logging()
    logger = __import__("logging").getLogger("compara_preco.test")
    logger.info("consulta de teste concluída")
    configure_logging()

    contents = log_path.read_text(encoding="utf-8")
    assert "INFO" in contents
    assert "compara_preco.test" in contents
    assert "consulta de teste concluída" in contents
    handlers = [handler for handler in __import__("logging").getLogger().handlers
                if getattr(handler, "_compara_preco_handler", False)]
    assert len(handlers) == 1
    assert isinstance(handlers[0], __import__("logging.handlers").handlers.RotatingFileHandler)


def test_store_persists_price_history_and_cascades_product_deletion(tmp_path):
    store = PriceStore(tmp_path / "prices.sqlite3")
    product_id = store.create_product(
        "Shoes", 29990, [("https://www.netshoes.com.br/p/shoe", "netshoes")]
    )
    link = store.links()[0]
    store.set_setting("discord_webhook_url", "https://discord.com/api/webhooks/test/token")
    store.set_setting("discord_channel", "alertas")
    store.record_price(link.id, 27990)

    with store.unit_of_work() as uow:
        latest = uow.prices.latest_prices_for_product(product_id)[0]
    assert latest.price.cents == 27990
    assert latest.extracted_at

    store.delete_product(product_id)
    with store.unit_of_work() as uow:
        assert uow.products.product_views() == []
    assert store.links() == []


def test_alembic_adopts_existing_sqlite_data_without_recreating_tables(tmp_path):
    database = tmp_path / "existing.sqlite3"
    with sqlite3.connect(database) as connection:
        connection.executescript(
            """
            CREATE TABLE products (id INTEGER PRIMARY KEY, name TEXT NOT NULL UNIQUE, target_cents INTEGER NOT NULL);
            CREATE TABLE links (id INTEGER PRIMARY KEY, product_id INTEGER NOT NULL, retailer TEXT NOT NULL, url TEXT NOT NULL UNIQUE);
            CREATE TABLE prices (id INTEGER PRIMARY KEY, link_id INTEGER NOT NULL, price_cents INTEGER NOT NULL,
                                 extracted_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP);
            CREATE INDEX prices_link_time ON prices(link_id, extracted_at DESC);
            CREATE TABLE alert_states (link_id INTEGER PRIMARY KEY, state TEXT NOT NULL);
            CREATE TABLE app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL);
            INSERT INTO products VALUES (7, 'Produto existente', 5000);
            INSERT INTO links VALUES (9, 7, 'amazon', 'https://www.amazon.com.br/dp/B000123456');
            INSERT INTO prices VALUES (11, 9, 4500, '2026-01-02T03:04:05Z');
            """
        )

    store = PriceStore(database)

    with store.unit_of_work() as uow:
        assert uow.products.product_views()[0].product.name == "Produto existente"
        assert uow.prices.latest_prices_for_product(7)[0].price.cents == 4500
    assert store.setting("cron") is None


def test_monitor_notifies_on_low_and_ten_percent_high_transitions(tmp_path, monkeypatch):
    store = PriceStore(tmp_path / "prices.sqlite3")
    product_id = store.create_product(
        "Shoes", 10000, [("https://www.netshoes.com.br/p/shoe", "netshoes")]
    )
    store.set_setting("discord_webhook_url", "https://discord.com/api/webhooks/test/token")
    store.set_setting("discord_channel", "alertas")
    link = store.links()[0]
    prices = iter(("R$ 100,00", "R$ 110,00", "R$ 110,00"))
    notifications: list[str] = []
    monkeypatch.setattr(monitor, "check_link", lambda *_: next(prices))
    monkeypatch.setattr(monitor, "send_discord_notification", lambda message, _webhook: notifications.append(message))
    price_monitor = PriceMonitor(store)

    price_monitor._check_one(object(), link)
    price_monitor._check_one(object(), link)
    price_monitor._check_one(object(), link)

    assert len(notifications) == 2
    assert "igual ou abaixo" in notifications[0]
    assert "10% acima" in notifications[1]
    with store.unit_of_work() as uow:
        latest = uow.prices.latest_prices_for_product(product_id)
    assert len(latest) == 1
    assert latest[0].price.cents == 11000


def test_monitor_only_notifies_above_target_through_inclusive_ten_percent_limit(tmp_path, monkeypatch):
    store = PriceStore(tmp_path / "threshold.sqlite3")
    store.create_product(
        "Console", 200000, [("https://www.amazon.com.br/dp/B000123456", "amazon")]
    )
    store.set_setting("discord_webhook_url", "https://discord.com/api/webhooks/test/token")
    store.set_setting("discord_channel", "alertas")
    link = store.links()[0]
    prices = iter(("2200.00", "2200.01"))
    notifications: list[str] = []
    monkeypatch.setattr(monitor, "check_link", lambda *_: next(prices))
    monkeypatch.setattr(
        monitor,
        "send_discord_notification",
        lambda message, _webhook: notifications.append(message),
    )
    price_monitor = PriceMonitor(store)

    price_monitor._check_one(object(), link)
    assert store.alert_state(link.id) == "high"
    price_monitor._check_one(object(), link)

    assert len(notifications) == 1
    assert "até 10% acima" in notifications[0]
    assert store.alert_state(link.id) is None


def test_price_history_returns_every_link_snapshot_in_time_order(tmp_path):
    store = PriceStore(tmp_path / "history.sqlite3")
    product_id = store.create_product(
        "Mochila",
        15000,
        [
            ("https://www.amazon.com.br/dp/B000123456", "amazon"),
            ("https://www.centauro.com.br/produto/1", "centauro"),
        ],
    )
    links = store.links(product_id)
    store.record_price(links[0].id, 14000)
    store.record_price(links[1].id, 14500)
    store.record_price(links[0].id, 13500)

    with store.unit_of_work() as uow:
        history = uow.prices.price_history()

    assert [row.price.cents for row in history] == [14000, 14500, 13500]
    assert [row.store.value for row in history] == ["amazon", "centauro", "amazon"]
    assert all(row.extracted_at.isoformat().endswith("+00:00") for row in history)


def test_stopping_tracking_deletes_product_links_prices_and_alerts(tmp_path):
    store = PriceStore(tmp_path / "tracking.sqlite3")
    product_id = store.create_product(
        "Mochila", 15000, [("https://www.amazon.com.br/dp/B000123456", "amazon")]
    )
    link_id = store.links()[0].id
    store.record_price(link_id, 14000)
    store.set_alert_state(link_id, "low")

    store.delete_product(product_id)

    with store.unit_of_work() as uow:
        assert uow.products.product_views() == []
    assert store.links() == []
    with store.unit_of_work() as uow:
        assert uow.prices.price_history() == []
    assert store.alert_state(link_id) is None


def test_tui_has_distinct_home_list_create_and_edit_screens(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPARA_PRECO_DB", str(tmp_path / "ui.sqlite3"))

    async def interact():
        app = PriceTrackerApp()
        async with app.run_test() as pilot:
            await pilot.pause()
            assert isinstance(app.screen, HomeScreen)
            app.operations.save_discord_settings.save("https://discord.com/api/webhooks/123456/token", "alertas")
            app.push_screen(app.product_form_screen())
            await pilot.pause()
            create_screen = app.screen
            create_screen.query_one("#name").value = "Tênis de trilha"
            create_screen.query_one("#target").value = "299,90"
            create_screen.query_one("#links").text = (
                "https://www.netshoes.com.br/p/shoe\nhttps://www.amazon.com.br/dp/B000123456"
            )
            create_screen.save()
            await pilot.pause()
            assert app.operations.list_products.list()[0].product.name == "Tênis de trilha"
            product_id = app.operations.list_products.list()[0].product.id
            link = next(link for link in app.operations.get_product_links.get(product_id) if link.retailer.value == "netshoes")
            app.operations.database.record_price(link.id, 27550)

            await pilot.click("#list")
            await pilot.pause()
            list_screen = app.screen
            assert isinstance(app.screen, ProductListScreen)
            assert len(list_screen.query_one("#products-table").rows) == 1
            assert list_screen.query_one("#products-table").columns

            table = list_screen.query_one("#products-table")
            table.move_cursor(row=0)
            await pilot.press("enter")
            await pilot.pause()
            assert list_screen.selected_id == product_id
            assert "Netshoes: R$ 275.50" in str(list_screen.query_one("#prices").render())
            assert "Menor preço: R$ 275,50 na Netshoes" in str(list_screen.query_one("#prices").render())
            assert not list_screen.query_one("#cheapest").disabled
            with patch("compara_preco.ui.app.webbrowser.open", return_value=True) as open_url:
                list_screen.open_cheapest_link()
            open_url.assert_called_once_with("https://www.netshoes.com.br/p/shoe")
            list_screen.toggle_product()
            await pilot.pause()
            confirmation = app.screen
            assert "Parar acompanhamento e excluir produto?" in str(
                confirmation.query_one("#confirmation-title").render()
            )
            confirmation.confirm()
            await pilot.pause()
            assert app.operations.list_products.list() == []
            assert app.operations.get_product_links.get(product_id) == []
            assert app.operations.get_price_history.get() == []

            product_id = app.operations.register_product.register(
                "Tênis atualizado", "299,90",
                ["https://www.netshoes.com.br/p/shoe", "https://www.centauro.com.br/produto/1"],
            )
            link = next(item for item in app.operations.get_product_links.get(product_id) if item.retailer.value == "netshoes")
            app.operations.database.record_price(link.id, 27550)

            app.push_screen(app.product_form_screen(product_id))
            await pilot.pause()
            edit_screen = app.screen
            assert edit_screen.query_one("#links").text.count("https://") == 2
            edit_screen.query_one("#name").value = "Tênis atualizado"
            edit_screen.query_one("#links").text = (
                "https://www.netshoes.com.br/p/shoe\nhttps://www.centauro.com.br/produto/1"
            )
            edit_screen.save()
            await pilot.pause()

            assert app.operations.get_product.get(product_id).product.name == "Tênis atualizado"
            assert {item.retailer.value for item in app.operations.get_product_links.get(product_id)} == {"netshoes", "centauro"}
            history = app.operations.get_price_history.get()
            assert len(history) == 1
            assert history[0].product_name == "Tênis atualizado"

    asyncio.run(interact())


def test_arrow_keys_move_focus_between_buttons_and_tab_still_works(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPARA_PRECO_DB", str(tmp_path / "keyboard.sqlite3"))

    async def interact():
        app = PriceTrackerApp()
        async with app.run_test() as pilot:
            await pilot.pause()
            home = app.screen
            first = home.query_one("#list")
            second = home.query_one("#create")
            third = home.query_one("#schedule")
            assert not home.query("#edit")
            first.focus()
            await pilot.press("right")
            assert app.focused is second
            await pilot.press("down")
            assert app.focused is third
            await pilot.press("tab")
            assert app.focused is not None

    asyncio.run(interact())


def test_schedule_back_returns_to_home_screen(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPARA_PRECO_DB", str(tmp_path / "schedule-ui.sqlite3"))

    async def interact():
        app = PriceTrackerApp()
        async with app.run_test() as pilot:
            await pilot.pause()
            home = app.screen
            app.push_screen(app.schedule_screen())
            await pilot.pause()
            assert isinstance(app.screen, ScheduleScreen)
            await pilot.click("#back")
            await pilot.pause()
            assert app.screen is home

    asyncio.run(interact())


def test_schedule_screen_cancels_automatic_checks_without_deleting_products(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPARA_PRECO_DB", str(tmp_path / "cancel-ui.sqlite3"))

    async def interact():
        app = PriceTrackerApp()
        async with app.run_test() as pilot:
            await pilot.pause()
            app.operations.save_discord_settings.save("https://discord.com/api/webhooks/123456/token", "alertas")
            product_id = app.operations.register_product.register(
                "Produto mantido", "100,00", ["https://www.amazon.com.br/dp/B000123456"]
            )
            app.operations.save_schedule.save("*/5 * * * *")
            app.push_screen(app.schedule_screen())
            await pilot.pause()
            screen = app.screen
            screen.cancel()

            assert app.operations.get_schedule.get() == ""
            assert app.operations.get_product.get(product_id).product.name == "Produto mantido"
            assert "canceladas" in str(screen.query_one("#schedule-status").render())

    asyncio.run(interact())


def test_price_monitor_persists_last_completion_time(tmp_path, monkeypatch):
    store = PriceStore(tmp_path / "last-check.sqlite3")
    monkeypatch.setattr(monitor.PriceMonitor, "_run_locked", lambda *_: (0, 0))

    PriceMonitor(store).run()

    completed_at = store.last_check_completed_at()
    assert completed_at is not None
    assert completed_at.endswith("+00:00")


def test_in_process_scheduler_replaces_and_cancels_the_single_schedule(tmp_path):
    tracker = build_database_adapters(tmp_path / "scheduler.sqlite3")
    scheduler = tracker.scheduler
    scheduler.start(None, tracker.run_price_check)
    try:
        tracker.save_schedule.save("*/5 * * * *")
        scheduler.set_schedule(tracker.get_schedule.get())
        first_job = scheduler._scheduler.get_job("price-check")
        assert first_job is not None
        assert str(first_job.trigger.fields[6]) == "*/5"

        tracker.save_schedule.save("*/10 * * * *")
        scheduler.set_schedule(tracker.get_schedule.get())
        jobs = scheduler._scheduler.get_jobs()
        assert len(jobs) == 1
        assert str(jobs[0].trigger.fields[6]) == "*/10"

        tracker.cancel_schedule.cancel()
        scheduler.set_schedule(None)
        assert scheduler._scheduler.get_jobs() == []
    finally:
        scheduler.shutdown()


def test_saved_schedule_runs_only_for_the_application_lifetime(tmp_path):
    app = PriceTrackerApp(build_database_adapters(tmp_path / "app-schedule.sqlite3"))
    app.operations.save_schedule.save("* * * * *")
    scheduler = app.operations.scheduler

    async def interact():
        async with app.run_test():
            assert scheduler._scheduler.running
            jobs = scheduler._scheduler.get_jobs()
            assert len(jobs) == 1
            assert jobs[0].id == "price-check"

    asyncio.run(interact())
    assert not scheduler._scheduler.running


def test_price_monitor_runs_one_browser_per_retailer_in_parallel(tmp_path, monkeypatch):
    store = PriceStore(tmp_path / "parallel-check.sqlite3")
    product_id = store.create_product(
        "Items",
        50000,
        [
            ("https://www.amazon.com.br/dp/B000000001", "amazon"),
            ("https://www.amazon.com.br/dp/B000000002", "amazon"),
            ("https://www.centauro.com.br/produto/1", "centauro"),
        ],
    )
    links = store.links(product_id)
    driver_retailers: dict[object, set[str]] = {}
    driver_lock = threading.Lock()
    current_workers = 0
    maximum_workers = 0

    class FakeDriver:
        def __init__(self):
            self.closed = False

        def quit(self):
            self.closed = True

    drivers: list[FakeDriver] = []

    def create_driver():
        driver = FakeDriver()
        drivers.append(driver)
        return driver

    def fake_check(_self, driver, link, _run_id):
        nonlocal current_workers, maximum_workers
        with driver_lock:
            driver_retailers.setdefault(driver, set()).add(link.store.value)
            current_workers += 1
            maximum_workers = max(maximum_workers, current_workers)
        time.sleep(0.06)
        with driver_lock:
            current_workers -= 1
        return True

    monkeypatch.setattr(monitor, "create_firefox_driver", create_driver)
    monkeypatch.setattr(PriceMonitor, "_check_one", fake_check)

    checked, failed = PriceMonitor(store)._run_locked("parallel")

    assert (checked, failed) == (3, 0)
    assert maximum_workers >= 2
    assert len(drivers) == 2
    assert all(len(retailers) == 1 for retailers in driver_retailers.values())
    assert all(driver.closed for driver in drivers)


def test_home_screen_has_manual_check_and_displays_completion_time(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPARA_PRECO_DB", str(tmp_path / "home-check.sqlite3"))

    async def interact():
        app = PriceTrackerApp()
        async with app.run_test() as pilot:
            await pilot.pause()
            home = app.screen
            assert home.query_one("#run").label == "Consultar agora"
            app.operations.database.set_setting("last_check_completed_at", "2026-12-05T19:45:00+00:00")
            home._show_last_check()
            assert "2026-12-05 19:45:00 UTC" in str(home.query_one("#home-status").render())

    asyncio.run(interact())


def test_manual_check_updates_home_status_after_success(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPARA_PRECO_DB", str(tmp_path / "manual-check-status.sqlite3"))

    async def interact():
        app = PriceTrackerApp()
        async with app.run_test() as pilot:
            await pilot.pause()
            home = app.screen
            result = type("Result", (), {"checked_count": 4, "failed_count": 1})()
            monkeypatch.setattr(type(app.operations.run_price_check), "__call__", lambda _self: result)
            app.operations.database.set_setting(
                "last_check_completed_at", "2026-12-06T12:30:00+00:00"
            )
            await pilot.click("#run")
            await pilot.pause(0.2)

            status = str(home.query_one("#home-status").render())
            assert "4 link(s) consultado(s)" in status
            assert "1 falha(s)" in status
            assert "2026-12-06 12:30:00 UTC" in status
            assert not home.query_one("#run").disabled

    asyncio.run(interact())


def test_home_screen_shows_scheduled_check_and_refreshes_when_it_ends(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPARA_PRECO_DB", str(tmp_path / "scheduled-check-status.sqlite3"))

    async def interact():
        app = PriceTrackerApp()
        async with app.run_test() as pilot:
            await pilot.pause()
            state = {"running": True}
            status_type = type(app.operations.get_price_check_status)
            monkeypatch.setattr(status_type, "is_running", lambda _self: state["running"])
            home = app.screen
            home._refresh_check_status()

            assert "Consulta em andamento" in str(home.query_one("#home-status").render())
            assert home.query_one("#run").disabled

            state["running"] = False
            home._refresh_check_status()

            assert not home.query_one("#run").disabled
            assert "Nenhum produto cadastrado" in str(home.query_one("#home-status").render())

    asyncio.run(interact())


def test_product_without_price_disables_cheapest_link_action(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPARA_PRECO_DB", str(tmp_path / "no-prices.sqlite3"))

    async def interact():
        app = PriceTrackerApp()
        async with app.run_test() as pilot:
            await pilot.pause()
            app.operations.save_discord_settings.save("https://discord.com/api/webhooks/123456/token", "alertas")
            product_id = app.operations.register_product.register(
                "Produto novo", "100,00", ["https://www.amazon.com.br/dp/B000123456"]
            )
            list_screen = app.product_list_screen()
            app.push_screen(list_screen)
            await pilot.pause()
            list_screen = app.screen
            list_screen._show_selected(product_id)
            assert list_screen.cheapest_url is None
            assert list_screen.query_one("#cheapest").disabled
            assert "Ainda não há preços consultados" in str(list_screen.query_one("#prices").render())

    asyncio.run(interact())


def test_cheapest_link_action_is_visible_on_compact_terminal(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPARA_PRECO_DB", str(tmp_path / "compact-list.sqlite3"))

    async def interact():
        app = PriceTrackerApp()
        async with app.run_test(size=(80, 24)) as pilot:
            await pilot.pause()
            app.push_screen(app.product_list_screen())
            await pilot.pause()
            list_screen = app.screen
            cheapest = list_screen.query_one("#cheapest")
            assert cheapest.visible
            assert cheapest.region.height > 0

    asyncio.run(interact())


def test_manual_check_worker_keeps_app_open_and_logs_browser_failure(tmp_path, monkeypatch, caplog):
    monkeypatch.setenv("COMPARA_PRECO_DB", str(tmp_path / "manual-check-worker.sqlite3"))

    async def interact():
        from selenium.common.exceptions import WebDriverException

        check_started = threading.Event()
        finish_check = threading.Event()
        app = PriceTrackerApp()
        async with app.run_test() as pilot:
            await pilot.pause()
            home = app.screen
            app.operations.save_discord_settings.save(
                "https://discord.com/api/webhooks/123456/token", "alertas"
            )
            app.operations.register_product.register(
                "WD40", "100,00", ["https://www.magazineluiza.com.br/p/produto/123/"]
            )

            def fail_driver_start():
                check_started.set()
                finish_check.wait(5)
                raise WebDriverException("geckodriver failed to start")

            monkeypatch.setattr(monitor, "create_firefox_driver", fail_driver_start)

            await pilot.click("#run")
            assert await asyncio.to_thread(check_started.wait, 2)
            assert app.screen is home
            assert "Consulta em andamento" in str(home.query_one("#home-status").render())
            finish_check.set()
            await pilot.pause(0.2)

            assert app.screen is home
            assert not home.query_one("#run").disabled
            assert "1 falha(s)" in str(home.query_one("#home-status").render())
            assert "falha ao iniciar Firefox" in caplog.text

    asyncio.run(interact())


def test_manual_check_base_exception_does_not_close_tui(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPARA_PRECO_DB", str(tmp_path / "manual-check-system-exit.sqlite3"))

    async def interact():
        app = PriceTrackerApp()
        async with app.run_test() as pilot:
            await pilot.pause()
            home = app.screen

            def stop_check(_self):
                raise SystemExit("simulated query exit")

            monkeypatch.setattr(type(app.operations.run_price_check), "__call__", stop_check)

            await pilot.click("#run")
            await pilot.pause(0.2)

            assert app.screen is home
            assert "Falha na consulta" in str(home.query_one("#home-status").render())
            assert not home.query_one("#run").disabled

    asyncio.run(interact())


def test_saving_discord_settings_returns_home_without_error(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPARA_PRECO_DB", str(tmp_path / "discord-settings-status.sqlite3"))

    async def interact():
        app = PriceTrackerApp()
        async with app.run_test() as pilot:
            await pilot.pause()
            await pilot.click("#discord")
            await pilot.pause()

            settings = app.screen
            settings.query_one("#webhook").value = "https://discord.com/api/webhooks/123456/token"
            settings.query_one("#channel").value = "alertas"
            await pilot.click("#save")
            await pilot.pause()

            assert isinstance(app.screen, HomeScreen)
            assert app.operations.get_discord_settings.is_configured()

    asyncio.run(interact())


def test_discord_save_button_fits_compact_terminal(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPARA_PRECO_DB", str(tmp_path / "discord-button-layout.sqlite3"))

    async def interact():
        app = PriceTrackerApp()
        async with app.run_test(size=(80, 16)) as pilot:
            await pilot.pause()
            await pilot.click("#discord")
            await pilot.pause()

            save = app.screen.query_one("#save")
            assert save.region.height > 0
            assert save.region.bottom <= app.size.height
            assert "Salvar" in app.export_screenshot()

    asyncio.run(interact())


def test_product_form_links_and_save_are_visible_on_compact_terminal(tmp_path, monkeypatch):
    monkeypatch.setenv("COMPARA_PRECO_DB", str(tmp_path / "compact-product-form.sqlite3"))

    async def interact():
        app = PriceTrackerApp()
        async with app.run_test(size=(80, 16)) as pilot:
            await pilot.pause()
            app.push_screen(app.product_form_screen())
            await pilot.pause()

            screenshot = app.export_screenshot()
            assert "Salvar" in screenshot
            save = app.screen.query_one("#save")
            assert save.region.bottom <= app.size.height

            content = app.screen.query_one("#product-form-content")
            assert content.is_scrollable
            await pilot.press("pagedown")
            await pilot.pause()

            screenshot = app.export_screenshot()
            assert content.scroll_y > 0
            assert "Links" in screenshot
            assert "Salvar" in screenshot

    asyncio.run(interact())
