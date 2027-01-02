#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_astra_consult_v6.py — astra_consult_v6 격리 단위 테스트 (2027-01-02, 슬롯1).

실제 codex 호출 0 · 토큰 0 · 라이브 상태파일 무변경(임시 경로/임시 kg.db 복사본만 사용).
실행: python3 ~/.hermes/scripts/test_astra_consult_v6.py
"""
from __future__ import annotations

import contextlib
import datetime as dt
import fcntl
import json
import os
import shutil
import sys
import tempfile
import time
import uuid
from pathlib import Path

SCRIPTS_DIR = Path(__file__).resolve().parent
if str(SCRIPTS_DIR) not in sys.path:
    sys.path.insert(0, str(SCRIPTS_DIR))

import astra_consult_v6 as v6  # noqa: E402

HERMES = Path.home() / ".hermes"
ALL_ENV_KEYS = (
    "ASTRA_CONSULT_V6", "ASTRA_CTXPACK_V6", "ASTRA_CTXPACK_V1", "ASTRA_CTXPACK_REPOMIX_V1",
    "ASTRA_CONSULT_CACHE_V1", "ASTRA_CONSULT_ACCOUNT_AUTO_V1", "ASTRA_CONSULT_FALLBACK_V1",
    "ASTRA_CONSULT_LESSON_V1", "ASTRA_CONSULT_CACHE_PATH", "ASTRA_CONSULT_LESSON_KG_DB",
    "ASTRA_REPOMIX_MAX_CHARS", "CODEX_SLOTS_PER_ACCOUNT",
)


@contextlib.contextmanager
def env(**kv):
    old = {k: os.environ.get(k) for k in kv}
    try:
        for k, v in kv.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = str(v)
        yield
    finally:
        for k, v in old.items():
            if v is None:
                os.environ.pop(k, None)
            else:
                os.environ[k] = v


@contextlib.contextmanager
def clean_env(tmpdir: Path):
    """모든 ASTRA_* 스위치를 기본값으로 되돌리고 캐시/교훈 경로를 임시로 격리."""
    base = {k: None for k in ALL_ENV_KEYS}
    with env(**base):
        with env(ASTRA_CONSULT_CACHE_PATH=str(tmpdir / "astra_cache.json")):
            yield


def _iso(epoch: float) -> str:
    return dt.datetime.fromtimestamp(epoch, tz=dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def make_ledger(spec: dict, now: float | None = None) -> dict:
    now = time.time() if now is None else float(now)
    accounts = {}
    for i, (w, (u5, u7)) in enumerate(spec.items()):
        accounts[w] = {
            "account": w, "provider": "codex", "pool_id": f"codex:pool{i}", "model": "gpt-6.3-astra",
            "primary_5h_used_percent": u5, "primary_5h_resets_at_epoch": int(now) + 3600,
            "secondary_7d_used_percent": u7, "secondary_7d_resets_at_epoch": int(now) + 86400 * 3,
            "measured_at": _iso(now - 60), "state": "measured",
        }
    return {"schema": "quota_ledger_v1", "updated_at": _iso(now), "accounts": accounts}


def ok_raw(text: str = "충분히 긴 정상 자문 응답 텍스트입니다. 열 가지 개선안과 TOP 5를 포함합니다.", tokens: int | None = 12345) -> dict:
    raw = {"ok": True, "action": "executed", "stdout": text, "model_used": "gpt-6.3-astra"}
    if tokens is not None:
        raw["telemetry"] = {"token_usage": {"total_tokens": tokens}}
    return raw


class FakeHost:
    """codex_guard_wrapper 대역(함수 주입). 실제 codex·네트워크 호출 0."""

    def __init__(self, tmpdir: Path, run_results=None, ledger=None, guards=None,
                 v5_text: str = "[자동 4축 맥락 v5 테스트]\n- 상황(테스트)\n"):
        self.tmpdir = tmpdir
        self.calls: list[dict] = []
        self.run_results = list(run_results) if run_results is not None else [ok_raw()]
        self.guards = dict(guards or {})
        self.v5_text = v5_text
        self.ledger_path = tmpdir / "quota_ledger.json"
        self.ledger_path.write_text(json.dumps(ledger or make_ledger({
            "codex_auto": (5.0, 1.0), "codex_auto_2": (34.0, 16.0), "codex_auto_3": (58.0, 12.0),
        })), encoding="utf-8")
        self.CODEX_AUTO_SLOT_CONFIG = {
            w: {"codex_home": None, "lock_path": tmpdir / f"{w}.lock",
                "write_allowlist": (), "enabled_env": "X", "expires_env": "Y"}
            for w in ("codex_auto", "codex_auto_2", "codex_auto_3")
        }

    def evaluate_guard(self, worker_id=None, today=None):
        return {"action": self.guards.get(worker_id, "ready"), "worker_id": worker_id}

    def _quota_ledger_path(self):
        return self.ledger_path

    def _build_astra_4axis_ctxpack_0tok(self, goal=""):
        return self.v5_text

    def run_astra_exec(self, **kw):
        self.calls.append(kw)
        if not self.run_results:
            raise AssertionError("예상 외 추가 호출: 폴백이 1회를 넘었다")
        r = self.run_results.pop(0)
        if isinstance(r, Exception):
            raise r
        return r


# ───────────────────────── 테스트 케이스 ─────────────────────────
def t01_contract_schema_success(tmp):
    with clean_env(tmp):
        h = FakeHost(tmp, run_results=[ok_raw()])
        res = v6.consult_1turn_astra_v6(goal="테스트 자문 목표", facts_0tok="사실", host=h, worker_id="codex_auto_2")
        for k in v6.CONTRACT_KEYS:
            assert k in res, f"계약키 누락 {k}"
        assert res["ok"] is True and res["empty_guard"] is False and res["error"] == ""
        assert isinstance(res["text"], str) and len(res["text"]) >= 20
        assert res["total_tokens"] == 12345 and isinstance(res["elapsed_s"], float)
        assert res["worker_id"] == "codex_auto_2" and res["cached"] is False
        assert list(res.keys())[:7] == list(v6.CONTRACT_KEYS)


def t02_empty_guard_blocks_short_ok(tmp):
    with clean_env(tmp):
        h = FakeHost(tmp, run_results=[ok_raw(text="짧다", tokens=10), ok_raw()])
        res = v6.consult_1turn_astra_v6(goal="빈응답 차단 테스트", facts_0tok="f", host=h, worker_id="codex_auto_2")
        assert res["ok"] is True and res["empty_guard"] is False  # 최종(폴백) 응답은 정상
        assert res["attempts"][0]["empty_guard"] is True and res["attempts"][0]["ok"] is False
        assert res["attempts"][0]["error"] == "empty_response_lt20"
        assert res["fallback_used"] is True and len(res["attempts"]) == 2
        assert res["worker_id"] != res["attempts"][0]["worker_id"]


def t03_empty_guard_blocks_short_ok_no_fallback(tmp):
    with clean_env(tmp):
        with env(ASTRA_CONSULT_FALLBACK_V1="0"):
            h = FakeHost(tmp, run_results=[ok_raw(text="짧은 응답 19자 미만")])
            res = v6.consult_1turn_astra_v6(goal="빈응답 단독 차단", facts_0tok="f", host=h)
            assert res["ok"] is False and res["empty_guard"] is True
            assert res["error"] == "empty_response_lt20" and len(h.calls) == 1


def t04_empty_guard_boundary_20_chars(tmp):
    assert v6.is_empty_guarded("가" * 19) is True
    assert v6.is_empty_guarded("가" * 20) is False
    assert v6.is_empty_guarded("   " + "가" * 19 + "   ") is True   # strip 후 19자 → 차단
    assert v6.is_empty_guarded("   " + "가" * 20 + "   ") is False
    assert v6.is_empty_guarded("") is True and v6.is_empty_guarded(None) is True


def t05_failure_schema_and_error(tmp):
    with clean_env(tmp):
        with env(ASTRA_CONSULT_FALLBACK_V1="0"):
            h = FakeHost(tmp, run_results=[{"ok": False, "action": "slot_busy", "reason": "slot_busy_1_concurrent"}])
            res = v6.consult_1turn_astra_v6(goal="실패 스키마", facts_0tok="f", host=h)
            for k in v6.CONTRACT_KEYS:
                assert k in res
            assert res["ok"] is False and res["text"] == "" and res["total_tokens"] is None
            assert "slot_busy" in res["error"] and res["empty_guard"] is False


def t06_total_tokens_unknown_is_none(tmp):
    with clean_env(tmp):
        h = FakeHost(tmp, run_results=[ok_raw(tokens=None)])
        res = v6.consult_1turn_astra_v6(goal="토큰 미측정", facts_0tok="f", host=h, worker_id="codex_auto_2")
        assert res["ok"] is True and res["total_tokens"] is None and res["total_tokens_known"] is False


def t07_cache_hit_zero_tokens(tmp):
    with clean_env(tmp):
        h = FakeHost(tmp, run_results=[ok_raw(tokens=999), ok_raw(tokens=888)])
        r1 = v6.consult_1turn_astra_v6(goal="캐시 히트 테스트", facts_0tok="같은 사실", host=h, worker_id="codex_auto_2", save_lesson=False)
        assert r1["ok"] is True and r1["cached"] is False and len(h.calls) == 1
        r2 = v6.consult_1turn_astra_v6(goal="캐시 히트 테스트", facts_0tok="같은 사실", host=h, worker_id="codex_auto_2", save_lesson=False)
        assert r2["ok"] is True and r2["cached"] is True
        assert r2["total_tokens"] == 0 and len(h.calls) == 1, "캐시 히트인데 실행이 또 불렸다"
        assert r2["text"] == r1["text"] and r2["cache_age_s"] is not None and r2["orig_total_tokens"] == 999
        assert list(r2.keys())[:7] == list(v6.CONTRACT_KEYS)


def t08_cache_expired_ttl(tmp):
    with clean_env(tmp):
        cpath = tmp / "astra_cache.json"
        key = v6.cache_key("만료 테스트", "f", "low", "")
        assert v6.cache_store(cpath, key, goal="만료 테스트", text="충분히 긴 캐시 텍스트입니다 열 글자 이상 확보", worker_id="codex_auto_2", model="m", orig_total_tokens=1, now=time.time() - 1801)
        assert v6.cache_lookup(cpath, key) is None, "TTL 1800초 지난 캐시가 히트되었다"
        assert v6.cache_lookup(cpath, key, now=time.time() - 1000, ttl=1800) is not None
        h = FakeHost(tmp, run_results=[ok_raw()])
        with env(ASTRA_CONSULT_CACHE_PATH=str(cpath)):
            res = v6.consult_1turn_astra_v6(goal="만료 테스트", facts_0tok="f", host=h, worker_id="codex_auto_2", save_lesson=False)
            assert res["cached"] is False and len(h.calls) == 1


def t09_cache_force_bypass(tmp):
    with clean_env(tmp):
        h = FakeHost(tmp, run_results=[ok_raw(tokens=100), ok_raw(tokens=200)])
        v6.consult_1turn_astra_v6(goal="force 우회 테스트", facts_0tok="f", host=h, worker_id="codex_auto_2", save_lesson=False)
        res = v6.consult_1turn_astra_v6(goal="force 우회 테스트", facts_0tok="f", host=h, worker_id="codex_auto_2", force=True, save_lesson=False)
        assert res["cached"] is False and res["force"] is True and len(h.calls) == 2 and res["total_tokens"] == 200


def t10_cache_key_facts_sensitive(tmp):
    with clean_env(tmp):
        k1 = v6.cache_key("같은 목표", "사실 A", "low", "")
        k2 = v6.cache_key("같은 목표", "사실 B", "low", "")
        k3 = v6.cache_key("같은 목표", "사실 A", "high", "")
        assert k1 != k2 and k1 != k3


def t11_cache_not_stored_for_failure(tmp):
    with clean_env(tmp):
        with env(ASTRA_CONSULT_FALLBACK_V1="0"):
            h = FakeHost(tmp, run_results=[{"ok": False, "action": "timeout", "reason": "timeout_180s"}])
            res = v6.consult_1turn_astra_v6(goal="실패 캐시 미저장", facts_0tok="f", host=h, save_lesson=False)
            assert res["ok"] is False
            assert v6.cache_lookup(tmp / "astra_cache.json", res["cache_key"]) is None


def t12_account_auto_picks_best_headroom(tmp):
    with clean_env(tmp):
        led = make_ledger({"codex_auto": (90.0, 20.0), "codex_auto_2": (10.0, 5.0), "codex_auto_3": (60.0, 10.0)})
        h = FakeHost(tmp, ledger=led, run_results=[ok_raw()])
        res = v6.consult_1turn_astra_v6(goal="계정 자동선택 테스트", facts_0tok="f", host=h, save_lesson=False)
        assert res["ok"] is True and res["worker_id"] == "codex_auto_2", f"여유 최대(codex_auto_2) 선택 실패: {res['worker_id']}"
        assert h.calls[0]["worker_id"] == "codex_auto_2"
        assert [c["worker_id"] for c in res["candidates"]][0] == "codex_auto_2"


def t13_account_auto_skips_busy_slot(tmp):
    with clean_env(tmp):
        led = make_ledger({"codex_auto": (80.0, 20.0), "codex_auto_2": (5.0, 5.0), "codex_auto_3": (30.0, 10.0)})
        h = FakeHost(tmp, ledger=led, run_results=[ok_raw()])
        # codex_auto_2 슬롯 잠금을 실제로 점유(다른 프로세스가 쓰는 상황 모사)
        lf = open(h.CODEX_AUTO_SLOT_CONFIG["codex_auto_2"]["lock_path"], "a", encoding="utf-8")
        fcntl.flock(lf, fcntl.LOCK_EX | fcntl.LOCK_NB)
        try:
            res = v6.consult_1turn_astra_v6(goal="슬롯 점유 회피 테스트", facts_0tok="f", host=h, save_lesson=False)
            assert res["ok"] is True and res["worker_id"] == "codex_auto_3", f"점유 슬롯을 피하지 못함: {res['worker_id']}"
        finally:
            fcntl.flock(lf, fcntl.LOCK_UN)
            lf.close()


def t14_preferred_pins_first(tmp):
    with clean_env(tmp):
        led = make_ledger({"codex_auto": (5.0, 5.0), "codex_auto_2": (50.0, 10.0), "codex_auto_3": (20.0, 10.0)})
        h = FakeHost(tmp, ledger=led, run_results=[ok_raw()])
        res = v6.consult_1turn_astra_v6(goal="명시 계정 우선 테스트", facts_0tok="f", host=h, worker_id="codex_auto_2", save_lesson=False)
        assert res["worker_id"] == "codex_auto_2"


def t15_fallback_once_on_slot_busy(tmp):
    with clean_env(tmp):
        led = make_ledger({"codex_auto": (10.0, 5.0), "codex_auto_2": (20.0, 5.0), "codex_auto_3": (30.0, 5.0)})
        h = FakeHost(tmp, ledger=led, run_results=[
            {"ok": False, "action": "slot_busy", "reason": "slot_busy_1_concurrent"},
            ok_raw(tokens=777),
        ])
        res = v6.consult_1turn_astra_v6(goal="슬롯 점유 폴백 테스트", facts_0tok="f", host=h, save_lesson=False)
        assert res["ok"] is True and res["fallback_used"] is True and len(h.calls) == 2
        assert h.calls[0]["worker_id"] == "codex_auto" and h.calls[1]["worker_id"] == "codex_auto_2"
        assert res["worker_id"] == "codex_auto_2" and res["total_tokens"] == 777


def t16_fallback_once_on_timeout(tmp):
    with clean_env(tmp):
        h = FakeHost(tmp, run_results=[{"ok": False, "action": "timeout", "reason": "timeout_180s"}, ok_raw()])
        res = v6.consult_1turn_astra_v6(goal="타임아웃 폴백 테스트", facts_0tok="f", host=h, worker_id="codex_auto", save_lesson=False)
        assert res["ok"] is True and res["fallback_used"] is True and len(h.calls) == 2 and res["worker_id"] != "codex_auto"


def t17_fallback_at_most_once(tmp):
    with clean_env(tmp):
        h = FakeHost(tmp, run_results=[
            {"ok": False, "action": "slot_busy", "reason": "slot_busy_1_concurrent"},
            {"ok": False, "action": "slot_busy", "reason": "slot_busy_1_concurrent"},
            ok_raw(),  # 세 번째는 절대 소비되면 안 된다
        ])
        res = v6.consult_1turn_astra_v6(goal="폴백 1회 상한 테스트", facts_0tok="f", host=h, save_lesson=False)
        assert res["ok"] is False and len(h.calls) == 2, f"폴백이 1회를 넘었다: {len(h.calls)}"
        assert res["fallback_used"] is True and len(res["attempts"]) == 2


def t18_fallback_disabled_by_env(tmp):
    with clean_env(tmp):
        with env(ASTRA_CONSULT_FALLBACK_V1="0"):
            h = FakeHost(tmp, run_results=[{"ok": False, "action": "slot_busy", "reason": "slot_busy"}, ok_raw()])
            res = v6.consult_1turn_astra_v6(goal="폴백 스위치 끄기", facts_0tok="f", host=h, save_lesson=False)
            assert res["ok"] is False and len(h.calls) == 1 and res["fallback_used"] is False


def t19_exception_in_run_triggers_fallback(tmp):
    with clean_env(tmp):
        h = FakeHost(tmp, run_results=[RuntimeError("boom"), ok_raw()])
        res = v6.consult_1turn_astra_v6(goal="예외 폴백 테스트", facts_0tok="f", host=h, worker_id="codex_auto", save_lesson=False)
        assert res["ok"] is True and res["fallback_used"] is True
        assert res["attempts"][0]["action"] == "exception" and "RuntimeError" in res["attempts"][0]["error"]


def t20_rollback_env_uses_v5_path(tmp):
    import codex_guard_wrapper as cgw
    orig = cgw.run_astra_exec
    called = {}

    def fake(**kw):
        called.update(kw)
        return {"ok": True, "action": "executed", "stdout": "legacy v5 응답 텍스트입니다 충분히 깁니다", "duration_sec": 0.1}

    try:
        with env(ASTRA_CONSULT_V6="0", ASTRA_CTXPACK_V1="0", ASTRA_CONSULT_CACHE_PATH=str(tmp / "cache.json")):
            cgw.run_astra_exec = fake
            res = cgw.consult_1turn_astra(goal="롤백 테스트", facts_0tok="f", worker_id="codex_auto_2")
        assert res.get("action") == "executed" and "stdout" in res
        assert "empty_guard" not in res and "cached" not in res, "ASTRA_CONSULT_V6=0 인데 v6 경로가 쓰였다"
        assert called.get("worker_id") == "codex_auto_2" and called.get("model") == "gpt-6.3-astra"
    finally:
        cgw.run_astra_exec = orig


def t21_wrapper_dispatch_v6(tmp):
    import codex_guard_wrapper as cgw
    orig = cgw.run_astra_exec
    try:
        with env(ASTRA_CONSULT_V6="1", ASTRA_CTXPACK_V1="0", ASTRA_CTXPACK_V6="0",
                 ASTRA_CONSULT_ACCOUNT_AUTO_V1="0", ASTRA_CONSULT_LESSON_V1="0",
                 ASTRA_CONSULT_CACHE_PATH=str(tmp / "cache.json")):
            cgw.run_astra_exec = lambda **kw: ok_raw(tokens=4321)
            res = cgw.consult_1turn_astra(goal="wrapper 위임 테스트", facts_0tok="f", worker_id="codex_auto_2")
        for k in v6.CONTRACT_KEYS:
            assert k in res, f"wrapper 경유 v6 계약키 누락 {k}"
        assert res["ok"] is True and res["worker_id"] == "codex_auto_2" and res["total_tokens"] == 4321
        assert res["cached"] is False and res["ticket_id"] == "CONSULT-1TURN"
    finally:
        cgw.run_astra_exec = orig


def t22_ctxpack_v6_contains_macro_micro(tmp):
    with clean_env(tmp):
        with env(ASTRA_CTXPACK_REPOMIX_V1="0"):
            text, meta = v6.build_ctxpack_v6(None, "도커 컨테이너와 마운트 구조 정리 방안")
            assert "실시간 거시" in text and "정본 존재" in text and "마운트" in text
            assert meta["v6_extra_chars"] > 0 and meta["canon"] is True
            assert "container" in meta.get("domains", [])
            # v6 확장 끄면 v5 base만
            with env(ASTRA_CTXPACK_V6="0"):
                t2, m2 = v6.build_ctxpack_v6(None, "도커 컨테이너")
                assert t2 == "" and m2["v6_extra_chars"] == 0 and m2["v6_enabled"] is False


def t23_detect_domains_cases(tmp):
    assert "container" in v6.detect_domains("도커 컨테이너 재기동 문제")
    assert "storage" in v6.detect_domains("NAS 마운트 용량 증설")
    assert "design" in v6.detect_domains("앱 화면 CSS 색상") or "design" in v6.detect_domains("디자인 시안")
    assert v6.detect_domains("안녕") == {"general"}


def t24_repomix_select_caps(tmp):
    rows = [
        {"exists": True, "size": 100000, "path": "/a"},
        {"exists": True, "size": 500, "path": "/b"},
        {"exists": True, "size": 1000, "path": "/c"},
        {"exists": True, "size": 10, "path": "/d_tiny"},
        {"exists": True, "size": 200000, "path": "/e_too_big"},
        {"exists": False, "size": 100, "path": "/f_missing"},
    ]
    picked = v6._repomix_select_files(rows, max_files=2, max_file_bytes=120000, max_total_bytes=100000)
    assert picked == ["/b", "/c"], picked


def t25_repomix_snippet_bounded(tmp):
    with clean_env(tmp):
        src = SCRIPTS_DIR / "astra_consult_v6.py"
        out, meta = v6._repomix_snippet([str(src)], max_chars=300)
        assert meta.get("ok") is True, meta
        assert len(out) <= 300 + 40, f"상한 초과: {len(out)}"
        assert meta.get("truncated") is True and "상한 절단" in out
        out2, meta2 = v6._repomix_snippet([])
        assert out2 == "" and meta2["ok"] is False


def t26_extract_principles(tmp):
    txt = "개선안 나열...\n\n채택 원리: 먼저 기존 부품 재사용 가능성을 확인한다.\n채택 원리: 잠금 순서를 항상 하나로 고정한다."
    ps = v6.extract_principles(txt, limit=2)
    assert len(ps) == 2 and ps[0].startswith("먼저") and ps[1].startswith("잠금")
    assert v6.extract_principles("원리 없음") == []


def t27_lesson_insert_then_merge_dedup(tmp):
    with clean_env(tmp):
        db = tmp / "kg_copy.db"
        shutil.copy(str(HERMES / "data" / "kg.db"), str(db))
        goal = "교훈 중복방지 테스트 " + uuid.uuid4().hex[:8]
        text = "예시 응답\n채택 원리: 캐시는 성공 응답만 저장한다.\n채택 원리: 실패 시 폴백은 한 번만 한다."
        r1 = v6.record_consult_lesson(goal, text, kg_db=str(db))
        r2 = v6.record_consult_lesson(goal, text, kg_db=str(db))
        assert r1["saved"] is True and r1["action"] == "inserted", r1
        assert r2["saved"] is True and r2["action"] == "merged", r2
        fp1 = (r1.get("result") or {}).get("fingerprint")
        fp2 = (r2.get("result") or {}).get("fingerprint")
        assert fp1 and fp1 == fp2
        import sqlite3
        con = sqlite3.connect(str(db))
        n, hits = con.execute("SELECT COUNT(*), MAX(hits) FROM hive_lessons WHERE fingerprint = ?", (fp1,)).fetchone()
        con.close()
        assert n == 1 and hits == 2, (n, hits)


def t28_lesson_no_principle_no_write(tmp):
    with clean_env(tmp):
        db = tmp / "kg_copy2.db"
        shutil.copy(str(HERMES / "data" / "kg.db"), str(db))
        r = v6.record_consult_lesson("원리 없는 자문", "그냥 답변만 있음", kg_db=str(db))
        assert r["saved"] is False and r["action"] == "no_principle_found"


def t29_consult_flow_saves_lesson(tmp):
    with clean_env(tmp):
        db = tmp / "kg_copy3.db"
        shutil.copy(str(HERMES / "data" / "kg.db"), str(db))
        text = ("개선안과 TOP 5 정리\n\n채택 원리: 거시 실측을 먼저 붙이고 미시는 상한 안에서만 붙인다.")
        h = FakeHost(tmp, run_results=[ok_raw(text=text, tokens=55)])
        with env(ASTRA_CONSULT_LESSON_KG_DB=str(db)):
            res = v6.consult_1turn_astra_v6(goal="교훈 저장 플로우 " + uuid.uuid4().hex[:8], facts_0tok="f",
                                            host=h, worker_id="codex_auto_2", save_lesson=True)
        assert res["ok"] is True
        assert res["lesson"]["saved"] is True and res["lesson"]["action"] in ("inserted", "merged")
        assert res["lesson"]["principles"][0].startswith("거시 실측")


def t30_lesson_env_off_skips_save(tmp):
    with clean_env(tmp):
        with env(ASTRA_CONSULT_LESSON_V1="0"):
            text = "개선안\n채택 원리: 저장되면 안 되는 원리 문장입니다."
            h = FakeHost(tmp, run_results=[ok_raw(text=text)])
            res = v6.consult_1turn_astra_v6(goal="교훈 저장 끄기", facts_0tok="f", host=h, worker_id="codex_auto_2")
            assert res["ok"] is True and "lesson" not in res


CASES = [
    ("01_contract_schema_success", t01_contract_schema_success),
    ("02_empty_guard_blocks_short_ok_with_fallback", t02_empty_guard_blocks_short_ok),
    ("03_empty_guard_blocks_short_ok_no_fallback", t03_empty_guard_blocks_short_ok_no_fallback),
    ("04_empty_guard_boundary_20chars", t04_empty_guard_boundary_20_chars),
    ("05_failure_schema_and_error", t05_failure_schema_and_error),
    ("06_total_tokens_unknown_is_none", t06_total_tokens_unknown_is_none),
    ("07_cache_hit_zero_tokens", t07_cache_hit_zero_tokens),
    ("08_cache_expired_ttl", t08_cache_expired_ttl),
    ("09_cache_force_bypass", t09_cache_force_bypass),
    ("10_cache_key_facts_sensitive", t10_cache_key_facts_sensitive),
    ("11_cache_not_stored_for_failure", t11_cache_not_stored_for_failure),
    ("12_account_auto_picks_best_headroom", t12_account_auto_picks_best_headroom),
    ("13_account_auto_skips_busy_slot", t13_account_auto_skips_busy_slot),
    ("14_preferred_pins_first", t14_preferred_pins_first),
    ("15_fallback_once_on_slot_busy", t15_fallback_once_on_slot_busy),
    ("16_fallback_once_on_timeout", t16_fallback_once_on_timeout),
    ("17_fallback_at_most_once", t17_fallback_at_most_once),
    ("18_fallback_disabled_by_env", t18_fallback_disabled_by_env),
    ("19_exception_in_run_triggers_fallback", t19_exception_in_run_triggers_fallback),
    ("20_rollback_env_uses_v5_path", t20_rollback_env_uses_v5_path),
    ("21_wrapper_dispatch_v6", t21_wrapper_dispatch_v6),
    ("22_ctxpack_v6_macro_micro", t22_ctxpack_v6_contains_macro_micro),
    ("23_detect_domains", t23_detect_domains_cases),
    ("24_repomix_select_caps", t24_repomix_select_caps),
    ("25_repomix_snippet_bounded", t25_repomix_snippet_bounded),
    ("26_extract_principles", t26_extract_principles),
    ("27_lesson_insert_then_merge_dedup", t27_lesson_insert_then_merge_dedup),
    ("28_lesson_no_principle_no_write", t28_lesson_no_principle_no_write),
    ("29_consult_flow_saves_lesson", t29_consult_flow_saves_lesson),
    ("30_lesson_env_off_skips_save", t30_lesson_env_off_skips_save),
]


def main() -> int:
    passed = 0
    failed = []
    for name, fn in CASES:
        td = Path(tempfile.mkdtemp(prefix="astra_v6_test_"))
        try:
            fn(td)
            print(f"PASS {name}")
            passed += 1
        except Exception as exc:  # noqa: BLE001
            import traceback
            print(f"FAIL {name}: {type(exc).__name__}: {exc}")
            traceback.print_exc()
            failed.append(name)
        finally:
            shutil.rmtree(td, ignore_errors=True)
    print(f"\nRESULT: {passed}/{len(CASES)} PASS" + ("" if not failed else f" · FAILED={failed}"))
    return 0 if not failed else 1


if __name__ == "__main__":
    raise SystemExit(main())
