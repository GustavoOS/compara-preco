"""Application composition root: bind use cases to SQL and scraping adapters."""

from dataclasses import dataclass
from pathlib import Path

from compara_preco.monitor import PriceMonitor
from compara_preco.price_check_adapter import SeleniumPriceCheckRunner
from compara_preco.scheduler_adapter import InProcessSchedulerAdapter
from compara_preco.storage import PriceStore
from compara_preco.use_cases.cancel_schedule import CancelSchedule
from compara_preco.use_cases.delete_product import DeleteProduct
from compara_preco.use_cases.export_price_history import ExportPriceHistory
from compara_preco.use_cases.get_discord_settings import GetDiscordSettings
from compara_preco.use_cases.get_last_check import GetLastCheck
from compara_preco.use_cases.get_price_history import GetPriceHistory
from compara_preco.use_cases.get_product import GetProduct
from compara_preco.use_cases.get_product_links import GetProductLinks
from compara_preco.use_cases.get_product_prices import GetProductPrices
from compara_preco.use_cases.get_price_check_status import GetPriceCheckStatus
from compara_preco.use_cases.get_schedule import GetSchedule
from compara_preco.use_cases.list_products import ListProducts
from compara_preco.use_cases.register_product import RegisterProduct
from compara_preco.use_cases.run_price_check import RunPriceCheck
from compara_preco.use_cases.save_discord_settings import SaveDiscordSettings
from compara_preco.use_cases.save_schedule import SaveSchedule
from compara_preco.use_cases.update_product import UpdateProduct


@dataclass(frozen=True)
class DatabaseAdapters:
    database: PriceStore
    register_product: RegisterProduct
    update_product: UpdateProduct
    delete_product: DeleteProduct
    list_products: ListProducts
    get_product: GetProduct
    get_product_prices: GetProductPrices
    get_product_links: GetProductLinks
    get_discord_settings: GetDiscordSettings
    save_discord_settings: SaveDiscordSettings
    save_schedule: SaveSchedule
    cancel_schedule: CancelSchedule
    get_last_check: GetLastCheck
    get_price_history: GetPriceHistory
    export_price_history: ExportPriceHistory
    scheduler: InProcessSchedulerAdapter
    get_schedule: GetSchedule
    run_price_check: RunPriceCheck
    get_price_check_status: GetPriceCheckStatus


def build_database_adapters(database: str | Path = "compara-preco.sqlite3") -> DatabaseAdapters:
    store = PriceStore(database)
    unit_of_work = store.unit_of_work()
    scheduler = InProcessSchedulerAdapter(store.path)
    monitor = PriceMonitor(store)
    runner = SeleniumPriceCheckRunner(monitor)
    return DatabaseAdapters(
        database=store,
        register_product=RegisterProduct(unit_of_work),
        update_product=UpdateProduct(unit_of_work),
        delete_product=DeleteProduct(unit_of_work),
        list_products=ListProducts(unit_of_work),
        get_product=GetProduct(unit_of_work),
        get_product_prices=GetProductPrices(unit_of_work),
        get_product_links=GetProductLinks(unit_of_work),
        get_discord_settings=GetDiscordSettings(unit_of_work),
        save_discord_settings=SaveDiscordSettings(unit_of_work),
        save_schedule=SaveSchedule(unit_of_work),
        cancel_schedule=CancelSchedule(unit_of_work),
        get_last_check=GetLastCheck(unit_of_work),
        get_price_history=GetPriceHistory(unit_of_work),
        export_price_history=ExportPriceHistory(GetPriceHistory(unit_of_work)),
        scheduler=scheduler,
        get_schedule=GetSchedule(unit_of_work),
        run_price_check=RunPriceCheck(runner, unit_of_work),
        get_price_check_status=GetPriceCheckStatus(unit_of_work),
    )
