"""Read completion time for the most recent catalog check."""


from compara_preco.use_cases.ports import UnitOfWork


class GetLastCheck:
    def __init__(self, unit_of_work: UnitOfWork):
        self.unit_of_work = unit_of_work

    def get(self) -> str | None:
        with self.unit_of_work as uow:
            return uow.settings.get("last_check_completed_at")
