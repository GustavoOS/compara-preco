"""Save one validated cron schedule for the current application session."""

from apscheduler.triggers.cron import CronTrigger

from compara_preco.use_cases.ports import UnitOfWork


class SaveSchedule:
    def __init__(self, unit_of_work: UnitOfWork):
        self.unit_of_work = unit_of_work

    def __call__(self, expression: str) -> str:
        expression = expression.strip()
        CronTrigger.from_crontab(expression)
        with self.unit_of_work as uow:
            uow.settings.set("cron", expression)
            uow.commit()
        return expression

    def save(self, expression: str) -> str:
        return self(expression)
