"""Read the persisted automatic price-check cron expression."""

from compara_preco.use_cases.ports import UnitOfWork


class GetSchedule:
    def __init__(self, unit_of_work: UnitOfWork):
        self.unit_of_work = unit_of_work

    def __call__(self) -> str | None:
        with self.unit_of_work as uow:
            return uow.settings.get("cron")

    def get(self) -> str | None:
        return self()
