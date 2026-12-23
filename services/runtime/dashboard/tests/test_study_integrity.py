import json
from pathlib import Path
import sys

DASH_DIR = Path(__file__).resolve().parent.parent
if str(DASH_DIR) not in sys.path:
    sys.path.insert(0, str(DASH_DIR))

import study_integrity_gate as gate


def test_validate_question_rules():
    ok_mc = {
        "id": "t1",
        "q": "압력 단위로 옳은 것은?",
        "choices": ["Pa", "N", "J", "W"],
        "answer": "①",
    }
    assert gate.validate_question(ok_mc) == (True, "ok")

    lt4 = {
        "id": "t2",
        "q": "보기 부족 문항",
        "choices": ["A", "B", "C"],
        "answer": "①",
    }
    assert gate.validate_question(lt4) == (False, "lt4_choices")

    bad_ans = {
        "id": "t3",
        "q": "정답 범위 초과 문항",
        "choices": ["A", "B", "C", "D"],
        "answer": "⑤",
    }
    assert gate.validate_question(bad_ans) == (False, "invalid_answer")

    no_ans = {
        "id": "t4",
        "q": "정답 누락 문항",
        "choices": ["A", "B", "C", "D"],
        "answer": "",
    }
    assert gate.validate_question(no_ans) == (False, "invalid_answer")


def test_audit_blocks_duplicates():
    items = [
        {"id": "a1", "q": "같은  문제", "choices": ["1", "2", "3", "4"], "answer": "②"},
        {"id": "a2", "q": "같은 문제", "choices": ["1", "2", "3", "4"], "answer": "②"},
    ]
    res = gate.audit_question_bank(items)
    assert res["valid_count"] == 1
    assert res["blocked_count"] == 1
    assert res["reasons"]["duplicate"] == 1


def test_live_question_bank_audit():
    bank_path = DASH_DIR / "data" / "study_question_bank.json"
    data = json.loads(bank_path.read_text(encoding="utf-8"))
    res = gate.audit_question_bank(data.get("items") or [])
    # 2587 중 결함 60건(보기 4개 미만 3건, 정답 누락 5건, 중복 52건) 차단 후 2527건 통과
    assert res["total"] == 2587
    assert res["valid_count"] == 2527
    assert res["blocked_count"] == 60
    assert res["reasons"] == {"lt4_choices": 3, "invalid_answer": 5, "duplicate": 52}
