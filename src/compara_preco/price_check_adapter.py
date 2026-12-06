"""Selenium implementation of the price-check runner port."""

from compara_preco.core.entities import PriceCheckResult
from compara_preco.use_cases.ports import CatalogPriceChecker
from compara_preco.monitor import PriceMonitor


class SeleniumPriceCheckRunner(CatalogPriceChecker):
    def __init__(self, monitor: PriceMonitor) -> None:
        self.monitor = monitor

    def __call__(self) -> PriceCheckResult:
        return self.monitor.run(completion_callback=lambda _completed_at: None)
