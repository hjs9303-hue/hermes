# 음악 품질 관문 시험: 가사 공통 열쇠 · 수집 정제 · 격리 표시
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import music_meta as m


def test_collection_gate_strips_broadcast_full_title():
    t, a, problems = m.collection_gate(
        "[아이유 - 라일락] Comeback Stage | M COUNTDOWN", "", "Mnet K-POP")
    assert "Comeback" not in t and "COUNTDOWN" not in t.upper()
    assert a == "아이유" and "라일락" in t and problems == []


def test_collection_gate_missing_artist_not_filled_by_channel():
    t, a, problems = m.collection_gate("어떤 곡 제목", "", "KBS Kpop")
    assert a == "" and "가수확인필요" in problems


def test_collection_gate_label_channel_not_artist():
    t, a, problems = m.collection_gate("Whiplash", "SMTOWN", "SMTOWN")
    assert a == "" and "가수확인필요" in problems


def test_isolated_video_ids(tmp_path):
    p = tmp_path / "iso.json"
    p.write_text(json.dumps({"isolated": [{"video_id": "abc12345678", "status": 403}]}),
                 encoding="utf-8")
    m._ISO_CACHE.update({"mtime": 0.0, "ids": frozenset()})
    assert m.is_isolated_video("abc12345678", p) is True
    assert m.is_isolated_video("zzz12345678", p) is False
