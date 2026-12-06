"""Portuguese, screen-based Textual interface for price tracking."""

import asyncio
import logging
import os
import webbrowser
from pathlib import Path
from threading import Thread

from textual import on
from textual.app import App, ComposeResult
from textual.containers import Horizontal, Vertical, VerticalScroll
from textual.screen import ModalScreen, Screen
from textual.widgets import Button, DataTable, Footer, Header, Input, Label, Static, TextArea

from compara_preco.composition import DatabaseAdapters, build_database_adapters

logger = logging.getLogger(__name__)


class ButtonArrowNavigation:
    """Use arrow keys to move between buttons without stealing field/table keys."""

    def on_key(self, event) -> None:
        focused = self.app.focused
        if not isinstance(focused, Button):
            return
        direction = {
            "up": (0, -1),
            "down": (0, 1),
            "left": (-1, 0),
            "right": (1, 0),
        }.get(event.key)
        if direction is None:
            return

        current = focused.region
        current_x = current.x + current.width / 2
        current_y = current.y + current.height / 2
        dx, dy = direction
        row_buttons = [
            button for button in self.query(Button)
            if not button.disabled and button.visible
        ]
        same_row = [
            button for button in row_buttons
            if button is not focused
            and abs((button.region.y + button.region.height / 2) - current_y)
            <= max(current.height, button.region.height) / 2
        ]
        if dx and same_row:
            directional = [
                button for button in same_row
                if (button.region.x + button.region.width / 2 - current_x) * dx > 0
            ]
            if directional:
                event.prevent_default()
                event.stop()
                next_button = min(
                    directional,
                    key=lambda button: abs(button.region.x + button.region.width / 2 - current_x),
                )
                next_button.focus()
                return
        candidates = []
        for button in row_buttons:
            if button is focused or button.disabled or not button.visible:
                continue
            region = button.region
            x = region.x + region.width / 2
            y = region.y + region.height / 2
            distance_x = x - current_x
            distance_y = y - current_y
            forward = distance_x * dx + distance_y * dy
            if forward <= 0:
                continue
            cross = abs(distance_x * dy - distance_y * dx)
            candidates.append((forward + 100 * cross, button))

        if candidates:
            event.prevent_default()
            event.stop()
            min(candidates, key=lambda item: item[0])[1].focus()


