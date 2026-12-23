import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

DASH = Path(__file__).resolve().parent.parent
if str(DASH) not in sys.path:
    sys.path.insert(0, str(DASH))

from routes import invest_macro  # noqa: E402


class TestKrDrawdown(unittest.TestCase):
    def test_drawdown_and_fallback_badge(self):
        sample = {
            "^KS11": {
                "symbol": "^KS11",
                "value": 5100.0,
                "date": "2026-12-18",
                "change_pct": -1.0,
                "series": [
                    {"date": "2026-06-22", "value": 6000.0},
                    {"date": "2026-12-18", "value": 5100.0},
                ],
            },
            "^KQ11": {
                "symbol": "^KQ11",
                "value": 750.0,
                "date": "2026-12-18",
                "change_pct": 2.0,
                "series": [
                    {"date": "2026-04-27", "value": 1000.0},
                    {"date": "2026-12-18", "value": 750.0},
                ],
            },
            "005930.KS": {
                "symbol": "005930.KS",
                "value": 177600.0,
                "date": "2026-12-18",
                "change_pct": -0.5,
                "series": [
                    {"date": "2026-06-18", "value": 200000.0},
                    {"date": "2026-12-18", "value": 177600.0},
                ],
            },
        }

        with tempfile.TemporaryDirectory() as td:
            cache_file = str(Path(td) / "macro_cache.json")
            with patch.dict(os.environ, {"INVEST_MACRO_CACHE_FILE": cache_file}):
                with patch.object(invest_macro, "_fetch_yahoo", side_effect=lambda sym, **kw: sample[sym]):
                    res = invest_macro.get_kr_payload(force=True)
                self.assertTrue(res["ok"])
                self.assertFalse(res["stale"])
                self.assertAlmostEqual(res["items"]["kospi"]["drawdown_pct"], -15.0, places=2)
                self.assertAlmostEqual(res["items"]["kosdaq"]["drawdown_pct"], -25.0, places=2)
                self.assertAlmostEqual(res["items"]["samsung"]["drawdown_pct"], -11.2, places=2)

                # Simulate live fetch failure -> must fall back to cached date badge
                with patch.object(invest_macro, "_fetch_yahoo", side_effect=RuntimeError("network down")):
                    fb = invest_macro.get_kr_payload(force=True)
                self.assertTrue(fb["ok"])
                self.assertTrue(fb["stale"])
                for key in ("kospi", "kosdaq", "samsung"):
                    self.assertTrue(fb["items"][key]["stale"])
                    self.assertTrue(fb["items"][key]["fallback"])
                    self.assertEqual(fb["items"][key]["date"], "2026-12-18")


if __name__ == "__main__":
    unittest.main()
