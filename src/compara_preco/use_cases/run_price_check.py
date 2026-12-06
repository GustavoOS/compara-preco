"""Coordinate one complete extraction run and persist its completion time."""

from datetime import UTC, datetime
import os

from compara_preco.core.entities import PriceCheckResult
from compara_preco.use_cases.ports import CatalogPriceChecker, UnitOfWork


class RunPriceCheck:
    def __init__(self, checker: CatalogPriceChecker, unit_of_work: UnitOfWork) -> None:
        self.checker = checker
        self.unit_of_work = unit_of_work

    def __call__(self) -> PriceCheckResult:
        owner_pid = str(os.getpid())
        with self.unit_of_work as uow:
            uow.settings.set("price_check_running_pid", owner_pid)
            uow.commit()
        try:
            return self.checker()
        finally:
            with self.unit_of_work as uow:
                uow.settings.set("last_check_completed_at", datetime.now(UTC).isoformat())
                if uow.settings.get("price_check_running_pid") == owner_pid:
                    uow.settings.set("price_check_running_pid", "")
                uow.commit()
