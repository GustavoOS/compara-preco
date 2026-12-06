"""Scheduled price extraction and Discord alert delivery."""

import logging
import json
import re
import time
from datetime import UTC, datetime
from concurrent.futures import ThreadPoolExecutor, as_completed
from threading import Lock
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import uuid4

from compara_preco.check_price import (
    check_amazon_price,
    check_magalu_price,
    check_price,
    create_firefox_driver,
)
from compara_preco.core.entities import PriceCheckLink, PriceCheckResult
from compara_preco.selectors.centauro import CENTAURO_EXTRACTOR, CENTAURO_SELECTORS
from compara_preco.selectors.mercadolivre import MERCADOLIVRE_EXTRACTOR, MERCADOLIVRE_SELECTORS
from compara_preco.selectors.netshoes import NETSHOES_EXTRACTOR, NETSHOES_SELECTORS
from compara_preco.storage import PriceStore
from compara_preco.store_links import RETAILER_NAMES

logger = logging.getLogger(__name__)


def price_to_cents(value: str) -> int:
    """Parse the Brazilian or decimal formats returned by the existing extractors."""
    cleaned = re.sub(r"[^\d,.]", "", value)
    if "," in cleaned:
        cleaned = cleaned.replace(".", "").replace(",", ".")
    try:
        amount = Decimal(cleaned).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    except InvalidOperation as error:
        raise ValueError(f"Could not parse extracted price: {value!r}") from error
    cents = int(amount * 100)
    if cents <= 0:
        raise ValueError(f"Extracted price must be greater than zero: {value!r}")
    return cents


def send_discord_notification(message: str, webhook: str) -> None:
    if not webhook:
        raise RuntimeError("Webhook do Discord não configurado no banco de dados")
    request = Request(
        webhook,
        data=json.dumps({"content": message}).encode("utf-8"),
        headers={"Content-Type": "application/json", "User-Agent": "compara-preco/0.1"},
        method="POST",
    )
    try:
        with urlopen(request, timeout=15) as response:
            if response.status >= 300:
                raise RuntimeError(f"Discord webhook returned HTTP {response.status}")
    except (HTTPError, URLError) as error:
        raise RuntimeError(f"Discord notification failed: {error}") from error


def check_link(driver, retailer: str, url: str) -> str:
    if retailer == "amazon":
        return check_amazon_price(driver, url)
    if retailer == "magalu":
        return check_magalu_price(driver, url)
    extractors = {
        "mercadolivre": (MERCADOLIVRE_SELECTORS, MERCADOLIVRE_EXTRACTOR),
        "netshoes": (NETSHOES_SELECTORS, NETSHOES_EXTRACTOR),
        "centauro": (CENTAURO_SELECTORS, CENTAURO_EXTRACTOR),
    }
    selectors, extractor = extractors[retailer]
    return check_price(driver, url, selectors["price"], extractor)


