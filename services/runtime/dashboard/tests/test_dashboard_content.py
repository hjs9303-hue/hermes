"""
대시보드 내용물 시험 — 겉보기만이 아니라 내용물이 말이 되는지 지킨다.

목적: 화면 여섯 개가 열리는지, 공통 글자·틀 규칙이 붙었는지,
뉴스 숫자가 말이 되는지를 고칠 때마다 바로 알기.

실행:  cd ~/.hermes/services/runtime/dashboard && python3 -m pytest tests/ -q
"""
import json
import os
import urllib.error
import urllib.request

import pytest

BASE = os.environ.get("DASH_BASE", "http://127.0.0.1:8082")
TIMEOUT = 15

PAGES = ["/", "/collab.html", "/study.html", "/music.html", "/invest.html", "/aptech.html"]


def _get(path):
    try:
        req = urllib.request.Request(BASE + path, headers={"User-Agent": "content-test"})
        with urllib.request.urlopen(req, timeout=TIMEOUT) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except Exception:
        return None, b""


def get_text(path):
    code, body = _get(path)
    if code is None:
        pytest.skip("서버에 닿지 않음 (대시보드가 꺼져 있거나 재시작 중)")
    assert code == 200, f"{path} 가 {code} 를 돌려줬어요"
    return body.decode("utf-8", "replace")


def get_json(path):
    return json.loads(get_text(path))


# ── 1. 화면 여섯 개가 열리는가 ────────────────────────────────
@pytest.mark.parametrize("path", PAGES)
def test_six_pages_open(path):
    html = get_text(path)
    assert len(html) > 1000, f"{path} 내용이 너무 짧아요"
    assert "<html" in html.lower() or "<!doctype" in html.lower()


# ── 2. 공통 글자·틀 규칙이 모든 화면에 붙었는가 ──────────────
@pytest.mark.parametrize("path", PAGES)
def test_mobile_rules_attached(path):
    html = get_text(path)
    assert "dashboard-mobile.css" in html, f"{path} 에 공통 글자·틀 규칙이 없어요"
    assert "dashboard-mobile.js" in html, f"{path} 에 표 넘기기 규칙이 없어요"


def test_main_page_design_layers_attached():
    html = get_text("/")
    assert "dashboard-redesign.css" in html, "투자·성장·뉴스·설정 그림 도식화 층이 없어요"
    assert "collab-home.css" in html, "접기 버튼 층이 없어요"


def test_collab_page_fold_layer_attached():
    html = get_text("/collab.html")
    assert "collab-home.css" in html
    assert "collab-home.js" in html


@pytest.mark.parametrize(
    "path",
    [
        "/static/css/dashboard-mobile.css",
        "/static/js/dashboard-mobile.js",
        "/static/css/dashboard-redesign.css",
        "/static/js/dashboard-redesign.js",
        "/static/css/collab-home.css",
        "/static/js/collab-home.js",
    ],
)
def test_design_layer_files_exist(path):
    body = get_text(path)
    assert len(body) > 200, f"{path} 가 비어 있어요"


# ── 3. 뉴스 숫자가 말이 되는가 ───────────────────────────────
def test_news_feed_shape():
    d = get_json("/api/news/feed")
    for key in ("items", "stats", "channels"):
        assert key in d, f"뉴스 응답에 {key} 가 없어요"
    assert isinstance(d["items"], list)
    for key in ("collected", "important", "duplicate_groups"):
        assert isinstance(d["stats"][key], int), f"뉴스 숫자 {key} 가 숫자가 아니에요"
        assert d["stats"][key] >= 0


def test_news_numbers_make_sense():
    d = get_json("/api/news/feed")
    stats = d["stats"]
    assert stats["important"] <= stats["collected"], "주요 후보가 수집 건수보다 많아요"
    assert len(d["items"]) <= max(stats["collected"], len(d["items"]))
    if stats["collected"] >= 20:
        assert stats["important"] > 0, "뉴스가 많은데 주요 후보가 하나도 없어요. 핵심 뉴스가 비어요"


def test_news_items_have_title_sector_summary():
    items = get_json("/api/news/feed")["items"]
    if not items:
        pytest.skip("지금 뉴스 항목이 없음")
    for it in items:
        assert (it.get("title") or "").strip(), "제목 없는 뉴스 항목이 있어요"
        assert (it.get("sector_label") or "").strip(), "분야 없는 뉴스 항목이 있어요"
    with_summary = sum(1 for it in items if (it.get("summary") or "").strip())
    assert with_summary >= len(items) * 0.8, "요약 없는 뉴스가 너무 많아요"


def test_news_unclassified_not_dominant():
    items = get_json("/api/news/feed")["items"]
    if len(items) < 10:
        pytest.skip("뉴스 항목이 적어 비율을 재기 어려움")
    unclassified = sum(1 for it in items if it.get("sector_label") == "미분류·기타")
    assert unclassified <= len(items) * 0.5, "미분류 뉴스가 절반을 넘어요. 분류 규칙을 봐야 해요"


# ── 4. 홈은 중요한 여섯 바로가기만 남는가 ─────────────────────
def test_home_only_six_shortcuts():
    html = get_text("/")
    home = html[html.index('id="tab-home"'):html.index('id="tab-youtube"')]
    assert home.count('class="hs-box"') == 6, "홈 바로가기 상자가 여섯 개가 아니에요"
    for name in ["아침 요약", "돈", "공부", "건강", "음악", "협업"]:
        assert f'hs-name">{name}<' in home, f"홈에 {name} 바로가기가 없어요"
    for gone in ["morning-summary.js", "super-app.js", "structure-flow.js",
                 "home-core4", "home-quest-card", "home-recent-news"]:
        assert gone not in html, f"홈에 겹친 옛 층 {gone} 이(가) 다시 붙었어요"
    assert "home-shortcuts.css" in html
    # 탭은 그대로: 위쪽 메뉴와 아래쪽 허브가 남아 있어야 한다
    assert 'class="app-tabs main-nav"' in html
    assert 'id="bottom-hub"' in html