class PriceTrackerApp(App):
    TITLE = "Compara Preço"
    SUB_TITLE = "Acompanhe preços nas lojas brasileiras"
    CSS = """
    Screen { align: center middle; }
    .page { width: 100%; height: 100%; border: round $primary; padding: 0 1; }
    HomeScreen .page, ProductFormScreen .page, DiscordSettingsScreen .page, ScheduleScreen .page, CsvExportScreen .page { width: 100%; height: 100%; }
    .actions { height: auto; margin: 1 0; }
    .actions Button { margin-right: 1; }
    .field-label { margin-top: 1; color: $text-muted; }
    .product-form .field-label { margin-top: 0; }
    .discord-settings .field-label { margin-top: 0; }
    Input { margin-bottom: 1; }
    .product-form Input { margin-bottom: 0; }
    .discord-settings Input { margin-bottom: 0; }
    #links { height: 1fr; min-height: 7; }
    .product-form #links { height: 7; min-height: 3; }
    .product-form #product-form-content { height: 1fr; }
    #products-table { height: 1fr; min-height: 4; }
    .home-actions { height: auto; margin: 1 0; }
    .home-actions Button { width: 1fr; min-width: 0; height: 3; margin-right: 1; }
    #prices { height: 1fr; border: round $secondary; padding: 1; margin: 1 0; }
    #cheapest { width: 1fr; height: 3; }
    ProductListScreen .page { height: 100%; }
    #prices { height: 1fr; min-height: 3; max-height: 7; overflow-y: auto; }
    ProductListScreen .form-actions { height: 3; min-height: 3; margin: 0; }
    #status { height: auto; min-height: 2; margin-top: 1; color: $text-muted; }
    .form-actions { height: auto; max-height: 1fr; margin-top: 0; }
    .form-actions Button { margin-right: 1; }
    """
    BINDINGS = [
        ("ctrl+c", "quit", "Sair"),
        ("ctrl+q", "quit", "Sair"),
        ("escape", "go_home", "Início"),
    ]

    def __init__(self, operations: DatabaseAdapters | None = None) -> None:
        super().__init__()
        if operations is None:
            operations = build_database_adapters(os.environ.get("COMPARA_PRECO_DB", "compara-preco.sqlite3"))
        self.operations = operations
        self._manual_check_running = False
        self._manual_check_screen: Screen | None = None
        self._manual_check_thread: Thread | None = None

    def on_mount(self) -> None:
        self.operations.scheduler.start(
            self.operations.get_schedule.get(), self.operations.run_price_check
        )
        self.push_screen(self.home_screen())
        logger.info("TUI iniciada database=%s", self.operations.database.path)

    async def on_unmount(self) -> None:
        logger.info("TUI encerrada return_code=%s", self.return_code)
        await asyncio.to_thread(self.operations.scheduler.shutdown)

    def action_quit(self) -> None:
        logger.info("TUI encerrada pela ação quit")
        super().action_quit()

    def start_manual_price_check(self, screen: Screen) -> None:
        if self._manual_check_running:
            return
        self._manual_check_running = True
        self._manual_check_screen = screen
        try:
            if isinstance(screen, HomeScreen):
                screen._manual_check_started()
            logger.info("Consulta manual solicitada")
            self._manual_check_thread = Thread(
                target=self._run_manual_price_check,
                name="manual-price-check",
                daemon=True,
            )
            self._manual_check_thread.start()
        except Exception:
            logger.exception("Falha ao iniciar a consulta manual de preços")
            self._manual_price_check_finished(
                "Falha na consulta. Consulte o arquivo de log."
            )

    def request_manual_price_check(self, screen: Screen) -> None:
        try:
            self.call_after_refresh(self.start_manual_price_check, screen)
        except Exception:
            logger.exception("Falha ao agendar a consulta manual de preços")
            if isinstance(screen, HomeScreen):
                screen._manual_check_finished(
                    "Falha na consulta. Consulte o arquivo de log."
                )

    def _run_manual_price_check(self) -> None:
        try:
            result = self.operations.run_price_check()
            completed_at = self.operations.get_last_check.get()
            time_label = completed_at.replace("T", " ").replace("+00:00", " UTC")
            status = (
                f"Consulta concluída: {result.checked_count} link(s) consultado(s); "
                f"{result.failed_count} falha(s). Última consulta: {time_label}"
            )
        except BaseException:
            logger.exception("Falha na consulta manual de preços")
            status = "Falha na consulta. Consulte o arquivo de log."
        try:
            self.call_from_thread(self._manual_price_check_finished, status)
        except Exception:
            logger.exception("Não foi possível atualizar a TUI após a consulta manual")

    def _manual_price_check_finished(self, status: str) -> None:
        screen = self._manual_check_screen
        self._manual_check_screen = None
        self._manual_check_running = False
        self._manual_check_thread = None
        if screen not in self.screen_stack:
            return
        try:
            if isinstance(screen, HomeScreen):
                screen._manual_check_finished(status)
            elif isinstance(screen, ProductListScreen):
                screen.refresh_products()
        except Exception:
            logger.exception("Falha ao exibir o resultado da consulta manual")

    def action_go_home(self) -> None:
        self.switch_screen(self.home_screen())

    def home_screen(self) -> "HomeScreen":
        ops = self.operations
        return HomeScreen(
            ops.list_products, ops.get_last_check, ops.get_price_check_status,
            ops.scheduler, ops.get_discord_settings,
        )

    def product_list_screen(self, select_for_edit: bool = False) -> "ProductListScreen":
        ops = self.operations
        return ProductListScreen(ops.list_products, ops.get_product, ops.get_product_prices,
                                 ops.get_discord_settings, ops.delete_product,
                                 select_for_edit)

    def product_form_screen(self, product_id: int | None = None) -> "ProductFormScreen":
        ops = self.operations
        return ProductFormScreen(ops.get_product, ops.get_product_links, ops.register_product,
                                 ops.update_product, ops.list_products, product_id)

    def discord_settings_screen(self) -> "DiscordSettingsScreen":
        ops = self.operations
        return DiscordSettingsScreen(ops.get_discord_settings, ops.save_discord_settings)

    def schedule_screen(self) -> "ScheduleScreen":
        ops = self.operations
        return ScheduleScreen(ops.get_schedule, ops.save_schedule, ops.cancel_schedule, ops.scheduler)

    def csv_export_screen(self) -> "CsvExportScreen":
        return CsvExportScreen(self.operations.export_price_history)

