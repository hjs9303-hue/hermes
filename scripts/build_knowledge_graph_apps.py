#!/usr/bin/env python3
"""🧩 지식그래프 앱 노드 생성·검증기 — knowledge_graph.html (KG-APPS, 261224).

역할
  1) `services/runtime/dashboard/knowledge_graph.html` 안의
     `/* KG_APPS_DATA_BEGIN */ … /* KG_APPS_DATA_END */` 사이를 단일 모델(APP_MODEL)에서
     다시 만들어 넣는다(--apply, 백업 `.bak_appnodes` 자동).
  2) N100 실설치 목록(docker ps · pip list · shared 웹부품 파일)과 대조해
     "그 부품이 지금 정말 있나"를 검산한다(--check).
  3) 앱 8개 · 연결 부품 수 · 미사용 추천 수를 JSON 영수증으로 돌려준다.

모델 근거
  · 쓰는 부품(used)  : 2026-12-24 코드 실측(앱 html/src · routes/*.py · 관련 scripts)
  · 추천 부품(rec)   : downloads/N100_도커_부품_앱흡수_100선_2026-12-24.md 의 미연결 항목
  · 무료 AI 6종      : state/free_fallback_endpoints.json 실응답 6종
                       (cerebras · groq · openrouter · gemini · nvidia · ovhcloud)

사용
  python3 scripts/build_knowledge_graph_apps.py --check
  python3 scripts/build_knowledge_graph_apps.py --apply
  python3 scripts/build_knowledge_graph_apps.py --apply --no-backup

롤백: knowledge_graph.html.bak_appnodes 를 되돌리면 끝(1초).
"""
from __future__ import annotations

import argparse
import datetime as _dt
import json
import pathlib
import shutil
import subprocess
import sys

HERMES = pathlib.Path("/home/fred9303/.hermes")
DASH = HERMES / "services/runtime/dashboard"
KG_HTML = DASH / "knowledge_graph.html"
BACKUP = DASH / "knowledge_graph.html.bak_appnodes"
SHARED_DIRS = (DASH / "shared", DASH / "static/shared")
BEGIN = "/* KG_APPS_DATA_BEGIN */"
END = "/* KG_APPS_DATA_END */"

CATS = {
    "docker": {"label": "도커", "icon": "🐳", "color": "#3b82f6", "cls": "docker"},
    "py": {"label": "파이썬·CLI", "icon": "🐍", "color": "#10b981", "cls": "py"},
    "ai": {"label": "무료 AI", "icon": "🤖", "color": "#8b5cf6", "cls": "ai"},
    "web": {"label": "공용 웹부품", "icon": "🧩", "color": "#f59e0b", "cls": "web"},
}

