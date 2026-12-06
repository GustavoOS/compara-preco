"""Read whether any process is currently checking prices."""

import os

from compara_preco.use_cases.ports import UnitOfWork


class GetPriceCheckStatus:
    def __init__(self, unit_of_work: UnitOfWork) -> None:
        self.unit_of_work = unit_of_work

    def is_running(self) -> bool:
        with self.unit_of_work as uow:
            raw_pid = uow.settings.get("price_check_running_pid")
        try:
            pid = int(raw_pid or "")
        except ValueError:
            return False
        if pid <= 0:
            return False
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        except OSError:
            # Windows may report stale or invalid PIDs with a generic OSError.
            return False
        return True