class HomeScreen(ButtonArrowNavigation, Screen):
    def __init__(self, list_products, get_last_check, get_price_check_status, scheduler,
                 get_discord_settings) -> None:
        super().__init__()
        self.list_products = list_products
        self.get_last_check = get_last_check
        self.get_price_check_status = get_price_check_status
        self.scheduler = scheduler
        self.get_discord_settings = get_discord_settings
        self._check_was_running = False

    def on_mount(self) -> None:
        products = self.list_products.list()
        if not products:
            status = "Nenhum produto cadastrado. Configure o Discord antes do primeiro cadastro."
        else:
            status = f"{len(products)} produto(s) cadastrado(s)."
        self.query_one("#home-status", Static).update(status)
        self._show_last_check()
        self.set_interval(0.5, self._refresh_check_status)

    def compose(self) -> ComposeResult:
        with Vertical(classes="page"):
            yield Header()
            yield Label("Compara Preço", variant="primary")
            yield Static("Escolha uma tela para acompanhar seus produtos e configurações.")
            with Horizontal(classes="home-actions"):
                yield Button("Listar produtos e preços", id="list", variant="primary")
                yield Button("Cadastrar produto", id="create")
            with Horizontal(classes="home-actions"):
                yield Button("Consultar agora", id="run", variant="success")
                yield Button("Configurações do Discord", id="discord")
                yield Button("Agendamento", id="schedule")
                yield Button("Exportar CSV", id="csv")
            yield Static(id="home-status")
            yield Footer()

    def _open(self, screen: Screen) -> None:
        self.app.push_screen(screen)

    def on_screen_resume(self) -> None:
        self._show_last_check()

    def _show_last_check(self, force: bool = False) -> None:
        if self.get_price_check_status.is_running():
            self._check_was_running = True
            self.query_one("#home-status", Static).update("Consulta em andamento…")
            self.query_one("#run", Button).disabled = True
            return
        if force:
            self.query_one("#run", Button).disabled = False
        completed_at = self.get_last_check.get()
        if completed_at:
            time_label = completed_at.replace("T", " ").replace("+00:00", " UTC")
            self.query_one("#home-status", Static).update(f"Última consulta concluída: {time_label}")
        elif self.list_products.list():
            self.query_one("#home-status", Static).update("Ainda não há consultas concluídas.")
        else:
            self.query_one("#home-status", Static).update(
                "Nenhum produto cadastrado. Configure o Discord antes do primeiro cadastro."
            )

    def _refresh_check_status(self) -> None:
        running = self.get_price_check_status.is_running()
        if running:
            self._check_was_running = True
            self.query_one("#home-status", Static).update("Consulta em andamento…")
            self.query_one("#run", Button).disabled = True
        elif self._check_was_running:
            self._check_was_running = False
            self.query_one("#run", Button).disabled = False
            self._show_last_check(force=True)

    @on(Button.Pressed, "#run")
    def run_check(self) -> None:
        self.app.request_manual_price_check(self)

    def _manual_check_started(self) -> None:
        self.query_one("#run", Button).disabled = True
        self._check_was_running = True
        self.query_one("#home-status", Static).update("Consulta em andamento…")

    def _manual_check_finished(self, status: str) -> None:
        self.query_one("#home-status", Static).update(status)
        self.query_one("#run", Button).disabled = False
        self._check_was_running = False

    def _check_finished(self, completed_at: str) -> None:
        self.query_one("#run", Button).disabled = False
        time_label = completed_at.replace("T", " ").replace("+00:00", " UTC")
        self.query_one("#home-status", Static).update(f"Última consulta concluída: {time_label}")

    @on(Button.Pressed, "#list")
    def show_list(self) -> None:
        self._open(self.app.product_list_screen())

    @on(Button.Pressed, "#create")
    def create_product(self) -> None:
        app = self.app
        if not self.get_discord_settings.is_configured():
            self.query_one("#home-status", Static).update("Configure webhook e canal do Discord antes do primeiro cadastro.")
            self._open(self.app.discord_settings_screen())
        else:
            self._open(self.app.product_form_screen())

    @on(Button.Pressed, "#discord")
    def discord_settings(self) -> None:
        self._open(self.app.discord_settings_screen())

    @on(Button.Pressed, "#schedule")
    def schedule(self) -> None:
        self._open(self.app.schedule_screen())

    @on(Button.Pressed, "#csv")
    def csv_export(self) -> None:
        self._open(self.app.csv_export_screen())