# (id, 라벨, 아이콘, 경로, 색, 한줄설명, used=[(이름, 분류, 왜)], rec=[(이름, 분류, 왜)])
APP_MODEL = [
    {
        "id": "home", "label": "홈", "icon": "🏠", "path": "/", "color": "#b45309",
        "desc": "오늘 한눈에 · 10초 요약 · 아침 성적표",
        "used": [
            ("home-core.js", "web", "홈 '오늘 한눈에' 핵심 위젯"),
            ("layout-presets.js", "web", "홈 레이아웃 프리셋"),
            ("app-shell.js", "web", "공용 앱 껍데기·테마"),
            ("design-studio.js", "web", "디자인 스튜디오"),
            ("multi-style-tokens.css", "web", "공용 스타일 토큰"),
            ("sqlite3", "py", "queue.db·state.db(백로그·10초 요약)"),
            ("redis", "py", "사내연락망(/api/team-bus) 실시간 상태"),
        ],
        "rec": [
            ("beszel", "docker", "서버 CPU·RAM·디스크 3줄 미니카드"),
            ("uptime-kuma", "docker", "6개 모니터 정상/장애 배지 1줄"),
            ("psutil", "py", "홈 카드 0.1초 로컬 부하·메모리 계산"),
            ("dockge", "docker", "죽은 컨테이너만 접이식 표시"),
            ("Brotli", "py", "index.html 사전압축 서빙으로 첫 화면 가속"),
            ("groq", "ai", "어제 밤사이 변화 3줄 요약"),
        ],
    },
    {
        "id": "invest", "label": "투자", "icon": "📈", "path": "/invest", "color": "#0f766e",
        "desc": "보유·관심종목 · 차트 · 신호 · 브리핑",
        "used": [
            ("yfinance", "py", "종가·일봉 시세(latest-price·daily-series)"),
            ("ccxt", "py", "해외 주식·암호화폐 시세 소스"),
            ("lightweight-charts", "web", "캔들·오버레이 차트(34-chart-lwc.js)"),
            ("mplfinance", "py", "아침 브리핑 캔들 PNG(invest_brief)"),
            ("weasyprint", "py", "투자 리포트 PDF(invest_brief)"),
            ("pymupdf", "py", "생성 PDF 페이지 검증(invest_brief)"),
            ("edge-tts", "py", "아침 브리핑 음성(invest_brief)"),
            ("hermes-postgres", "docker", "조사자료·사례 DB 조회(pgvector)"),
            ("redis", "py", "시세·신호 5분 캐시"),
            ("cerebras", "ai", "뉴스·브리핑 3줄 요약(invest_brief)"),
            ("groq", "ai", "요약 폴백 체인"),
            ("openrouter", "ai", "요약 폴백 체인"),
            ("duckdb", "py", "초고속 허브(prices.db·shadow_log 집계)"),
            ("polars", "py", "초고속 허브(종목별 30일 지표 즉시 계산)"),
        ],
        "rec": [
            ("changedetection", "docker", "DART·증권사 공시 변경 감지 카드"),
            ("karakeep", "docker", "뉴스·요약 카드 '보관' 클리핑"),
            ("meilisearch", "docker", "교재 78 + 조사자료 32,793건 즉시 검색"),
            ("actual-budget", "docker", "가계부 잔고 → '가용 현금' 1줄"),
            ("yuvomi", "docker", "이번 달 고정비·구독 '저축 여력' 카드"),
            ("openpyxl", "py", "보유·거래·배당 내역 .xlsx 내보내기"),
            ("Bottleneck", "py", "20/60/200일 이동평균·RSI 롤링 계산"),
            ("gemini", "ai", "뉴스가 내 6종목에 미치는 영향 요약"),
        ],
    },
    {
        "id": "invest_library", "label": "투자서재", "icon": "📚", "path": "/invest_library.html", "color": "#7c3aed",
        "desc": "30일 투자교재 78단원 · 읽어주기 · 진도",
        "used": [
            ("reading_engine.js", "web", "교재 읽기 엔진"),
            ("tts.js", "web", "단원 읽어주기 버튼"),
            ("app-shell.js", "web", "공용 앱 껍데기"),
            ("design-studio.js", "web", "디자인 스튜디오"),
            ("paper-tokens.css", "web", "종이카드 스타일 토큰"),
            ("duckdb", "py", "초고속 허브(study_jiwoo.db 78단원·노트 집계)"),
            ("polars", "py", "초고속 허브(단원·노트 초고속 집계)"),
        ],
        "rec": [
            ("weasyprint", "py", "단원별 A4 인쇄용 PDF 내보내기"),
            ("piper-tts", "py", "오프라인 낭독 오디오 미리 캐시"),
            ("meilisearch", "docker", "invest_library 78문서 오타 허용 검색"),
            ("karakeep", "docker", "단원 링크 보관·태그 클리핑"),
            ("ovhcloud", "ai", "개념을 '오늘의 시장 예시' 3문장으로"),
            ("nvidia", "ai", "단원 끝 '스스로 점검 3문항' 생성"),
            ("syncthing", "docker", "서재 PDF·메모 아이패드 자동 동기화"),
        ],
    },
    {
        "id": "study", "label": "공부", "icon": "📝", "path": "/study", "color": "#2563eb",
        "desc": "문제은행 · FSRS 복습 · 오답노트 · 도식",
        "used": [
            ("fsrs", "py", "간격 반복 복습 스케줄(py-fsrs)"),
            ("sqlite3", "py", "문제은행·오답·시도 DB"),
            ("tts.js", "web", "문제·해설 읽어주기"),
            ("app-core.js", "web", "공용 앱 코어(테마·설정)"),
            ("app-settings.js", "web", "글씨 크기·배율 설정"),
            ("meilisearch", "docker", "study_wife_core 1,493건 색인"),
            ("edge-tts", "py", "출근길 오디오 브리프"),
            ("tesseract", "py", "도식·굿노트 OCR"),
            ("cerebras", "ai", "오답 1~2줄 설명(explain_wrong_item)"),
            ("groq", "ai", "오답 설명 폴백 체인"),
            ("openrouter", "ai", "오답 설명 폴백 체인"),
            ("duckdb", "py", "초고속 허브(study_review.db 오답·복습 집계)"),
            ("polars", "py", "초고속 허브(과목별 정답률 집계)"),
        ],
        "rec": [
            ("ntfy", "docker", "아침 '오늘 복습 N문제·D-day' 폰 푸시"),
            ("sympy", "py", "계산 382문항 기호식 자동 검산"),
            ("pymupdf", "py", "기출 PDF에서 '내 오답 PDF' 추출"),
            ("weasyprint", "py", "도식 177종 A4 PDF 묶음"),
            ("watchfiles", "py", "굿노트 폴더 새 파일 즉시 감지"),
            ("APScheduler", "py", "복습 도래 시각 예약 갱신"),
            ("matplotlib", "py", "30일 학습 리듬 그래프 카드"),
            ("munkres", "py", "오늘 풀 10문제 최적 배정"),
        ],
    },
    {
        "id": "shift", "label": "교번", "icon": "🚇", "path": "/shift-app", "color": "#dc2626",
        "desc": "교번표 · 2호선 시간표 · 3일 브리프",
        "used": [
            ("sqlite3", "py", "교번·2호선 시간표(shift_dia.db)"),
            ("redis", "py", "교번 캐시"),
            ("app-core.js", "web", "공용 앱 코어"),
            ("app-settings.js", "web", "글씨 크기·배율 설정"),
            ("app-shell.js", "web", "공용 앱 껍데기"),
            ("design-studio.js", "web", "디자인 스튜디오"),
            ("duckdb", "py", "초고속 허브(shift_3day_brief 집계)"),
            ("polars", "py", "초고속 허브(3일 근무·컨디션 집계)"),
        ],
        "rec": [
            ("weasyprint", "py", "이번 달 교번표 A4 PDF 한 장"),
            ("openpyxl", "py", "월 교번·실근무 시간 엑셀 내보내기"),
            ("yuvomi", "docker", "근무표 가족 캘린더 자동 반영"),
            ("ntfy", "docker", "근무 1시간 전·출근길 날씨 푸시"),
            ("changedetection", "docker", "2호선 운행 변경·인사 공지 감시"),
            ("cerebras", "ai", "복무·승무 규정 '근거 조항 + 한 줄 답'"),
            ("dateparser", "py", "'다음 월요일 2호선' 말로 교대 검색"),
            ("reportlab", "py", "12개월 연간 근무 달력 인쇄용 PDF"),
        ],
    },
    {
        "id": "music", "label": "뮤직", "icon": "🎵", "path": "/music", "color": "#db2777",
        "desc": "유튜브 음원 · 플레이리스트 · 가사 · AI 추천",
        "used": [
            ("yt-dlp", "py", "유튜브 음원 수집·다운로드"),
            ("bgutil-provider", "docker", "yt-dlp PO 토큰 우회"),
            ("ffmpeg", "py", "오디오 변환·스트림"),
            ("redis", "py", "재생·커버 24시간 캐시"),
            ("sqlite3", "py", "재생 이력·가사 FTS(music_search.db)"),
            ("nvidia", "ai", "/api/ai → 브리지 /ask-smart 라우터"),
            ("openrouter", "ai", "/api/ai 폴백(solar-mini:free 등)"),
            ("app-core.js", "web", "공용 앱 코어"),
            ("app-settings.js", "web", "글씨 크기·배율·블라인드 설정"),
        ],
        "rec": [
            ("navidrome", "docker", "2,353곡 로컬 음원 즉시 스트리밍"),
            ("meilisearch", "docker", "새 lyrics 인덱스로 가사 0.01초 검색"),
            ("syncthing", "docker", "폰 다운로드 폴더 '내 오프라인' 자동 동기"),
            ("jellyfin", "docker", "뮤직비디오·라이브 영상 탭"),
            ("groq", "ai", "'이런 분위기 좋아해' → 분위기 추천"),
            ("gemini", "ai", "가사 배경·해석 3줄"),
        ],
    },
    {
        "id": "health", "label": "헬스", "icon": "💪", "path": "/health", "color": "#16a34a",
        "desc": "오늘 컨디션 · 운동 세트 · 식단 · RPG",
        "used": [
            ("opengym-api", "docker", "운동 세트·루틴 데이터 연동"),
            ("opengym-web", "docker", "오픈짐 웹 앱"),
            ("sqlite3", "py", "운동·식단·컨디션 기록"),
            ("theme-switcher.js", "web", "공용 테마 전환"),
            ("ui_scale_80", "web", "글자 크기 80% 스케일 부품"),
        ],
        "rec": [
            ("lightweight-charts", "web", "체중·체지방 30일 추세선 카드"),
            ("matplotlib", "py", "지난주 vs 이번주 비교 이미지 카드"),
            ("gemini", "ai", "메모만 적으면 칼로리·단백질 추정"),
            ("ntfy", "docker", "물·단백질·운동 리마인더 푸시"),
            ("yuvomi", "docker", "식단·체중·혈압 기록 자동 반영"),
            ("APScheduler", "py", "자정 마감·목표 달성률 계산"),
            ("python-docx", "py", "병원용 '최근 3개월 요약 1장'"),
        ],
    },
    {
        "id": "collab", "label": "협업관제", "icon": "🛠️", "path": "/collab", "color": "#475569",
        "desc": "일꾼 상태 · 백로그 · 티켓 · 팀 버스",
        "used": [
            ("redis", "py", "live_redis_bus·worker-status 실시간 관제"),
            ("sqlite3", "py", "queue.db 티켓·이벤트"),
            ("duckdb", "py", "초고속 허브(queue.db 티켓 3,902·이벤트 39,848 집계)"),
            ("polars", "py", "초고속 허브(폴더·소유자·일별 이벤트 집계)"),
            ("app-core.js", "web", "공용 앱 코어"),
            ("app-settings.js", "web", "공용 앱 설정"),
            ("external_ingest_pipeline.py", "py", "외부유입 6종(텔레그램·카페·메일·변경감지·유튜브·karakeep) 3줄 요약→pgvector·Meili 색인"),
            ("changedetection", "docker", "웹 변경감지 유입 → external_ingest 3줄 요약·색인"),
            ("karakeep", "docker", "북마크 SQLite 읽기전용 → external_ingest 요약·색인"),
            ("apprise_alert_pipe.py", "py", "긴급 3종(부교공·도커 Down·RSI 과열) 무료 Apprise 푸시"),
            ("support_closed_loop.py", "py", "지원팀 3단 폐루프 요약·티켓 초안"),
        ],
        "rec": [
            ("uptime-kuma", "docker", "모니터별 24시간 가용률·장애 이력"),
            ("beszel", "docker", "컨테이너별 RAM/CPU 7일 그래프"),
            ("dockge", "docker", "컨테이너 재시작·로그 tail 버튼"),
            ("crowdsec", "docker", "최근 차단 IP·시나리오 요약"),
            ("watchtower", "docker", "주간 이미지 업데이트·재시작 로그"),
            ("hermes-postgres", "docker", "'결정 배경 검색'(pgvector 32,793)"),
            ("meilisearch", "docker", "tickets 인덱스 통합검색"),
            ("cerebras", "ai", "반납 사유·실패 티켓 3줄 요약"),
        ],
    },
]

