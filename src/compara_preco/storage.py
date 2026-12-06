"""SQLAlchemy persistence adapter and unit of work."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from alembic import command
from alembic.config import Config
from sqlalchemy import DateTime, ForeignKey, Integer, String, create_engine, event, select
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship, sessionmaker

from compara_preco.core.entities import (
    DiscordSettings,
    LatestStorePrice,
    Money,
    PriceSnapshot,
    PriceCheckLink,
    Product as ProductEntity,
    ProductLink as DomainProductLink,
    ProductListing,
    ProductPriceHistoryRow,
    RetailerLink,
    Store,
)
from compara_preco.core.link_normalizer import normalize_retailer_link
from compara_preco.uow import SqlAlchemyUnitOfWork


class Base(DeclarativeBase):
    pass


class Product(Base):
    __tablename__ = "products"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    target_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    tracking_enabled: Mapped[bool] = mapped_column(default=True, nullable=False)
    links: Mapped[list["ProductLink"]] = relationship(
        back_populates="product", cascade="all, delete-orphan", passive_deletes=True
    )


class ProductLink(Base):
    __tablename__ = "links"
    id: Mapped[int] = mapped_column(primary_key=True)
    product_id: Mapped[int] = mapped_column(ForeignKey("products.id", ondelete="CASCADE"), nullable=False)
    retailer: Mapped[str] = mapped_column(String, nullable=False)
    url: Mapped[str] = mapped_column(String, unique=True, nullable=False)
    product: Mapped[Product] = relationship(back_populates="links")
    prices: Mapped[list["PriceRecord"]] = relationship(
        back_populates="link", cascade="all, delete-orphan", passive_deletes=True
    )
    alert_state: Mapped["AlertState | None"] = relationship(
        back_populates="link", cascade="all, delete-orphan", uselist=False, passive_deletes=True
    )


class PriceRecord(Base):
    __tablename__ = "prices"
    id: Mapped[int] = mapped_column(primary_key=True)
    link_id: Mapped[int] = mapped_column(ForeignKey("links.id", ondelete="CASCADE"), nullable=False)
    price_cents: Mapped[int] = mapped_column(Integer, nullable=False)
    extracted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, default=lambda: datetime.now(UTC))
    link: Mapped[ProductLink] = relationship(back_populates="prices")


class AlertState(Base):
    __tablename__ = "alert_states"
    link_id: Mapped[int] = mapped_column(ForeignKey("links.id", ondelete="CASCADE"), primary_key=True)
    state: Mapped[str] = mapped_column(String, nullable=False)
    link: Mapped[ProductLink] = relationship(back_populates="alert_state")


class AppSetting(Base):
    __tablename__ = "app_settings"
    key: Mapped[str] = mapped_column(String, primary_key=True)
    value: Mapped[str] = mapped_column(String, nullable=False)


class _Repository:
    def __init__(self, store: "PriceStore", session) -> None:
        self.store = store
        self.session = session

    def _session(self):
        return self.session


class _Products(_Repository):
    def product_views(self) -> list[ProductListing]:
        return self.store._product_listings(self._session())

    def product_view(self, product_id: int) -> ProductListing | None:
        return next((row for row in self.product_views() if row.product.id == product_id), None)

    def get_product(self, product_id: int) -> ProductEntity | None:
        row = self._session().get(Product, product_id)
        return ProductEntity(row.id, row.name, row.target_cents, row.tracking_enabled) if row else None

    def add(self, name: str, target_cents: int, links: list[DomainProductLink]) -> ProductEntity:
        session = self._session()
        product = Product(name=name.strip(), target_cents=target_cents)
        product.links = [ProductLink(url=link.canonical_url, retailer=link.store.value) for link in links]
        session.add(product)
        session.flush()
        return ProductEntity(product.id, product.name, product.target_cents, product.tracking_enabled)

    def update(self, product_id: int, name: str, target_cents: int, links: list[DomainProductLink]) -> None:
        session = self._session()
        product = session.get(Product, product_id)
        if product is None:
            raise ValueError("Produto não encontrado.")
        desired = {link.canonical_url: link.store.value for link in links}
        existing = {link.url: link for link in product.links}
        for url, link in existing.items():
            if url not in desired:
                product.links.remove(link)
        for url, retailer in desired.items():
            if url not in existing:
                product.links.append(ProductLink(url=url, retailer=retailer))
            elif existing[url].retailer != retailer:
                existing[url].retailer = retailer
        product.name = name.strip()
        product.target_cents = target_cents
        for link in product.links:
            link.alert_state = None

    def delete(self, product_id: int) -> None:
        product = self._session().get(Product, product_id)
        if product is not None:
            self._session().delete(product)

    @staticmethod
    def clean_product_link(value: str) -> DomainProductLink:
        return normalize_retailer_link(value)


class _Links(_Repository):
    def links_for_product(self, product_id: int) -> list[RetailerLink]:
        rows = self._session().scalars(
            select(ProductLink).where(ProductLink.product_id == product_id).order_by(ProductLink.retailer)
        ).all()
        return [RetailerLink(row.id, row.product_id, Store(row.retailer), row.url) for row in rows]


class _Prices(_Repository):
    def latest_prices_for_product(self, product_id: int) -> list[LatestStorePrice]:
        return self._latest_prices(self._session(), product_id)

    @staticmethod
    def _latest_prices(session, product_id: int) -> list[LatestStorePrice]:
        links = session.scalars(select(ProductLink).where(ProductLink.product_id == product_id).order_by(ProductLink.retailer)).all()
        result = []
        for link in links:
            latest = session.scalars(
                select(PriceRecord).where(PriceRecord.link_id == link.id)
                .order_by(PriceRecord.extracted_at.desc(), PriceRecord.id.desc()).limit(1)
            ).first()
            result.append(LatestStorePrice(
                Store(link.retailer), link.url, Money(latest.price_cents) if latest else None,
                _aware(latest.extracted_at) if latest else None,
            ))
        return result

    def price_history(self) -> list[ProductPriceHistoryRow]:
        return self._price_history(self._session())

    @staticmethod
    def _price_history(session) -> list[ProductPriceHistoryRow]:
        rows = session.execute(
            select(PriceRecord, ProductLink, Product)
            .select_from(PriceRecord)
            .join(ProductLink, PriceRecord.link_id == ProductLink.id)
            .join(Product, ProductLink.product_id == Product.id)
            .order_by(PriceRecord.extracted_at, PriceRecord.id)
        ).all()
        return [ProductPriceHistoryRow(
            product.name, Store(link.retailer), link.url, Money(price.price_cents), _aware(price.extracted_at)
        ) for price, link, product in rows]

    def add_price_snapshot(self, link_id: int, price_cents: int, extracted_at: datetime | None = None) -> PriceSnapshot:
        row = PriceRecord(link_id=link_id, price_cents=price_cents, extracted_at=extracted_at or datetime.now(UTC))
        self._session().add(row)
        self._session().flush()
        return PriceSnapshot(row.id, row.link_id, row.price_cents, _aware(row.extracted_at))


class _Settings(_Repository):
    def get(self, key: str) -> str | None:
        row = self._session().get(AppSetting, key)
        return row.value if row else None

    def set(self, key: str, value: str) -> None:
        session = self._session()
        row = session.get(AppSetting, key)
        if row is None:
            session.add(AppSetting(key=key, value=value))
        else:
            row.value = value

    def discord_settings(self) -> DiscordSettings | None:
        webhook = self.get("discord_webhook_url")
        channel = self.get("discord_channel")
        return DiscordSettings(webhook, channel) if webhook and channel else None


def _aware(value: datetime) -> datetime:
    return value.replace(tzinfo=UTC) if value.tzinfo is None else value


class PriceStore:
    """Database unit of work; legacy monitor methods remain on the adapter."""

    def __init__(self, path: str | Path = "compara-preco.sqlite3") -> None:
        self.path = str(path)
        self.engine = create_engine(f"sqlite:///{self.path}", connect_args={"timeout": 30})
        self.sessions = sessionmaker(self.engine, expire_on_commit=False)
        event.listen(self.engine, "connect", self._enable_foreign_keys)
        self._upgrade_schema()

    def unit_of_work(self) -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(
            self.sessions,
            products=lambda session: _Products(self, session),
            links=lambda session: _Links(self, session),
            prices=lambda session: _Prices(self, session),
            settings=lambda session: _Settings(self, session),
        )

    @staticmethod
    def _enable_foreign_keys(connection, _record) -> None:
        cursor = connection.cursor()
        cursor.execute("PRAGMA foreign_keys=ON")
        cursor.close()

    def _upgrade_schema(self) -> None:
        config = Config()
        config.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
        config.set_main_option(
            "sqlalchemy.url",
            self.engine.url.render_as_string(hide_password=False).replace("%", "%%"),
        )
        command.upgrade(config, "head")

    def _read(self, action):
        with self.sessions() as session:
            return action(session)

    def _write(self, action):
        with self.sessions.begin() as session:
            return action(session)

    @staticmethod
    def _product_listings(session) -> list[ProductListing]:
        products = session.scalars(select(Product).order_by(Product.name)).all()
        listings = []
        for product in products:
            latest_prices = []
            for link in product.links:
                latest = session.scalars(select(PriceRecord).where(PriceRecord.link_id == link.id)
                                         .order_by(PriceRecord.extracted_at.desc(), PriceRecord.id.desc()).limit(1)).first()
                if latest:
                    latest_prices.append((latest.price_cents, link))
            cheapest = min(latest_prices, key=lambda row: (row[0], row[1].id)) if latest_prices else None
            listings.append(ProductListing.create(
                ProductEntity(product.id, product.name, product.target_cents, product.tracking_enabled),
                len(product.links), cheapest[0] if cheapest else None,
                Store(cheapest[1].retailer) if cheapest else None,
                cheapest[1].url if cheapest else None,
            ))
        return listings

    def get_product(self, product_id: int) -> ProductEntity | None:
        return self._read(lambda session: (
            ProductEntity(row.id, row.name, row.target_cents, row.tracking_enabled)
            if (row := session.get(Product, product_id)) else None
        ))

    def create_product(self, name: str, target_cents: int, links: list[tuple[str, str]]) -> int:
        def create(session):
            product = Product(name=name.strip(), target_cents=target_cents,
                              links=[ProductLink(url=url, retailer=retailer) for url, retailer in links])
            session.add(product)
            session.flush()
            return product.id
        return self._write(create)

    def delete_product(self, product_id: int) -> None:
        def delete(session):
            if product := session.get(Product, product_id):
                session.delete(product)
        self._write(delete)

    def links(self, product_id: int | None = None, active_only: bool = False) -> list[PriceCheckLink]:
        def query(session):
            statement = select(ProductLink)
            if product_id is not None:
                statement = statement.where(ProductLink.product_id == getattr(product_id, "id", product_id))
            if active_only:
                statement = statement.where(ProductLink.product.has(Product.tracking_enabled.is_(True)))
            return [PriceCheckLink(link.id, link.product_id, Store(link.retailer), link.url,
                                   link.product.name, link.product.target_cents)
                    for link in session.scalars(statement).all()]
        return self._read(query)

    def record_price(self, link_id: int, price_cents: int) -> None:
        self._write(lambda session: session.add(PriceRecord(link_id=link_id, price_cents=price_cents)))

    def latest_prices_for_product(self, product_id: int) -> list[LatestStorePrice]:
        with self.unit_of_work() as uow:
            return uow.prices.latest_prices_for_product(product_id)

    def links_for_product(self, product_id: int) -> list[RetailerLink]:
        with self.unit_of_work() as uow:
            return uow.links.links_for_product(product_id)

    def add_price_snapshot(self, link_id: int, price_cents: int, extracted_at: datetime | None = None) -> PriceSnapshot:
        with self.unit_of_work() as uow:
            return uow.prices.add_price_snapshot(link_id, price_cents, extracted_at)

    def discord_settings(self) -> DiscordSettings | None:
        with self.unit_of_work() as uow:
            return uow.settings.discord_settings()

    def alert_state(self, link_id: int) -> str | None:
        return self._read(lambda session: (row.state if (row := session.get(AlertState, link_id)) else None))

    def set_alert_state(self, link_id: int, state: str | None) -> None:
        def update(session):
            row = session.get(AlertState, link_id)
            if state is None:
                if row is not None:
                    session.delete(row)
            elif row is None:
                session.add(AlertState(link_id=link_id, state=state))
            else:
                row.state = state
        self._write(update)

    def setting(self, key: str) -> str | None:
        return self._read(lambda session: (row.value if (row := session.get(AppSetting, key)) else None))

    def set_setting(self, key: str, value: str) -> None:
        def update(session):
            row = session.get(AppSetting, key)
            if row is None:
                session.add(AppSetting(key=key, value=value))
            else:
                row.value = value
        self._write(update)

    def last_check_completed_at(self) -> str | None:
        return self.setting("last_check_completed_at")