class ProductListScreen(ButtonArrowNavigation, Screen):
    def __init__(self, list_products, get_product, get_product_prices, get_discord_settings,
                 delete_product, select_for_edit: bool = False) -> None:
        super().__init__()
        self.list_products = list_products
        self.get_product = get_product
        self.get_product_prices = get_product_prices
        self.get_discord_settings = get_discord_settings
        self.delete_product = delete_product
        self.select_for_edit = select_for_edit
        self.selected_id: int | None = None
        self.cheapest_url: str | None = None

    def compose(self) -> ComposeResult:
        with Vertical(classes="page"):
            yield Header()
            yield Label(
                "Selecione um produto para editar" if self.select_for_edit
                else "Produtos cadastrados e preços por loja",
                variant="primary",
            )
            if self.select_for_edit:
                yield Static("Use as setas para escolher um produto e pressione Enter para editar.")
            yield DataTable(id="products-table", cursor_type="row", zebra_stripes=True)
            yield Static("Selecione um produto para ver os preços de cada loja.", id="prices")
            with Horizontal(classes="form-actions"):
                yield Button("Novo produto", id="new")
                yield Button("Editar produto", id="edit", disabled=True)
                yield Button("Parar acompanhamento", id="toggle", disabled=True)
            with Horizontal(classes="form-actions"):
                yield Button("Excluir produto", id="delete", variant="error", disabled=True)
                yield Button("Abrir link mais barato", id="cheapest", variant="success", disabled=True)
                yield Button("Voltar", id="back")
            yield Footer()

    def on_mount(self) -> None:
        table = self.query_one("#products-table", DataTable)
        table.add_columns("Produto", "Desejado", "Menor preço", "Loja mais barata", "Links", "Acompanhamento")
        self.refresh_products()

    def action_go_home(self) -> None:
        self.app.switch_screen(self.app.home_screen())

    def on_screen_resume(self) -> None:
        self.refresh_products()
        if self.selected_id is not None:
            self.select_product_by_id(self.selected_id)

    def action_go_home(self) -> None:
        self.app.switch_screen(self.app.home_screen())

    def on_resize(self) -> None:
        if self.selected_id is not None:
            self._show_selected(self.selected_id)

    def refresh_products(self) -> None:
        table = self.query_one("#products-table", DataTable)
        table.clear()
        products = self.list_products.list()
        for product in products:
            cheapest_price = product.cheapest_price
            table.add_row(
                product.product.name,
                f"R$ {product.product.target_cents / 100:.2f}".replace(".", ","),
                f"R$ {cheapest_price.cents / 100:.2f}".replace(".", ",") if cheapest_price else "Sem consulta",
                product.cheapest_store.display_name if product.cheapest_store else "—",
                str(product.link_count),
                "Ativo" if product.product.tracking_enabled else "Pausado",
                key=str(product.product.id),
            )
        if self.selected_id not in {product.product.id for product in products}:
            self.selected_id = None
            self.cheapest_url = None
            self._set_action_state(False)
            self.query_one("#prices", Static).update("Selecione um produto para ver os preços de cada loja.")
        elif self.selected_id is not None:
            self._show_selected(self.selected_id)

    @on(DataTable.RowHighlighted, "#products-table")
    def highlight_product(self, event: DataTable.RowHighlighted) -> None:
        self.selected_id = int(event.row_key.value)
        self._show_selected(self.selected_id)

    @on(DataTable.RowSelected, "#products-table")
    def select_product(self, event: DataTable.RowSelected) -> None:
        self.selected_id = int(event.row_key.value)
        self._show_selected(self.selected_id)
        if self.select_for_edit:
            self.app.push_screen(self.app.product_form_screen(self.selected_id))

    def _set_action_state(self, enabled: bool, tracking: bool = True) -> None:
        self.query_one("#edit", Button).disabled = not enabled
        self.query_one("#toggle", Button).disabled = not enabled
        self.query_one("#delete", Button).disabled = not enabled
        self.query_one("#cheapest", Button).disabled = not enabled or self.cheapest_url is None
        self.query_one("#toggle", Button).label = "Parar acompanhamento" if tracking else "Acompanhamento parado"
        self.query_one("#toggle", Button).disabled = not enabled or not tracking

    def _show_selected(self, product_id: int) -> None:
        listing = self.get_product.get(product_id)
        product = listing.product
        self._set_action_state(True, product.tracking_enabled)
        lines = [
            f"{product.name} — desejado R$ {product.target_cents / 100:.2f} — "
            f"{'Acompanhamento ativo' if product.tracking_enabled else 'Acompanhamento pausado'}",
            "",
        ]
        prices = self.get_product_prices.get(product_id)
        for row in prices:
            value = "Ainda não consultado" if row.price is None else (
                f"R$ {row.price.cents / 100:.2f} em {row.extracted_at}"
            )
            lines.append(f"{row.store.display_name}: {value}\n{row.url}")
        available_prices = [row for row in prices if row.price is not None]
        cheapest = min(available_prices, key=lambda row: row.price.cents) if available_prices else None
        self.cheapest_url = cheapest.url if cheapest else None
        self.query_one("#cheapest", Button).disabled = cheapest is None
        if cheapest is not None:
            lowest = f"{cheapest.price.cents / 100:.2f}".replace(".", ",")
            lines.extend(("", f"Menor preço: R$ {lowest} na {cheapest.store.display_name}"))
        else:
            lines.extend(("", "Ainda não há preços consultados para encontrar a loja mais barata."))
        self.query_one("#prices", Static).update("\n".join(lines))

    @on(Button.Pressed, "#back")
    def back(self) -> None:
        self.app.pop_screen()

    @on(Button.Pressed, "#new")
    def new_product(self) -> None:
        if not self.get_discord_settings.is_configured():
            self.app.push_screen(self.app.discord_settings_screen())
        else:
            self.app.push_screen(self.app.product_form_screen())

    @on(Button.Pressed, "#edit")
    def edit_product(self) -> None:
        if self.selected_id is not None:
            self.app.push_screen(self.app.product_form_screen(self.selected_id))

    @on(Button.Pressed, "#toggle")
    def toggle_product(self) -> None:
        if self.selected_id is not None:
            self.app.push_screen(
                DeleteConfirmationScreen(self.selected_id, self.delete_product, action="stop"),
                self.delete_result,
            )

    @on(Button.Pressed, "#delete")
    def confirm_delete(self) -> None:
        if self.selected_id is not None:
            self.app.push_screen(DeleteConfirmationScreen(self.selected_id, self.delete_product), self.delete_result)

    @on(Button.Pressed, "#cheapest")
    def open_cheapest_link(self) -> None:
        if self.cheapest_url is not None:
            webbrowser.open(self.cheapest_url)

    @on(Button.Pressed, "#run")
    def run_check(self) -> None:
        self.app.request_manual_price_check(self)

    def select_product_by_id(self, product_id: int) -> None:
        table = self.query_one("#products-table", DataTable)
        for index, key in enumerate(table.rows.keys()):
            if key.value == str(product_id):
                table.move_cursor(row=index)
                product = self.get_product.get(product_id).product
                self._set_action_state(True, product.tracking_enabled)
                break

    def delete_result(self, deleted: bool) -> None:
        if deleted:
            self.selected_id = None
            self.query_one("#prices", Static).update("Produto excluído.")
            self.refresh_products()


