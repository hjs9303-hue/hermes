"""261217-AX25 VR 2주 사이클 리포트 단위 테스트."""
import os
import sys
import tempfile
import unittest
from pathlib import Path

DASH_DIR = Path(__file__).resolve().parent.parent
if str(DASH_DIR) not in sys.path:
    sys.path.insert(0, str(DASH_DIR))

from routes import vr_cycle_report as vcr


class TestVrCycleReport(unittest.TestCase):
    def test_lint_no_judgment_blocks_forbidden(self):
        bad = vcr.lint_no_judgment("이 종목은 지금 사라 그리고 목표가 100달러다.")
        self.assertFalse(bad["ok"])
        self.assertIn("사라", bad["violations"])
        self.assertIn("목표가", bad["violations"])

        good = vcr.lint_no_judgment("V 10,000달러, Pool 5,000달러, 밴드 안 유지 구간입니다.")
        self.assertTrue(good["ok"])
        self.assertEqual(good["violations"], [])

    def test_generate_and_compare_two_cycles(self):
        macro_mock = {
            "risk": {
                "items": {
                    "sp500": {"value": 6000.0, "date": "2026-12-18", "source": "Yahoo Finance", "series": []},
                    "vix": {
                        "value": 18.5, "date": "2026-12-18", "source": "Yahoo Finance",
                        "series": [{"date": "2026-12-04", "value": 15.0}, {"date": "2026-12-18", "value": 18.5}],
                    },
                    "us10y": {"value": 4.25, "date": "2026-12-18", "source": "Yahoo Finance", "series": []},
                    "gold": {"value": 2650.0, "date": "2026-12-18", "source": "Yahoo Finance", "series": []},
                    "oil": {"value": 70.5, "date": "2026-12-18", "source": "Yahoo Finance", "series": []},
                    "fear_greed": {"value": 45, "label_ko": "중립", "date": "2026-12-18", "source": "Alternative.me"},
                }
            },
            "fx": {
                "live": {
                    "value": 1342.98, "date": "2026-12-18", "source": "Frankfurter (ECB)",
                    "series": [{"date": "2026-12-04", "value": 1330.0}, {"date": "2026-12-18", "value": 1342.98}],
                }
            },
        }
        kr_mock = {
            "items": {
                "kospi": {
                    "ok": True, "value": 5156.82, "digits": 2, "unit": "pt",
                    "drawdown_pct": -43.42, "date": "2026-12-18", "source": "Yahoo Finance",
                    "series": [{"date": "2026-12-04", "value": 5000.0}, {"date": "2026-12-18", "value": 5156.82}],
                }
            }
        }
        with tempfile.TemporaryDirectory() as tmp:
            old_nas = os.environ.get("VR_REPORT_NAS_DIR")
            old_st = os.environ.get("VR_REPORT_STATE_FILE")
            try:
                os.environ["VR_REPORT_NAS_DIR"] = tmp
                os.environ["VR_REPORT_STATE_FILE"] = str(Path(tmp) / "state.json")

                r1 = vcr.generate_report(
                    {"v": 10000, "pool": 5000, "g": 10, "deposit": 500},
                    macro_payload=macro_mock, kr_payload=kr_mock, save_nas=True,
                )
                self.assertTrue(r1["ok"])
                self.assertTrue(r1["lint"]["ok"])
                p1 = Path(r1["report_path"])
                self.assertTrue(p1.is_file())
                md1 = p1.read_text(encoding="utf-8")
                self.assertIn("직전 비교 기준일: 미확인", md1)
                self.assertIn("1,342.98원", md1)
                self.assertIn("코스닥 (^KQ11): 미확인", md1)

                r2 = vcr.generate_report(
                    {"v": 11000, "pool": 4500, "g": 10, "deposit": 500},
                    macro_payload=macro_mock, kr_payload=kr_mock, save_nas=True,
                )
                self.assertTrue(r2["ok"])
                md2 = Path(r2["report_path"]).read_text(encoding="utf-8")
                self.assertIn("+$1,000.00 (+10.00%)", md2)
                self.assertIn("-$500.00 (-10.00%)", md2)
            finally:
                if old_nas is None:
                    os.environ.pop("VR_REPORT_NAS_DIR", None)
                else:
                    os.environ["VR_REPORT_NAS_DIR"] = old_nas
                if old_st is None:
                    os.environ.pop("VR_REPORT_STATE_FILE", None)
                else:
                    os.environ["VR_REPORT_STATE_FILE"] = old_st


if __name__ == "__main__":
    unittest.main()
