"""Own the single in-process price-check schedule for the application lifetime."""

from collections.abc import Callable
import os
from pathlib import Path
import shlex
import signal
import subprocess

from apscheduler.jobstores.base import JobLookupError
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from compara_preco.use_cases.ports import SchedulerController


class InProcessSchedulerAdapter(SchedulerController):
    def __init__(self, database_path: str | Path) -> None:
        self.database_path = Path(database_path)
        self._scheduler = BackgroundScheduler()
        self._price_check: Callable[[], object] | None = None

    def start(self, expression: str | None, price_check: Callable[[], object]) -> None:
        self._stop_legacy_worker()
        self._price_check = price_check
        if expression:
            self._set_schedule(expression)
        if not self._scheduler.running:
            self._scheduler.start()

    def set_schedule(self, expression: str | None) -> None:
        if expression:
            self._set_schedule(expression)
        else:
            try:
                self._scheduler.remove_job("price-check")
            except JobLookupError:
                pass

    def _set_schedule(self, expression: str) -> None:
        if self._price_check is None:
            raise RuntimeError("O agendador ainda não foi iniciado")
        self._scheduler.add_job(
            self._price_check,
            CronTrigger.from_crontab(expression),
            id="price-check",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )

    def shutdown(self) -> None:
        if self._scheduler.running:
            self._scheduler.shutdown(wait=True)

    def _stop_legacy_worker(self) -> None:
        lock_path = self.database_path.with_name(f"{self.database_path.name}.scheduler.pid")
        try:
            value = lock_path.read_text(encoding="ascii").strip()
            pid = int(value)
            command = subprocess.run(
                ["ps", "-p", str(pid), "-o", "command="],
                capture_output=True,
                text=True,
                check=False,
                timeout=2,
            ).stdout
            command_args = shlex.split(command)
        except (OSError, ValueError, subprocess.SubprocessError):
            return

        if any(
            command_args[index:index + 2] == ["-m", "compara_preco.scheduler_worker"]
            for index in range(len(command_args) - 1)
        ):
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