class DeleteConfirmationScreen(ButtonArrowNavigation, ModalScreen[bool]):
    def __init__(self, product_id: int, delete_product, action: str = "delete") -> None:
        super().__init__()
        self.product_id = product_id
        self.delete_product = delete_product
        self.action = action

    def compose(self) -> ComposeResult:
        with Vertical(classes="page"):
            if self.action == "stop":
                yield Label("Parar acompanhamento e excluir produto?", variant="error", id="confirmation-title")
                yield Static("Isso apaga o produto, links, preços consultados e alertas do banco de dados.")
            else:
                yield Label("Excluir produto e histórico?", variant="error", id="confirmation-title")
                yield Static("A exclusão remove links, preços consultados e alertas deste produto.")
            with Horizontal(classes="form-actions"):
                yield Button("Cancelar", id="cancel")
                yield Button("Parar e excluir definitivamente" if self.action == "stop" else "Excluir definitivamente", id="confirm", variant="error")

    @on(Button.Pressed, "#confirm")
    def confirm(self) -> None:
        self.delete_product.delete(self.product_id)
        logger.info(
            "Produto removido product_id=%s action=%s",
            self.product_id,
            self.action,
        )
        self.dismiss(True)

    @on(Button.Pressed, "#cancel")
    def cancel(self) -> None:
        self.dismiss(False)


