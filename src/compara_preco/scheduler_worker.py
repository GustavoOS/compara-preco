"""Detached scheduler process; continues checking prices after the TUI exits."""

import logging
import os
import signal
import subprocess
import sys
from pathlib import Path
from threading import Event

from apscheduler.jobstores.base import JobLookupError
from apscheduler.schedulers.background import BackgroundScheduler
from apscheduler.triggers.cron import CronTrigger

from compara_preco.composition import build_database_adapters
from compara_preco.logging_config import configure_logging
from compara_preco.use_cases.cancel_schedule import CancelSchedule
from compara_preco.use_cases.save_schedule import SaveSchedule

logger = logging.getLogger(__name__)
_children: list[subprocess.Popen] = []


def lock_path(database: str | Path) -> Path:
    database_path = Path(database).expanduser().resolve()
    return database_path.with_name(f"{database_path.name}.scheduler.pid")


def _process_is_running(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def acquire_lock(path: str | Path) -> bool:
    """Atomically ensure a single worker exists for a database."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    while True:
        try:
            with path.open("x", encoding="ascii") as lock_file:
                lock_file.write(str(os.getpid()))
            return True
        except FileExistsError:
            try:
                existing_pid = int(path.read_text(encoding="ascii").strip())
            except (OSError, ValueError):
                existing_pid = -1
            if existing_pid > 0 and _process_is_running(existing_pid):
                return False
            try:
                path.unlink()
            except FileNotFoundError:
                pass


def release_lock(path: str | Path) -> None:
    path = Path(path)
    try:
        if path.read_text(encoding="ascii").strip() == str(os.getpid()):
            path.unlink()
    except FileNotFoundError:
        pass


def ensure_worker(database: str | Path) -> bool:
    """Launch one detached worker for database; return False if already active."""
    database_path = Path(database).expanduser().resolve()
    worker_lock = lock_path(database_path)
    worker_lock.parent.mkdir(parents=True, exist_ok=True)
    started_token = f"starting:{os.getpid()}"
    try:
        with worker_lock.open("x", encoding="ascii") as lock_file:
            lock_file.write(started_token)
    except FileExistsError:
        try:
            contents = worker_lock.read_text(encoding="ascii").strip()
            if contents.startswith("starting:"):
                starter_pid = int(contents.removeprefix("starting:"))
                if starter_pid > 0 and _process_is_running(starter_pid):
                    return False
                pid = -1
            else:
                pid = int(contents)
        except (OSError, ValueError):
            pid = -1
        if pid > 0 and _process_is_running(pid):
            return False
        try:
            worker_lock.unlink()
        except FileNotFoundError:
            pass
        return ensure_worker(database_path)
    try:
        environment = os.environ.copy()
        environment["COMPARA_PRECO_DB"] = str(database_path)
        environment["COMPARA_PRECO_WORKER_LOCK_FILE"] = str(worker_lock)
        environment["COMPARA_PRECO_WORKER_START_TOKEN"] = started_token
        child = subprocess.Popen(
            [sys.executable, "-m", "compara_preco.scheduler_worker"],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=environment,
            start_new_session=True,
        )
    except Exception:
        try:
            if worker_lock.read_text(encoding="ascii").strip() == started_token:
                worker_lock.unlink()
        except FileNotFoundError:
            pass
        raise
    try:
        if worker_lock.read_text(encoding="ascii").strip() == started_token:
            worker_lock.write_text(str(child.pid), encoding="ascii")
    except FileNotFoundError:
        logger.warning("Worker pid lock desapareceu durante a inicialização pid=%s", child.pid)
    _children.append(child)
    logger.info("Worker de agendamento iniciado pid=%s database=%s", child.pid, database_path)
    return True


def worker_running(database: str | Path) -> bool:
    pid_path = lock_path(database)
    try:
        value = pid_path.read_text(encoding="ascii").strip()
        if value.startswith("starting:"):
            return False
        pid = int(value)
    except (OSError, ValueError):
        return False
    return pid > 0 and _process_is_running(pid)


def sync_schedule(
    scheduler: BackgroundScheduler,
    read_schedule,
    save_schedule,
    cancel_schedule,
    price_checks: RunPriceCheck,
    loaded_expression: str | None = None,
) -> str | None:
    expression = read_schedule()
    if not expression:
        if loaded_expression:
            try:
                scheduler.remove_job("price-check")
            except JobLookupError:
                pass
            cancel_schedule()
            logger.info("Consultas automáticas canceladas")
        return ""
    if loaded_expression != expression:
        trigger = CronTrigger.from_crontab(save_schedule(expression))
        scheduler.add_job(
            price_checks,
            trigger,
            id="price-check",
            replace_existing=True,
            max_instances=1,
            coalesce=True,
        )
        logger.info("Agendamento do worker carregado cron=%r", expression)
    return expression


def run_worker() -> None:
    configure_logging()
    database = Path(os.environ.get("COMPARA_PRECO_DB", "compara-preco.sqlite3")).expanduser().resolve()
    pid_file = Path(os.environ.get("COMPARA_PRECO_WORKER_LOCK_FILE", lock_path(database)))
    pid_file.parent.mkdir(parents=True, exist_ok=True)
    worker_lock_owned = False
    try:
        lock_contents = pid_file.read_text(encoding="ascii").strip()
    except OSError:
        lock_contents = ""
    start_token = os.environ.get("COMPARA_PRECO_WORKER_START_TOKEN")
    if start_token and lock_contents == start_token:
        pid_file.write_text(str(os.getpid()), encoding="ascii")
        worker_lock_owned = True
    elif lock_contents.startswith("starting:"):
        try:
            starter_pid = int(lock_contents.removeprefix("starting:"))
        except ValueError:
            starter_pid = -1
        if starter_pid > 0 and _process_is_running(starter_pid):
            logger.info("Aguardando inicializador do worker pid=%s", starter_pid)
            return
        try:
            pid_file.unlink()
        except FileNotFoundError:
            pass
        if not acquire_lock(pid_file):
            return
        pid_file.write_text(str(os.getpid()), encoding="ascii")
        worker_lock_owned = True
    else:
        try:
            existing_pid = int(lock_contents)
        except ValueError:
            existing_pid = -1
        if existing_pid == os.getpid():
            worker_lock_owned = True
        elif existing_pid > 0 and _process_is_running(existing_pid):
            logger.info("Outro worker já está ativo para database=%s", database)
            return
        else:
            try:
                pid_file.unlink()
            except FileNotFoundError:
                pass
            if not acquire_lock(pid_file):
                logger.info("Outro worker já está ativo para database=%s", database)
                return
            pid_file.write_text(str(os.getpid()), encoding="ascii")
            worker_lock_owned = True
    stopping = Event()

    def stop(_signal, _frame):
        stopping.set()

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    adapters = build_database_adapters(database)
    store = adapters.database
    read_schedule = adapters.get_schedule.get
    save_schedule = adapters.save_schedule
    cancel_schedule = adapters.cancel_schedule
    price_checks = adapters.run_price_check
    if read_schedule() is None:
        save_schedule("0 * * * *")
    scheduler = BackgroundScheduler()
    try:
        loaded_expression = sync_schedule(scheduler, read_schedule, save_schedule, cancel_schedule, price_checks)
        scheduler.start()
        logger.info("Worker de agendamento ativo database=%s", database)
        while not stopping.wait(2):
            try:
                loaded_expression = sync_schedule(
                    scheduler, read_schedule, save_schedule, cancel_schedule, price_checks, loaded_expression
                )
            except Exception:
                logger.exception("Falha ao atualizar o agendamento persistido")
    finally:
        if scheduler.running:
            scheduler.shutdown(wait=False)
        if worker_lock_owned:
            release_lock(pid_file)
        logger.info("Worker de agendamento encerrado database=%s", database)


if __name__ == "__main__":
    run_worker()