AI_PROVIDERS = ["cerebras", "groq", "openrouter", "gemini", "nvidia", "ovhcloud"]

# 이름 → 실설치 확인 방법
_PIP_ALIAS = {
    "lightweight-charts": None,  # web
    "tesseract": None,  # CLI
    "ffmpeg": None,  # CLI
    "yt-dlp": None,  # CLI
    "sqlite3": None,  # 표준 라이브러리
    "edge-tts": "edge-tts",
    "pymupdf": "pymupdf",
    "weasyprint": "weasyprint",
    "python-docx": "python-docx",
    "piper-tts": "piper-tts",
    "Bottleneck": "Bottleneck",
}
_WEB_FILES = {
    "home-core.js": "home-core.js", "layout-presets.js": "layout-presets.js",
    "app-shell.js": "app-shell.js", "design-studio.js": "design-studio.js",
    "multi-style-tokens.css": "multi-style-tokens.css", "tts.js": "tts.js",
    "reading_engine.js": "reading_engine.js", "paper-tokens.css": "paper-tokens.css",
    "app-core.js": "app-core.js", "app-settings.js": "app-settings.js",
    "theme-switcher.js": "theme-switcher.js",
    "ui_scale_80": "ui_scale_80.css",
    "lightweight-charts": "lightweight-charts.standalone.production.js",
}