class ProductFormScreen(ButtonArrowNavigation, Screen):
    def __init__(self, get_product, get_product_links, register_product, update_product,
                 list_products, product_id: int | None = None) -> None:
        super().__init__()
        self.get_product = get_product
        self.get_product_links = get_product_links
        self.register_product = register_product
        self.update_product = update_product
        self.list_products = list_products
        self.product_id = product_id

    def compose(self) -> ComposeResult:
        with Vertical(classes="page product-form"):
            yield Label("Editar produto" if self.product_id else "Cadastrar produto", variant="primary")
            with VerticalScroll(id="product-form-content"):
                yield Label("Nome do produto", classes="field-label")
                yield Input(id="name", placeholder="Ex.: Tênis de corrida")
                yield Label("Preço desejado (R$)", classes="field-label")
                yield Input(id="target", placeholder="Ex.: 299,90")
                yield Label("Links das lojas (um por linha)", classes="field-label")
                yield TextArea(id="links", soft_wrap=True)
                yield Static(id="form-status")
            with Horizontal(classes="form-actions"):
                yield Button("Salvar", id="save", variant="primary")
                yield Button("Cancelar", id="cancel")
            yield Footer()

    def on_mount(self) -> None:
        if self.product_id is None:
            return
        self._load_product()

    def on_screen_resume(self) -> None:
        if self.product_id is None:
            return
        self._load_product()

    def _load_product(self) -> None:
        product = self.get_product.get(self.product_id).product
        self.query_one("#name", Input).value = product.name
        self.query_one("#target", Input).value = f"{product.target_cents / 100:.2f}".replace(".", ",")
        self.query_one("#links", TextArea).text = "\n".join(
            link.url for link in self.get_product_links.get(self.product_id)
        )

    def action_go_home(self) -> None:
        self.app.switch_screen(self.app.home_screen())

    def on_resize(self) -> None:
        if self.product_id is None:
            return
        self.query_one("#links", TextArea).text = "\n".join(link.url for link in self.get_product_links.get(self.product_id))

    @on(Button.Pressed, "#cancel")
    def cancel(self) -> None:
        self.app.pop_screen()

    @on(Button.Pressed, "#save")
    def save(self) -> None:
        name = self.query_one("#name", Input).value.strip()
        raw_links = self.query_one("#links", TextArea).text
        try:
            target = self.query_one("#target", Input).value
            links = raw_links.splitlines()
            if self.product_id is None:
                self.product_id = self.register_product.register(name, target, links)
                logger.info("Produto cadastrado product=%r links=%d", name, len(links))
            else:
                self.update_product.update(self.product_id, name, target, links)
                logger.info("Produto atualizado product_id=%s name=%r links=%d", self.product_id, name, len(links))
        except Exception as error:
            self.query_one("#form-status", Static).update(str(error))
            return
        if len(self.app.screen_stack) > 1:
            parent = self.app.screen_stack[-2]
            if isinstance(parent, HomeScreen) and len(self.list_products.list()) > 0:
                parent.query_one("#home-status", Static).update("Produto cadastrado.")
            elif isinstance(parent, ProductListScreen):
                parent.refresh_products()
        self.app.pop_screen()


