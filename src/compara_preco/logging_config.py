"""Application logging configuration for rotating file output."""

import logging
import os
from logging.handlers import RotatingFileHandler
from pathlib import Path


def configure_logging() -> None:
    level_name = os.environ.get("COMPARA_PRECO_LOG_LEVEL", "INFO").upper()
    level = getattr(logging, level_name, None)
    if not isinstance(level, int):
        raise ValueError(f"Nível de log inválido: {level_name}")

    configured_log = os.environ.get("COMPARA_PRECO_LOG_FILE")
    if configured_log:
        log_path = Path(configured_log)
    else:
        database_value = os.environ.get("COMPARA_PRECO_DB")
        if database_value:
            database_path = Path(database_value).expanduser().resolve()
            log_path = database_path.parent / "compara-preco.log"
        else:
            log_path = Path("compara-preco.log")
    log_path.parent.mkdir(parents=True, exist_ok=True)
    formatter = logging.Formatter(
        fmt="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    root = logging.getLogger()
    root.setLevel(level)
    for handler in root.handlers[:]:
        if getattr(handler, "_compara_preco_handler", False):
            root.removeHandler(handler)
            handler.close()

    file_handler = RotatingFileHandler(
        log_path, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    file_handler.setFormatter(formatter)
    file_handler._compara_preco_handler = True
    root.addHandler(file_handler)

    logging.getLogger("selenium").setLevel(max(level, logging.WARNING))
    logging.getLogger("urllib3").setLevel(max(level, logging.WARNING))
    logging.getLogger(__name__).info(
        "Logging configured: level=%s file=%s rotation=5MiB x 3",
        level_name,
        log_path,
    )
