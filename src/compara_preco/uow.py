"""SQLAlchemy unit of work: one session and repository set per operation."""

from threading import local
from typing import Callable

from sqlalchemy.orm import Session


class SqlAlchemyUnitOfWork:
    def __init__(
        self,
        session_factory,
        products: Callable[[Session], object],
        links: Callable[[Session], object],
        prices: Callable[[Session], object],
        settings: Callable[[Session], object],
    ) -> None:
        self.session_factory = session_factory
        self.repository_factories = {
            "products": products,
            "links": links,
            "prices": prices,
            "settings": settings,
        }
        self._local = local()

    def __enter__(self) -> "SqlAlchemyUnitOfWork":
        if getattr(self._local, "scope", None) is not None:
            raise RuntimeError("Unit of work já está ativo nesta thread.")
        session = self.session_factory()
        try:
            repositories = {
                name: factory(session)
                for name, factory in self.repository_factories.items()
            }
        except Exception:
            session.close()
            raise
        self._local.scope = (session, repositories)
        return self

    def __exit__(self, exc_type, exc_value, traceback) -> bool:
        session, _repositories = self._current_scope()
        try:
            self.rollback() if exc_type is not None else self.commit()
        finally:
            session.close()
            self._local.scope = None
        return False

    @property
    def products(self):
        return self._repository("products")

    @property
    def links(self):
        return self._repository("links")

    @property
    def prices(self):
        return self._repository("prices")

    @property
    def settings(self):
        return self._repository("settings")

    def commit(self) -> None:
        session, _repositories = self._current_scope()
        session.commit()

    def rollback(self) -> None:
        session, _repositories = self._current_scope()
        session.rollback()

    def _repository(self, name: str):
        _session, repositories = self._current_scope()
        return repositories[name]

    def _current_scope(self):
        scope = getattr(self._local, "scope", None)
        if scope is None:
            raise RuntimeError("Unit of work must be entered before accessing repositories.")
        return scope
