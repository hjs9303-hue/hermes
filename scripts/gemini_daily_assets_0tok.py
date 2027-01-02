#!/usr/bin/env python3
"""gemini_daily_assets_0tok.py — 매일 4종(돈·혜택, AI 신기술, 시장 변곡점, 하루서재) 풀버전 ASK 자동 업로드 (0토큰).
롤백: GEMINI_DAILY_ASSETS_V1=0
안전 브레이크: 하루 최대 8건(중복 파일 스킵), 민감 개인정보/시크릿/유주사진/교번 실데이터 포함 금지.
"""
from __future__ import annotations
import argparse, datetime as dt, json, os, pathlib, subprocess, sys, tempfile

ENABLED = os.environ.get("GEMINI_DAILY_ASSETS_V1", "1").strip().lower() not in ("0", "false", "off", "no")
STATE_FP = pathlib.Path("/home/fred9303/.hermes/state/gemini_daily_assets_state.json")
DRIVE_BOX = "jiwoo:헤르메스 프로젝트/05_시스템/공동수거함"
MAX_PER_DAY = 8

def build_prompts(today: str):
    return [
        ("01_MONEY_RADAR", f"""[돈·혜택 레이더 풀버전 · {today}]
대상: 부산 거주, 신혼·4살 아이 육아 가정(개인 이름·주소·계좌 정보 없음).
요청:
1) 최근 7일 내 새로 떴거나 마감 임박한 정부·부산시·공공기관 지원금/바우처/무료 체험/퀴즈 이벤트 최소 5건 (공식 출처 URL·예상 금액·마감일·자격 조건)
2) 카드사·통신사·쇼핑몰 무료 포인트/청구할인/혜택 변경 핵심 3건
3) 바로 놓치기 쉬운 함정 조건 1줄씩
결과 파일명: [제미나이]_REPLY_DAILY_MONEY_RADAR_{today.replace('-','')}.md"""),

        ("02_AI_TECH_ABSORB", f"""[해외·유튜브 AI 신기술 흡수 풀버전 · {today}]
요청:
1) 최근 48시간 내 화제가 된 오픈소스·AI 툴·영상/앱 제작법·무료 API 중 홈서버(Intel N100, 리눅스, 0토큰 자동화 중심)에 실제 쓸 만한 알짜 3개
2) 각 항목마다: ① 무엇이 좋아지는지(한 줄) ② 설치 난이도/주의점 ③ 기존 도구 대비 대체/보완 판정(설치·보류·패스) ④ 공식 링크
3) 단순 홍보성/수익 인증 강의·중복 프레임워크는 제외
결과 파일명: [제미나이]_REPLY_DAILY_AI_TECH_{today.replace('-','')}.md"""),

        ("03_MARKET_TURNING", f"""[시장 변곡점 + 낚시 뉴스 판독기 풀버전 · {today}]
제약: 보유 종목·수량·금액 언급 금지. 매수/매도 지시 금지.
요청:
1) 최근 한국/미국 시장 핵심 변동 원인 Top 3를 "진짜 구조 변화" vs "일회성 소음/낚시 뉴스"로 구분
2) 금리·환율·원자재·주요 ETF 자금 흐름 핵심 숫자 표
3) 다음 주 체크할 핵심 지표/발표 일정 3개와 반증 조건("이 숫자가 깨지면 시나리오 무효")
결과 파일명: [제미나이]_REPLY_DAILY_MARKET_{today.replace('-','')}.md"""),

        ("04_BOOK_BRIEF", f"""[하루서재 5분 명저 브리핑 풀버전 · {today}]
요청:
1) 투자·심리·역사·철학·생산성 분야 검증된 명저 1권 선정 (기존 흔한 자기계발 1줄 요약 금지, 날짜={today} 기준 매일 다른 책)
2) 가장 충격적이거나 관점을 뒤집는 핵심 통찰 3가지 (책 원문 개념 기반, 쉬운 비유 포함)
3) 내일 당장 실생활에 써먹을 수 있는 행동 1가지 + 반대 시각/한계 1줄
4) 하루서재 웹앱에 바로 적재 가능한 JSON 요약 블록 1개 포함
결과 파일명: [제미나이]_REPLY_DAILY_BOOK_{today.replace('-','')}.md"""),

        ("05_HEAVY_SCOUT_MEDIA", f"""[대규모 분석·조사 + 이미지·영상 에셋 노가다 전담 · {today}]
역할: N100/Codex/Claude가 직접 하면 토큰·CPU가 녹는 대량 노가다를 클라우드 Gemini가 대신 수행한다.
요청:
1) 대규모 전수 비교조사 1건(당일 주제 자동 순환: 오픈소스/무료API/UI 컴포넌트/정책/공시) — 최소 15개 후보 비교표 + 최종 추천 3개 + 원문 출처 URL
2) 바로 쓸 수 있는 이미지·시안·아이콘 프롬프트 5종 (우리 정본: 애플 화이트+블루 #F5F5F7/#FFFFFF/#0066CC/#1D1D1F, 한글 선명, 군더더기 0)
3) 쇼츠/영상 대본·컷 리스트·B-roll 생성 프롬프트 1세트 (N100 CPU 렌더링 부담 0, 클라우드 생성 즉시 투입 가능 형태)
제약: 민감 개인정보/유주 사진/교번 실데이터/시크릿 포함 금지.
결과 파일명: [제미나이]_REPLY_DAILY_HEAVY_SCOUT_{today.replace('-','')}.md"""),
    ]

def load_state():
    if STATE_FP.exists():
        try: return json.loads(STATE_FP.read_text(encoding="utf-8"))
        except Exception: pass
    return {}

def main():
    if not ENABLED:
        print(json.dumps({"ok": False, "reason": "disabled_by_env"}, ensure_ascii=False))
        return 0
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--date", default="")
    args = ap.parse_args()

    today = args.date or dt.date.today().isoformat()
    ymd = today.replace("-", "")
    st = load_state()
    sent_today = st.get(today, [])
    prompts = build_prompts(today)

    if args.dry_run:
        print(json.dumps({"ok": True, "dry_run": True, "date": today, "max_per_day": MAX_PER_DAY, "already_sent": sent_today, "items": [k for k, _ in prompts]}, ensure_ascii=False, indent=2))
        return 0

    uploaded = []
    with tempfile.TemporaryDirectory(prefix="gem_daily_") as td:
        for key, body in prompts:
            if key in sent_today:
                continue
            if len(sent_today) + len(uploaded) >= MAX_PER_DAY:
                break
            fname = f"[통합]_ASK_DAILY_{key}_{ymd}.md"
            fp = pathlib.Path(td) / fname
            fp.write_text(body, encoding="utf-8")
            r = subprocess.run(["rclone", "copyto", str(fp), f"{DRIVE_BOX}/{fname}"], capture_output=True, text=True, timeout=40)
            if r.returncode == 0:
                uploaded.append(fname)
                sent_today.append(key)
            else:
                print(f"[err] {fname}: {r.stderr[:160]}", file=sys.stderr)

    st[today] = sent_today
    STATE_FP.parent.mkdir(parents=True, exist_ok=True)
    STATE_FP.write_text(json.dumps(st, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({"ok": True, "date": today, "uploaded": uploaded, "sent_today_count": len(sent_today), "max_per_day": MAX_PER_DAY}, ensure_ascii=False, indent=2))
    return 0

if __name__ == "__main__":
    raise SystemExit(main())
