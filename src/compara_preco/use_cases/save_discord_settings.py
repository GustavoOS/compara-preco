"""Validate and save Discord webhook/channel settings."""

from urllib.parse import urlsplit

from compara_preco.use_cases.ports import UnitOfWork


class SaveDiscordSettings:
    def __init__(self, unit_of_work: UnitOfWork):
        self.unit_of_work = unit_of_work

    def save(self, webhook: str, channel: str) -> None:
        webhook = webhook.strip()
        channel = channel.strip().lstrip("#")
        parsed = urlsplit(webhook)
        parts = parsed.path.rstrip("/").split("/")
        if (
            parsed.scheme != "https"
            or parsed.hostname not in {"discord.com", "discordapp.com"}
            or not parsed.path.startswith("/api/webhooks/")
            or len(parts) != 5
            or not parts[3].isdigit()
            or not parts[4]
            or parsed.username is not None
            or parsed.password is not None
        ):
            raise ValueError("Informe uma URL HTTPS válida de webhook do Discord.")
        if not channel:
            raise ValueError("Informe o nome do canal.")
        with self.unit_of_work as uow:
            uow.settings.set("discord_webhook_url", webhook)
            uow.settings.set("discord_channel", channel)
            uow.commit()