class PriceMonitor:
    def __init__(self, store: PriceStore) -> None:
        self.store = store
        self._run_lock = Lock()

    def run(self, completion_callback=None) -> PriceCheckResult:
        run_id = uuid4().hex[:8]
        if not self._run_lock.acquire(blocking=False):
            logger.warning("run_id=%s consulta ignorada: já existe outra execução em andamento", run_id)
            return PriceCheckResult(0, 0)
        started = time.monotonic()
        logger.info("run_id=%s início da consulta de preços", run_id)
        try:
            result = self._run_locked(run_id)
            logger.info(
                "run_id=%s consulta concluída checked=%d failed=%d duration_seconds=%.2f",
                run_id,
                result.checked_count,
                result.failed_count,
                time.monotonic() - started,
            )
            return result
        except Exception:
            logger.exception(
                "run_id=%s consulta abortada duration_seconds=%.2f",
                run_id,
                time.monotonic() - started,
            )
            return PriceCheckResult(0, 0)
        finally:
            try:
                completed_at = datetime.now(UTC).isoformat()
                if completion_callback is None:
                    self._mark_completed(completed_at)
                else:
                    completion_callback(completed_at)
            except Exception:
                logger.exception("run_id=%s falha ao salvar horário de conclusão", run_id)
            self._run_lock.release()

    def _mark_completed(self, completed_at: str) -> None:
        self.store.set_setting("last_check_completed_at", completed_at)

    def _run_locked(self, run_id: str) -> PriceCheckResult:
        links = self.store.links(active_only=True)
        if not links:
            logger.info("run_id=%s nenhum link de produto cadastrado", run_id)
            return PriceCheckResult(0, 0)
        links_by_store: dict[str, list[PriceCheckLink]] = {}
        for link in links:
            links_by_store.setdefault(link.store.value, []).append(link)

        checked = failed = 0
        logger.info(
            "run_id=%s iniciando consultas paralelas stores=%d links=%d",
            run_id,
            len(links_by_store),
            len(links),
        )
        with ThreadPoolExecutor(
            max_workers=len(links_by_store),
            thread_name_prefix="price-store",
        ) as executor:
            jobs = {
                executor.submit(self._run_store, run_id, retailer, store_links): retailer
                for retailer, store_links in links_by_store.items()
            }
            for future in as_completed(jobs):
                retailer = jobs[future]
                try:
                    store_checked, store_failed = future.result()
                    checked += store_checked
                    failed += store_failed
                except Exception:
                    failed += len(links_by_store[retailer])
                    logger.exception(
                        "run_id=%s execução da loja falhou retailer=%s",
                        run_id,
                        retailer,
                    )
        return PriceCheckResult(checked, failed)

    def _run_store(
        self, run_id: str, retailer: str, links: list[PriceCheckLink]
    ) -> PriceCheckResult:
        driver = None
        checked = failed = 0
        try:
            logger.info("run_id=%s iniciando Firefox retailer=%s", run_id, retailer)
            driver = create_firefox_driver()
        except Exception:
            logger.exception(
                "run_id=%s falha ao iniciar Firefox retailer=%s", run_id, retailer
            )
            return PriceCheckResult(0, len(links))
        try:
            logger.info(
                "run_id=%s Firefox da loja iniciado retailer=%s links=%d",
                run_id,
                retailer,
                len(links),
            )
            for link in links:
                if self._check_one(driver, link, run_id):
                    checked += 1
                else:
                    failed += 1
        except Exception:
            logger.exception("run_id=%s falha ao iniciar ou executar o navegador", run_id)
        finally:
            if driver is not None:
                try:
                    driver.quit()
                    logger.info("run_id=%s Firefox encerrado retailer=%s", run_id, retailer)
                except Exception:
                    logger.exception(
                        "run_id=%s falha ao encerrar Firefox retailer=%s",
                        run_id,
                        retailer,
                    )
        return PriceCheckResult(checked, failed)

    def _check_one(self, driver, link: PriceCheckLink, run_id: str = "manual") -> bool:
        context = "run_id=%s product_id=%s retailer=%s" % (
            run_id,
            link.product_id,
            link.store.value,
        )
        started = time.monotonic()
        try:
            logger.info("%s consultando produto=%r url=%s", context, link.product_name, link.url)
            extracted = check_link(driver, link.store.value, link.url)
            price_cents = price_to_cents(extracted)
            self.store.record_price(link.id, price_cents)
            target = link.target_cents
            state = (
                "low" if price_cents <= target
                else "high" if price_cents <= target * 11 // 10
                else None
            )
            previous = self.store.alert_state(link.id)
            logger.info(
                "%s preço registrado price_brl=%.2f target_brl=%.2f duration_seconds=%.2f",
                context,
                price_cents / 100,
                target / 100,
                time.monotonic() - started,
            )
            if state is None:
                self.store.set_alert_state(link.id, None)
                if previous is not None:
                    logger.info("%s saiu da faixa de alerta anterior=%s", context, previous)
            elif state != previous:
                kind = (
                    "Preço igual ou abaixo do valor desejado"
                    if state == "low"
                    else "Preço até 10% acima do valor desejado"
                )
                message = (
                    f"**{kind}** em #{self.store.setting('discord_channel')}\n"
                    f"{link.product_name} — {RETAILER_NAMES[link.store.value]}\n"
                    f"Preço: R$ {price_cents / 100:.2f} | Desejado: R$ {target / 100:.2f}\n{link.url}"
                )
                try:
                    webhook = self.store.setting("discord_webhook_url")
                    if not webhook:
                        raise RuntimeError("Webhook do Discord não configurado no banco de dados")
                    send_discord_notification(message, webhook)
                except Exception:
                    logger.exception("%s falha no envio do alerta state=%s", context, state)
                else:
                    self.store.set_alert_state(link.id, state)
                    logger.info("%s alerta enviado state=%s", context, state)
            else:
                logger.debug("%s alerta não repetido: estado continua %s", context, state)
            return True
        except Exception:
            logger.exception(
                "%s falha ao consultar url=%s duration_seconds=%.2f",
                context,
                link.url,
                time.monotonic() - started,
            )
            return False