class DiscordSettingsScreen(ButtonArrowNavigation, Screen):
    def __init__(self, get_discord_settings, save_discord_settings) -> None:
        super().__init__()
        self.get_discord_settings = get_discord_settings
        self.save_discord_settings = save_discord_settings

    def compose(self) -> ComposeResult:
        with Vertical(classes="page discord-settings"):
            yield Label("Configurações do Discord", variant="primary")
            yield Static("Canal é apenas um rótulo; webhook define o destino.")
            yield Label("URL do webhook HTTPS", classes="field-label")
            yield Input(id="webhook", password=True)
            yield Label("Nome do canal", classes="field-label")
            yield Input(id="channel", placeholder="Ex.: alertas-de-preco")
            yield Static(id="settings-status")
            with Horizontal(classes="form-actions"):
                yield Button("Salvar configurações", id="save", variant="primary")
                yield Button("Voltar", id="back")
            yield Footer()

    def on_mount(self) -> None:
        self._load_settings()

    def on_resize(self) -> None:
        self._load_settings()

    def _load_settings(self) -> None:
        settings = self.get_discord_settings.get()
        self.query_one("#webhook", Input).value = settings.webhook_url if settings else ""
        self.query_one("#channel", Input).value = settings.channel_name if settings else ""

    def action_go_home(self) -> None:
        self.app.switch_screen(self.app.home_screen())

    @on(Button.Pressed, "#back")
    def back(self) -> None:
        self.app.pop_screen()

    @on(Button.Pressed, "#save")
    def save(self) -> None:
        webhook = self.query_one("#webhook", Input).value.strip()
        channel = self.query_one("#channel", Input).value.strip().lstrip("#")
        try:
            self.save_discord_settings.save(webhook, channel)
        except ValueError as error:
            self.query_one("#settings-status", Static).update(str(error))
            return
        logger.info("Configurações do Discord salvas channel=%r", channel)
        if len(self.app.screen_stack) > 1 and isinstance(self.app.screen_stack[-2], HomeScreen):
            parent = self.app.screen_stack[-2]
            parent.query_one("#home-status", Static).update(f"Discord configurado para #{channel}.")
        self.app.pop_screen()


