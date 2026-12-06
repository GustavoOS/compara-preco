import pytest

from compara_preco.storage import PriceStore


def test_sqlalchemy_unit_of_work_commits_and_rolls_back_as_one_scope(tmp_path):
    unit_of_work = PriceStore(tmp_path / "uow.sqlite3").unit_of_work()

    with unit_of_work as uow:
        uow.settings.set("cron", "*/15 * * * *")

    with pytest.raises(RuntimeError, match="rollback sentinel"):
        with unit_of_work as uow:
            uow.settings.set("cron", "*/5 * * * *")
            raise RuntimeError("rollback sentinel")

    with unit_of_work as uow:
        assert uow.settings.get("cron") == "*/15 * * * *"


def test_sqlalchemy_unit_of_work_rejects_nested_scope_and_access_outside_scope(tmp_path):
    unit_of_work = PriceStore(tmp_path / "scope.sqlite3").unit_of_work()

    with pytest.raises(RuntimeError, match="must be entered"):
        _ = unit_of_work.products

    with unit_of_work:
        with pytest.raises(RuntimeError, match="já está ativo"):
            with unit_of_work:
                pass