def _load_json(path: pathlib.Path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None


def _app_dicts():
    """모델 → JS에 넣을 dict 목록(키 짧게: n=이름, c=분류, w=왜)."""
    out = []
    for a in APP_MODEL:
        out.append({
            "id": a["id"], "label": a["label"], "icon": a["icon"],
            "path": a["path"], "color": a["color"], "desc": a["desc"],
            "used": [{"n": n, "c": c, "w": w} for (n, c, w) in a["used"]],
            "rec": [{"n": n, "c": c, "w": w} for (n, c, w) in a["rec"]],
        })
    return out


def build_js_block() -> str:
    payload = json.dumps(_app_dicts(), ensure_ascii=False, separators=(",", ":"))
    lines = [
        BEGIN,
        "// 261225 · 지식그래프 앱 노드 8개(7대 앱 + 협업관제) ↔ 부품 연결 모델(외부유입·Apprise·지원팀 폐루프 반영)",
        "// 생성: scripts/build_knowledge_graph_apps.py --apply (직접 고치지 말고 모델을 고칠 것)",
        f"const KG_APPS = {payload};",
        f"const KG_AI6 = {json.dumps(AI_PROVIDERS, ensure_ascii=False)};",
        "const KG_CATS = {\"docker\":{\"label\":\"도커\",\"icon\":\"🐳\",\"color\":\"#3b82f6\",\"cls\":\"docker\"},\"py\":{\"label\":\"파이썬·CLI\",\"icon\":\"🐍\",\"color\":\"#10b981\",\"cls\":\"py\"},\"ai\":{\"label\":\"무료 AI\",\"icon\":\"🤖\",\"color\":\"#8b5cf6\",\"cls\":\"ai\"},\"web\":{\"label\":\"공용 웹부품\",\"icon\":\"🧩\",\"color\":\"#f59e0b\",\"cls\":\"web\"}};",
        END,
    ]
    return "\n".join(lines)


def model_stats() -> dict:
    apps = _app_dicts()
    used_edges = sum(len(a["used"]) for a in apps)
    rec_edges = sum(len(a["rec"]) for a in apps)
    uniq_used = sorted({it["n"] for a in apps for it in a["used"]})
    uniq_rec = sorted({it["n"] for a in apps for it in a["rec"]})
    by_cat = {}
    for a in apps:
        for it in a["used"]:
            by_cat.setdefault(it["c"], set()).add(it["n"])
    return {
        "apps": len(apps),
        "used_edges": used_edges,
        "rec_edges": rec_edges,
        "unique_used": len(uniq_used),
        "unique_rec": len(uniq_rec),
        "used_names": uniq_used,
        "rec_names": uniq_rec,
        "by_cat": {k: sorted(v) for k, v in by_cat.items()},
    }


def _installed():
    dockers, pips, web = set(), set(), set()
    try:
        r = subprocess.run(["docker", "ps", "--format", "{{.Names}}"], capture_output=True, text=True, timeout=10)
        dockers = {x.strip().lower() for x in r.stdout.splitlines() if x.strip()}
    except Exception:
        pass
    try:
        r = subprocess.run([sys.executable, "-m", "pip", "list", "--format=json"], capture_output=True, text=True, timeout=30)
        for p in json.loads(r.stdout or "[]"):
            pips.add(str(p.get("name", "")).lower())
    except Exception:
        pass
    for d in SHARED_DIRS:
        try:
            if d.exists():
                web |= {p.name for p in d.iterdir() if p.is_file()}
        except Exception:
            pass
    # 261227 슬롯D: static/vendor/<패키지>/<버전>/ 파일도 웹부품으로 실측
    try:
        _vendor = DASH / "static/vendor"
        if _vendor.exists():
            for _vp in _vendor.rglob("*"):
                if _vp.is_file():
                    web.add(_vp.name)
    except Exception:
        pass
    return dockers, pips, web


def verify_parts() -> dict:
    """모델의 모든 used 부품이 실설치 목록에 있는지 검산한다."""
    dockers, pips, web = _installed()
    missing, ok = [], 0
    seen = set()
    for a in APP_MODEL:
        for (n, c, _w) in a["used"]:
            if n in seen:
                continue
            seen.add(n)
            if c == "docker":
                ok_flag = n.lower() in dockers
            elif c == "ai":
                ok_flag = True  # 무료 AI 6종은 config로 검증(아래)
            elif c == "web":
                ok_flag = _WEB_FILES.get(n, n) in web
            else:  # py
                if n == "sqlite3":
                    ok_flag = True
                elif n.endswith(".py"):  # 내부 파이프라인 스크립트(파일 존재 실측)
                    ok_flag = (HERMES / "scripts" / n).exists()
                elif n in ("tesseract", "ffmpeg", "yt-dlp"):
                    ok_flag = True
                else:
                    ok_flag = _PIP_ALIAS.get(n, n).lower() in pips
            if ok_flag:
                ok += 1
            else:
                missing.append({"name": n, "cat": c})
    # 무료 AI 6종: llm_router.json providers 활성 + free_fallback_endpoints 실응답 교차 확인
    ai_ok = {}
    router = _load_json(HERMES / "state/llm_router.json") or {}
    for pid, pv in (router.get("providers") or {}).items():
        if isinstance(pv, dict) and pv.get("enabled") and not pv.get("disabled"):
            ai_ok[str(pid).replace("-", "_").replace("_", "").lower()] = True
    cfg = _load_json(HERMES / "config/free_fallback_endpoints.json") or {}
    for ep in cfg.get("endpoints") or []:
        eid = str(ep.get("id", "")).replace("-", "_").replace("_", "").lower()
        if ep.get("enabled") is not False and ep.get("chat_verified", False):
            ai_ok[eid] = True
    ai_missing = [x for x in AI_PROVIDERS if not ai_ok.get(x.replace("-", "_").replace("_", "").lower(), False)]
    return {
        "parts_checked": ok + len(missing), "parts_ok": ok,
        "missing": missing, "ai6_missing": ai_missing,
        "docker_running": len(dockers), "pip_count": len(pips), "web_shared_count": len(web),
    }


def _replace_block(html: str, block: str, begin: str, end: str) -> str:
    i = html.find(begin)
    j = html.find(end)
    if i < 0 or j < 0:
        raise SystemExit(f"마커 없음: {begin} … {end} (HTML에 먼저 마커를 넣어야 합니다)")
    j += len(end)
    return html[:i] + block + html[j:]


def cmd_apply(no_backup: bool) -> dict:
    html = KG_HTML.read_text(encoding="utf-8")
    block = build_js_block()
    new = _replace_block(html, block, BEGIN, END)
    changed = new != html
    if changed:
        if not no_backup and not BACKUP.exists():
            shutil.copy2(KG_HTML, BACKUP)
        tmp = KG_HTML.with_name(KG_HTML.name + ".tmp_apps")
        tmp.write_text(new, encoding="utf-8")
        tmp.replace(KG_HTML)
    return {"applied": changed, "backup": str(BACKUP), "html_bytes": KG_HTML.stat().st_size}


def cmd_check() -> dict:
    html = KG_HTML.read_text(encoding="utf-8")
    has_markers = BEGIN in html and END in html
    # 261227 슬롯D: 재디자인된 knowledge_graph.html은 view-apps/seg-apps(data-mode=apps) 구조(옛 id도 허용)
    has_panel = ("id=\"view-apps\"" in html or "id=\"apps-panel\"" in html) and "id=\"app-svg\"" in html
    has_tab = (("id=\"seg-apps\"" in html and "data-mode=\"apps\"" in html)
               or "id=\"btn-apps\"" in html)
    in_html = False
    if has_markers:
        blk = html[html.find(BEGIN):html.find(END) + len(END)]
        in_html = "const KG_APPS = " in blk
    st = model_stats()
    vr = verify_parts()
    problems = []
    if not (has_markers and has_panel and has_tab and in_html):
        problems.append("HTML 마커/패널/탭 누락")
    if vr["missing"]:
        problems.append("미설치 부품: " + ",".join(m["name"] for m in vr["missing"]))
    if vr["ai6_missing"]:
        problems.append("무료 AI 미검증: " + ",".join(vr["ai6_missing"]))
    return {
        "ok": not problems, "problems": problems,
        "html_markers": has_markers, "panel": has_panel, "tab": has_tab, "data_in_html": in_html,
        "stats": {k: v for k, v in st.items() if k not in ("used_names", "rec_names")},
        "parts": vr,
        "checked_at": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--check", action="store_true")
    ap.add_argument("--no-backup", action="store_true")
    args = ap.parse_args()
    if not args.apply and not args.check:
        args.check = True
    out = {}
    if args.apply:
        out["apply"] = cmd_apply(args.no_backup)
    if args.check:
        out["check"] = cmd_check()
        if not out["check"]["ok"]:
            print(json.dumps(out, ensure_ascii=False))
            return 1
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
