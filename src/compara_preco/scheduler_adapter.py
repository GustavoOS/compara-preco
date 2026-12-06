"""Detached-worker controller adapter used at application composition time."""

from pathlib import Path

from compara_preco.use_cases.ports import SchedulerController


class DetachedSchedulerAdapter(SchedulerController):
    def __init__(self, database_path: str | Path) -> None:
        self.database_path = str(database_path)

    def ensure_running(self, database_path: str | Path | None = None) -> str:
        from compara_preco.scheduler_worker import ensure_worker, worker_running

        if database_path is not None and Path(database_path).resolve() != Path(self.database_path).resolve():
            self.database_path = str(database_path)
        ensure_worker(self.database_path)
        return "ativo" if worker_running(self.database_path) else "inicializando"
