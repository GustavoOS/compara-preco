"""Read Discord webhook configuration."""

from compara_preco.core.entities import DiscordSettings
from compara_preco.use_cases.ports import UnitOfWork


class GetDiscordSettings:
    def __init__(self, unit_of_work: UnitOfWork):
        self.unit_of_work = unit_of_work

    def get(self) -> DiscordSettings | None:
        with self.unit_of_work as uow:
            return uow.settings.discord_settings()

    def is_configured(self) -> bool:
        return self.get() is not None
