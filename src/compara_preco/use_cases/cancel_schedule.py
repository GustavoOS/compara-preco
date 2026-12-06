"""Cancel automatic checks while retaining products and price history."""

from compara_preco.use_cases.ports import UnitOfWork


class CancelSchedule:
    def __init__(self, unit_of_work: UnitOfWork):
        self.unit_of_work = unit_of_work

    def __call__(self) -> None:
        with self.unit_of_work as uow:
            uow.settings.set("cron", "")
            uow.commit()

    def cancel(self) -> None:
        self()
