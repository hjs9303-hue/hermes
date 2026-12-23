#!/usr/bin/env python3
"""topic_cards_sync.py — 주제별 10줄 요약 카드 7종 갱신 (261216-92 흡수분).

meili_sync.py 에서 함께 호출되며 새 타이머를 추가하지 않는다.
비밀 파일이나 토큰 값은 절대 읽거나 쓰지 않는다.
"""
import json
import os
import re
import subprocess
from datetime import datetime, timezone, timedelta
from pathlib import Path

KST = timezone(timedelta(hours=9))
HERMES_HOME = Path(os.environ.get("HERMES_HOME") or "/home/fred9303/.hermes")
QUEUE_ROOT = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
STATE_DIR = HERMES_HOME / "state" / "topic_cards"
NAS_DIR = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/주제별_요약카드")


def _count_md(folder: str) -> int:
    d = QUEUE_ROOT / folder
    if not d.exists():
        return 0
    return sum(1 for _ in d.rglob("*.md"))


def _recent_titles(folder: str, keywords: tuple[str, ...], limit: int = 2) -> list[str]:
    d = QUEUE_ROOT / folder
    if not d.exists():
        return []
    files = sorted(d.rglob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
    hits = []
    for p in files[:250]:
        name = p.stem
        if any(k in name for k in keywords):
            hits.append(re.sub(r"^auto_", "", name)[:55])
            if len(hits) >= limit:
                break
    return hits


def _svc_active(unit: str) -> str:
    try:
        r = subprocess.run(
            ["systemctl", "--user", "is-active", unit],
            capture_output=True, text=True, timeout=3, check=False,
        )
        return (r.stdout or "").strip() or "unknown"
    except Exception:
        return "unknown"


def _timer_count() -> int:
    try:
        r = subprocess.run(
            ["systemctl", "--user", "list-units", "--type=timer", "--all", "--no-pager"],
            capture_output=True, text=True, timeout=4, check=False,
        )
        return sum(1 for ln in (r.stdout or "").splitlines() if ".timer" in ln)
    except Exception:
        return 0


def build_cards() -> dict[str, dict]:
    now = datetime.now(KST).strftime("%Y-%m-%d %H:%M KST")
    q_wait = _count_md("대기")
    q_prog = _count_md("진행중")
    q_hold = _count_md("보류")
    q_done = _count_md("완료")
    web_st = _svc_active("hermes-dashboard-web")
    timers = _timer_count()

    specs = [
        {
            "slug": "01_공부앱",
            "title": "공부앱 (기본서 1~7권·610제·진행률)",
            "keywords": ["공부앱", "기본서", "610제", "진행률", "기계일반", "관계법령", "운전직", "study"],
            "status": f"대시보드({web_st}) 내 /study 서비스 중, 산출물·단원 학습 데이터 연동",
            "canonical": "/home/fred9303/.hermes/services/runtime/dashboard/study.html, /mnt/nas_10tb/hermes/04_에이전트_협업/02_산출물_공부자료/",
            "decisions": ", ".join(_recent_titles("완료", ("공부", "610", "기계", "법령", "study"))) or "기본서·관계법령 해설 및 QA 오류 수정 완료",
            "open_work": ", ".join(_recent_titles("대기", ("공부", "610", "study"))) or "대기 없음",
            "caution": "정답·해설 수정 시 610제 문항수 일치와 오답노트 선지 렌더링 회귀 확인 필요",
        },
        {
            "slug": "02_음악앱",
            "title": "음악앱",
            "keywords": ["음악앱", "뮤직앱", "가사", "싱크", "재생", "플레이어", "music"],
            "status": f"대시보드({web_st}) 내 /music-app 서비스 중",
            "canonical": "/home/fred9303/.hermes/services/runtime/dashboard/music_src/, template.html",
            "decisions": ", ".join(_recent_titles("완료", ("뮤직", "음악", "가사", "music"))) or "가사 배경·싱크·77곡 메타데이터 보완 완료",
            "open_work": ", ".join(_recent_titles("대기", ("뮤직", "음악", "music"))) or "대기 없음",
            "caution": "template.html 은 뒤쪽 CSS 규칙이 덮어쓰므로 수정 시 파일 말단 확정 블록 및 모바일 폭 확인",
        },
        {
            "slug": "03_협업관제화면",
            "title": "협업 관제 화면",
            "keywords": ["협업", "관제", "대시보드", "홈버튼", "collab", "8082"],
            "status": f"hermes-dashboard-web({web_st}, 127.0.0.1:8082/collab) 운영 중",
            "canonical": "/home/fred9303/.hermes/services/runtime/dashboard/collab.html, routes/collab.py, server.py",
            "decisions": ", ".join(_recent_titles("완료", ("협업", "관제", "collab", "대시보드"))) or "지시 과거기록 recall 및 프로젝트 현황 UI 반영",
            "open_work": ", ".join(_recent_titles("대기", ("협업", "관제", "collab"))) or "대기 없음",
            "caution": "화면 코드 수정 후 app_deep_qa.py collab 클릭 검수 및 POST API 경로 GET 오검출 주의",
        },
        {
            "slug": "04_백로그큐_팀구조",
            "title": "백로그 큐와 팀 구조",
            "keywords": ["백로그", "큐", "티켓", "선점", "완료", "총괄팀", "감독관", "queue"],
            "status": f"대기 {q_wait}건 · 진행중 {q_prog}건 · 보류 {q_hold}건 · 완료 {q_done}건",
            "canonical": "/home/fred9303/.hermes/scripts/queue_board.py, queue_board_verify.py, /home/fred9303/.hermes/local_queue/백로그_큐/",
            "decisions": ", ".join(_recent_titles("완료", ("큐", "티켓", "감독관", "문지기"))) or "가짜 완료 차단·안전 관문·선점 과거기록 자동 첨부 적용",
            "open_work": ", ".join(_recent_titles("진행중", ("큐", "색인", "티켓"))) or "진행중 확인",
            "caution": "완료 시 다섯 줄(결과·확인 방법·다시 쓸 것·실패 모양·증거 자리) 누락 금지, core_lock 준수",
        },
        {
            "slug": "05_타이머_유닛",
            "title": "타이머와 유닛",
            "keywords": ["타이머", "유닛", "systemd", "cron", "5분", "meili-sync", "주기"],
            "status": f"사용자 systemd 타이머 총 {timers}개 등록, meili-sync.timer 주기 갱신 중",
            "canonical": "/home/fred9303/.config/systemd/user/, /home/fred9303/.hermes/scripts/meili_sync.py",
            "decisions": ", ".join(_recent_titles("완료", ("타이머", "유닛", "meili", "sync"))) or "change_guard ExecCondition 적용, 새 타이머 남발 금지 원칙",
            "open_work": ", ".join(_recent_titles("대기", ("타이머", "유닛", "sync"))) or "대기 없음",
            "caution": "새 주기 작업 금지 — 색인·요약 카드 갱신은 기존 meili-sync 유닛에 태워 실행",
        },
        {
            "slug": "06_다리토큰_접근경로",
            "title": "다리 토큰·접근 경로",
            "keywords": ["다리", "토큰", "비밀", "접근", "경로", "bridge", "8090", "hermes_secrets"],
            "status": "hermes_secrets.py 단일 입구 정본화 완료(비밀값 본문 노출 금지)",
            "canonical": "/home/fred9303/.hermes/scripts/hermes_secrets.py (정본 로더), 다리 서버 127.0.0.1:8090",
            "decisions": ", ".join(_recent_titles("완료", ("토큰", "비밀", "다리"))) or "사본 토큰 제거 및 bridge_token() 단일 입구 통일 완료",
            "open_work": ", ".join(_recent_titles("대기", ("토큰", "비밀", "다리"))) or "대기 없음",
            "caution": ".env·auth.json·*.key 직접 읽기/출력/로그 노출 절대 금지, 반드시 hermes_secrets 경유",
        },
        {
            "slug": "07_지시원장",
            "title": "지시 원장",
            "keywords": ["지시 원장", "원장", "지시", "ledger", "중복", "회상"],
            "status": "공유 지시원장(add/list/read/state) 및 directive_recall 연동 가동 중",
            "canonical": "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/지시원장/지시원장.py, ledger.jsonl",
            "decisions": ", ".join(_recent_titles("완료", ("원장", "지시"))) or "어느 앱에서 온 지시든 정규화 해시로 중복 병합 적재 완료",
            "open_work": ", ".join(_recent_titles("대기", ("원장", "지시"))) or "대기 없음",
            "caution": "고립 홈 에이전트 실행 시 HERMES_HOME 또는 /home/fred9303/.hermes 경로 폴백 필수",
        },
    ]

    cards = {}
    for sp in specs:
        lines = [
            f"# {sp['title']} (갱신: {now})",
            f"- 지금 상태: {sp['status']}",
            f"- 정본 경로: {sp['canonical']}",
            f"- 최근 결정: {sp['decisions']}",
            f"- 열린 일: {sp['open_work']}",
            f"- 주의점: {sp['caution']}",
            f"- 키워드: {', '.join(sp['keywords'])}",
        ]
        cards[sp["slug"]] = {
            "slug": sp["slug"],
            "title": sp["title"],
            "keywords": sp["keywords"],
            "updated": now,
            "markdown": "\n".join(lines) + "\n",
        }
    return cards


def sync_topic_cards() -> int:
    cards = build_cards()
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    NAS_DIR.mkdir(parents=True, exist_ok=True)
    index_meta = []
    for slug, card in cards.items():
        for d in (STATE_DIR, NAS_DIR):
            p = d / f"{slug}.md"
            tmp = d / f".{slug}.md.tmp"
            tmp.write_text(card["markdown"], encoding="utf-8")
            os.replace(tmp, p)
        index_meta.append({
            "slug": slug,
            "title": card["title"],
            "keywords": card["keywords"],
            "updated": card["updated"],
            "path": str(STATE_DIR / f"{slug}.md"),
            "nas_path": str(NAS_DIR / f"{slug}.md"),
        })
    idx_file = STATE_DIR / "index.json"
    tmp_idx = STATE_DIR / ".index.json.tmp"
    tmp_idx.write_text(json.dumps(index_meta, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp_idx, idx_file)
    return len(cards)


USAGE = "사용법: python3 topic_cards_sync.py  (인자 없음: 주제별 요약카드 동기화 실행)"

if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    # 261220-455: --help·오타 인자에도 동기화가 실제로 돌던 빈틈 차단
    import sys as _sys
    if _sys.argv[1:] in (["-h"], ["--help"]):
        print(USAGE); _sys.exit(0)
    if _sys.argv[1:]:
        print(USAGE, file=_sys.stderr); _sys.exit(2)
    cnt = sync_topic_cards()
    print(f"TOPIC_CARDS_SYNCED={cnt}")