class ScheduleScreen(ButtonArrowNavigation, Screen):
    def __init__(self, get_schedule, save_schedule, cancel_schedule, scheduler) -> None:
        super().__init__()
        self.get_schedule = get_schedule
        self.save_schedule = save_schedule
        self.cancel_schedule = cancel_schedule
        self.scheduler = scheduler

    def compose(self) -> ComposeResult:
        with Vertical(classes="page"):
            yield Header()
            yield Label("Agendamento de consultas", variant="primary")
            yield Label("Expressão cron de cinco campos (horário local)", classes="field-label")
            yield Input(id="cron")
            yield Static(id="schedule-status")
            with Horizontal(classes="form-actions"):
                yield Button("Salvar frequência", id="save", variant="primary")
                yield Button("Cancelar consultas automáticas", id="cancel", variant="error")
                yield Button("Voltar", id="back")
            yield Footer()

    def on_mount(self) -> None:
        expression = self.get_schedule.get()
        expression = expression or ""
        self.query_one("#cron", Input).value = expression
        self.query_one("#cancel", Button).disabled = not bool(expression)

    @on(Button.Pressed, "#back")
    def back(self) -> None:
        self.app.pop_screen()

    @on(Button.Pressed, "#save")
    def save(self) -> None:
        expression = self.query_one("#cron", Input).value.strip()
        try:
            self.save_schedule.save(expression)
        except ValueError:
            self.query_one("#schedule-status", Static).update("Cron inválido. Exemplo: */15 * * * *")
            return
        self.scheduler.set_schedule(expression)
        self.query_one("#cancel", Button).disabled = False
        self.query_one("#schedule-status", Static).update(
            f"Frequência salva: {expression}. A consulta automática funciona enquanto o programa estiver aberto."
        )

    @on(Button.Pressed, "#cancel")
    def cancel(self) -> None:
        self.cancel_schedule.cancel()
        self.scheduler.set_schedule(None)
        self.query_one("#cron", Input).value = ""
        self.query_one("#cancel", Button).disabled = True
        self.query_one("#schedule-status", Static).update(
            "Consultas automáticas canceladas. Os produtos e históricos foram mantidos."
        )

class CsvExportScreen(ButtonArrowNavigation, Screen):
    def __init__(self, export_price_history) -> None:
        super().__init__()
        self.export_price_history = export_price_history

    def compose(self) -> ComposeResult:
        with Vertical(classes="page"):
            yield Header()
            yield Label("Exportar histórico de preços", variant="primary")
            yield Static("Uma linha será gerada para cada consulta de cada link.")
            yield Label("Caminho do arquivo CSV", classes="field-label")
            yield Input(value="historico-precos.csv", id="path")
            yield Static(id="csv-status")
            with Horizontal(classes="form-actions"):
                yield Button("Gerar CSV", id="export", variant="primary")
                yield Button("Voltar", id="back")
            yield Footer()

    @on(Button.Pressed, "#back")
    def back(self) -> None:
        self.app.pop_screen()

    @on(Button.Pressed, "#export")
    def export(self) -> None:
        path_value = self.query_one("#path", Input).value.strip()
        if not path_value:
            self.query_one("#csv-status", Static).update("Informe o caminho do arquivo CSV.")
            return
        path = Path(path_value).expanduser()
        try:
            count = self.export_price_history.export(path)
        except ValueError as error:
            self.query_one("#csv-status", Static).update(str(error))
            return
        except OSError as error:
            logger.exception("Falha ao exportar histórico CSV path=%s", path)
            self.query_one("#csv-status", Static).update(f"Não foi possível gerar o CSV: {error}")
            return
        logger.info("Histórico exportado path=%s rows=%d", path, count)
        self.query_one("#csv-status", Static).update(f"CSV gerado: {path.resolve()} ({count} registros).")
