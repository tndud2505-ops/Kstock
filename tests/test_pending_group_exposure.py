import sys
import tempfile
import unittest
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domains.execution.order_store_infra import OrderStore

_WEB_SHELL_SERVICE_PATH = ROOT / "platform" / "api" / "web_shell_service.py"
_WEB_SHELL_SERVICE_SPEC = spec_from_file_location("kiwom_web_shell_service_pending_group", _WEB_SHELL_SERVICE_PATH)
if _WEB_SHELL_SERVICE_SPEC is None or _WEB_SHELL_SERVICE_SPEC.loader is None:
    raise RuntimeError(f"Unable to load WebShellService from {_WEB_SHELL_SERVICE_PATH}")
_WEB_SHELL_SERVICE_MODULE = module_from_spec(_WEB_SHELL_SERVICE_SPEC)
_WEB_SHELL_SERVICE_SPEC.loader.exec_module(_WEB_SHELL_SERVICE_MODULE)
WebShellService = _WEB_SHELL_SERVICE_MODULE.WebShellService


class PendingGroupExposureTests(unittest.TestCase):
    def test_pending_buy_orders_count_toward_projected_group_exposure(self) -> None:
        with tempfile.TemporaryDirectory() as temp_dir:
            order_store = OrderStore(Path(temp_dir) / "orders.json")
            order_store.add(
                {
                    "action": "BUY",
                    "code": "000660",
                    "group_key": "semiconductor",
                    "qty": 1,
                    "price": 100_000.0,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                }
            )
            order_store.add(
                {
                    "action": "BUY",
                    "code": "042700",
                    "group_key": "semiconductor",
                    "qty": 1,
                    "price": 20_000.0,
                    "status": "SUBMITTED",
                    "fill_pending": True,
                    "broker_mode": "real",
                }
            )
            service = object.__new__(WebShellService)
            service.order_store = order_store

            count = WebShellService._pending_buy_group_count(service, group_key="semiconductor")

        self.assertEqual(count, 2)


if __name__ == "__main__":
    unittest.main()
