"""
대시보드 회귀 테스트 — '지금 잘 도는 것'을 고정한다.

목적: 수정할 때 뭐가 깨졌는지 30초 안에 알기.
원칙:
  - 서버를 띄우지 않고, 이미 떠 있는 http://127.0.0.1:8082 에 붙는다.
  - 응답의 '모양(키)'만 본다. 값은 매번 바뀌니 보지 않는다.
  - 실패하면 그 자체가 '깨졌다'는 신호다. 테스트를 느슨하게 고치지 말 것.

실행:  cd ~/.hermes/services/runtime/dashboard && python3 -m pytest tests/ -q
"""
import json
import os
import urllib.error
import urllib.request

import pytest

BASE = os.environ.get("DASH_BASE", "http://127.0.0.1:8082")
TIMEOUT = 15


def _get(path):
    """GET 해서 (상태코드, 본문bytes) 를 돌려준다. 연결 실패는 None."""
    try:
        req = urllib.request.Request(BASE + path, headers={"User-Agent": "regression-test"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception:
        return None, b""


def get_json(path):
    code, body = _get(path)
    if code is None:
        pytest.skip("서버에 닿지 않음 (대시보드가 꺼져 있거나 재시작 중)")
    assert code == 200, f"{path} 가 {code} 를 돌려줬어요"
    return json.loads(body.decode("utf-8", "replace"))


# ── 1. 서버 생존 ────────────────────────────────────────────
def test_health_returns_ok():
    d = get_json("/health")
    assert d["status"] == "ok"
    assert d["service"] == "hermes-dashboard"
    assert "uptime_seconds" in d


# ── 2. 작업판 (13명이 매일 쓰는 핵심) ────────────────────────
def test_backlog_shape():
    d = get_json("/api/backlog")
    assert d["ok"] is True
    for key in ("counts", "columns", "root"):
        assert key in d, f"backlog 응답에 {key} 가 없어요"
    assert isinstance(d["counts"], dict)
    assert isinstance(d["columns"], list)
    # 컬럼마다 key/title/items 가 있어야 화면이 그려진다
    for col in d["columns"]:
        assert "key" in col and "title" in col and "items" in col


def test_backlog_counts_are_numbers():
    d = get_json("/api/backlog")
    for name, n in d["counts"].items():
        assert isinstance(n, int), f"{name} 개수가 숫자가 아니에요: {n!r}"


# ── 3. 공부앱 ──────────────────────────────────────────────
def test_study_recent_shape():
    d = get_json("/api/study/recent")
    assert d["ok"] is True
    assert isinstance(d["items"], list)
    assert d["count"] == len(d["items"])
    for it in d["items"][:5]:
        assert "title" in it


def test_study_memos_shape():
    d = get_json("/api/study/memos")
    assert d["ok"] is True
    assert "items" in d
    assert "count" in d


def test_study_stats_shape():
    d = get_json("/api/study/stats")
    assert isinstance(d, dict)
    assert d, "빈 응답"


# ── 4. 투자앱 ──────────────────────────────────────────────
def test_investment_radar_shape():
    d = get_json("/api/investment/radar")
    assert isinstance(d, dict)


def test_investment_cash_ladder_shape():
    d = get_json("/api/investment/cash-ladder")
    assert isinstance(d, dict)


# ── 5. 뮤직앱 ──────────────────────────────────────────────
def test_music_chart_shape():
    d = get_json("/music-app/api/chart")
    assert isinstance(d, (dict, list))


# ── 6. 화면이 실제로 열리는가 ────────────────────────────────
@pytest.mark.parametrize("path", ["/", "/study-app", "/music-app", "/collab"])
def test_pages_serve_html(path):
    code, body = _get(path)
    if code is None:
        pytest.skip("서버에 닿지 않음")
    assert code in (200, 301, 302), f"{path} 가 {code}"
    if code == 200:
        head = body[:200].decode("utf-8", "replace").lower()
        assert "<html" in head or "<!doctype" in head, f"{path} 가 HTML 이 아니에요"


# ── 7. 정적 파일 ───────────────────────────────────────────
@pytest.mark.parametrize("path", ["/static/js/app-main.js", "/static/diagrams/accum.png"])
def test_static_assets(path):
    code, _ = _get(path)
    if code is None:
        pytest.skip("서버에 닿지 않음")
    assert code == 200, f"{path} 가 {code}"


# ── 8. /healthz (속까지 확인) ────────────────────────────────
def test_healthz_reports_dependencies():
    d = get_json("/healthz")
    assert d["status"] in ("ok", "degraded")
    assert "checks" in d
    for key in ("dashboard", "backlog_board"):
        assert key in d["checks"], f"{key} 확인 항목이 없어요"
        assert d["checks"][key]["ok"] is True, f"{key} 가 죽었다고 나와요"


def test_healthz_all_required_ok():
    d = get_json("/healthz")
    assert d["failed_required"] == [], f"필수 항목 실패: {d['failed_required']}"
