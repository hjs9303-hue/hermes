#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""invest_1min_brief.py — 6종목 1분 브리프 생성 (LLM 호출 0).

매일 22:30(미국장 개장 전) / 08:30(아침 브리핑 전)에 돌려, 딱 1분에 읽히는
6종목 신호·핵심 가격대·주의 뉴스 3줄 요약을 만든다.

입력
  · 차분 라이브 레이더 상태  ~/.hermes/runtime/state/chabun_radar_last.json
      (가격·RSI·EMA·볼밴·거래량비·주간추세·신호·1년 백테스트)
  · 백테스트 엔진 결과        위 파일의 backtest_1y (unified_engine quick_chabun_backtest 산출)
  · 최신 리서치               /mnt/nas_10tb/hermes/02_투자_자산/리서치/*.md
      (뮤즈_6종목_주말다음주_체크포인트.md · 뮤즈_실전매매_통합체크리스트.md 에서 지지·저항·리스크)
  · 요일 검증                 ~/.hermes/scripts/weekday_check.py (리서치 폴더 최근 문서)

출력
  · /mnt/nas_10tb/hermes/02_투자_자산/브리프/{YYYY-MM-DD}_{slot}.md   (slot=장전|아침)
  · 같은 폴더 latest.md / latest.json
  · 8082 브리핑 API가 읽는 위치: 04_에이전트_협업/03_보고서_리서치/브리핑/{YYYY-MM-DD}_투자1분브리프.txt
  · POST /events (source=hermes, status=done)

사용
  python3 ~/.hermes/scripts/invest_1min_brief.py            # 시각으로 슬롯 자동 판단
  python3 ~/.hermes/scripts/invest_1min_brief.py --slot 장전
  python3 ~/.hermes/scripts/invest_1min_brief.py --dry-run   # 파일 안 쓰고 화면만
  python3 ~/.hermes/scripts/invest_1min_brief.py --print     # 생성문 그대로 출력
"""
# 261227-P1-COREKIT-5HELPERS-ATOMIC30: 공용 원자적 쓰기 헬퍼(core_kit atomic_write_text/bytes) · 1초 롤백 ATOMIC_WRITE_V1=0
import os as _aw_os, sys as _aw_sys
_aw_root = _aw_os.path.dirname(_aw_os.path.abspath(__file__))
for _aw_i in range(5):
    if _aw_os.path.isdir(_aw_os.path.join(_aw_root, "zr_modules")):
        break
    _aw_root = _aw_os.path.dirname(_aw_root)
if _aw_root not in _aw_sys.path:
    _aw_sys.path.append(_aw_root)
try:
    from zr_modules.core_kit import atomic_write_text as _atomic_write_text, atomic_write_bytes as _atomic_write_bytes
except Exception:
    def _atomic_write_text(path, text, encoding="utf-8", **kw):
        with open(path, "w", encoding=encoding) as _f:
            _f.write(text)
    def _atomic_write_bytes(path, data, **kw):
        with open(path, "wb") as _f:
            _f.write(data)
import argparse
import json
import os
import re
import subprocess
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

try:  # 261227 INVEST_DECIMAL_GUARD_V1 — 평균 수치 Decimal 가드레일(없어도 기존 round 로 돈다)
    import quant_zero_math as _qzm
except Exception:  # pragma: no cover
    _qzm = None

KST = ZoneInfo("Asia/Seoul")
HOME = Path.home()
RADAR_STATE = HOME / ".hermes/runtime/state/chabun_radar_last.json"
NAS = Path("/mnt/nas_10tb/hermes")
INVEST = NAS / "02_투자_자산"
RESEARCH = INVEST / "리서치"
BRIEF_DIR = INVEST / "브리프"
BRIEFING_MAILBOX = NAS / "04_에이전트_협업/03_보고서_리서치/브리핑"
WEEKDAY_CHECK = HOME / ".hermes/scripts/weekday_check.py"

CHECKPOINT_DOC = RESEARCH / "뮤즈_6종목_주말다음주_체크포인트.md"
CHECKLIST_DOC = RESEARCH / "뮤즈_실전매매_통합체크리스트.md"
MACRO_DOC = RESEARCH / "2026-12_매크로일정_6종목체크리스트.md"

# (심볼, 표시이름, 통화, 리서치 문서에서 찾을 키워드)
TICKERS = [
    ("NVDA", "엔비디아", "달러", "NVDA"),
    ("TSLA", "테슬라", "달러", "TSLA"),
    ("GOOGL", "구글", "달러", "GOOGL"),
    ("BTC-USD", "비트코인", "달러", "BTC"),
    ("005380.KS", "현대차", "원", "현대차"),
    ("005930.KS", "삼성전자", "원", "삼성전자"),
]

RISK_TAG = {"NVDA": "수출통제 벌금 규모 공시", "TSLA": "EU FSD 승인 투표",
            "GOOGL": "AI capex·검색 광고 전환", "BTC-USD": "양자암호 공포 재점화",
            "005380.KS": "관세·금리 부담", "005930.KS": "메모리 피크아웃 우려"}


def now_kst():
    return datetime.now(KST)


def say(msg=""):
    print(msg, flush=True)


def money(v, cur):
    if v is None:
        return "—"
    try:
        f = float(v)
    except (TypeError, ValueError):
        return "—"
    if cur == "원":
        return f"{f:,.0f}원"
    return f"{f:,.2f}달러" if f < 10000 else f"{f:,.0f}달러"


# ---------- 입력 1: 레이더 ----------
def load_radar():
    try:
        raw = json.loads(RADAR_STATE.read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return {"ts": None, "by_sym": {}, "error": str(exc)[:120]}
    by_sym = {}
    for r in raw.get("results") or []:
        if isinstance(r, dict) and r.get("sym"):
            by_sym[r["sym"]] = r
    return {"ts": raw.get("ts"), "by_sym": by_sym, "error": None}


# ---------- 입력 2: 리서치 ----------
def sections(text):
    """'### NVDA (엔비디아)' 같은 3단 제목으로 문서를 쪼갠다."""
    out, cur, buf = {}, None, []
    for line in text.splitlines():
        m = re.match(r"^###\s+(.+)$", line)
        if m:
            if cur:
                out[cur] = "\n".join(buf)
            cur, buf = m.group(1), []
        elif re.match(r"^##\s+", line):
            if cur:
                out[cur] = "\n".join(buf)
            cur, buf = None, []
        elif cur:
            buf.append(line)
    if cur:
        out[cur] = "\n".join(buf)
    return out


def clean(s, limit=46, cut_paren=True):
    """마크다운 기호를 걷어내고 한 줄로. 지지·저항 값은 괄호 설명을 자른다."""
    s = re.sub(r"\*\*", "", s)
    s = re.sub(r"\s+", " ", s).strip(" -·")
    if cut_paren:
        s = s.split("(")[0].strip()
    if len(s) > limit:
        s = s[:limit].rstrip(" ,·→") + "…"
    return s


def research_levels():
    """{키워드: {'지지':…, '저항':…, '리스크':…}} — 체크포인트 → 체크리스트 순으로 채운다."""
    got = {}
    for doc in (CHECKPOINT_DOC, CHECKLIST_DOC):
        if not doc.is_file():
            continue
        try:
            text = doc.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        for title, body in sections(text).items():
            key = None
            for _, _, _, kw in TICKERS:
                if kw.lower() in title.lower():
                    key = kw
                    break
            if not key:
                continue
            d = got.setdefault(key, {})
            for line in body.splitlines():
                if "지지" in line and "저항" in line:
                    # 표 형태: | 삼성전자 | … | 177,000·179,900원 | 180,000·186,200원 |
                    cells = [c.strip() for c in line.strip().strip("|").split("|")]
                    if len(cells) >= 5:
                        d.setdefault("지지", clean(cells[-2], 30))
                        d.setdefault("저항", clean(cells[-1], 30))
                m = re.match(r"^\s*-\s*지지[:：]\s*(.+)$", line)
                if m:
                    rest = m.group(1)
                    if "저항" in rest:          # 한 줄에 지지·저항이 같이 적힌 경우
                        a, b = rest.split("저항", 1)
                        d.setdefault("지지", clean(a))
                        d.setdefault("저항", clean(b.lstrip(":： ")))
                    else:
                        d.setdefault("지지", clean(rest))
                m = re.match(r"^\s*-\s*저항[:：]\s*(.+)$", line)
                if m and "저항" not in d:
                    d["저항"] = clean(m.group(1))
                m = re.search(r"지지\s*([0-9][0-9,\.]*(?:\s*[·~]\s*[0-9][0-9,\.]*)*\s*(?:원|달러)?)", line)
                if m and "지지" not in d:
                    d["지지"] = clean(m.group(1), 26, cut_paren=False)
            # 리스크 1줄
            if "리스크" not in d:
                m = re.search(r"\*\*\(3\) 리스크 1줄\*\*\s*\n-\s*(.+)", body)
                if not m:
                    m = re.search(r"\*\*리스크[:：]?\*\*\s*(.+)", body)
                if m:
                    d["리스크"] = clean(m.group(1), 90, cut_paren=False)
    return got


def next_schedule():
    """체크포인트 '다음주 이후 달력' 표에서 오늘 이후 첫 일정 1건."""
    if not CHECKPOINT_DOC.is_file():
        return ""
    try:
        text = CHECKPOINT_DOC.read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""
    today = now_kst().date()
    year = today.year
    best = None
    for line in text.splitlines():
        m = re.match(r"^\|\s*(\d{1,2})/(\d{1,2})\(([월화수목금토일])\)\s*\|(.+?)\|", line)
        if not m:
            continue
        mo, da = int(m.group(1)), int(m.group(2))
        try:
            d = datetime(year, mo, da).date()
        except ValueError:
            continue
        if d < today:
            d = d.replace(year=year + 1)
        if best is None or d < best[0]:
            cell = re.sub(r"[*_`]", "", m.group(4)).strip()
            cell = cell.split("—")[0].strip(" +·")
            best = (d, f"{d.month}/{d.day}({'월화수목금토일'[d.weekday()]}) {cell[:44]}")
    return best[1] if best else ""


def weekday_gate():
    """리서치 최근 문서의 요일 표기 오류 수 — 브리프에 경고 한 줄."""
    if not WEEKDAY_CHECK.is_file():
        return None
    try:
        r = subprocess.run([sys.executable, str(WEEKDAY_CHECK), "--quiet", "--recent", "3", str(RESEARCH)],
                           capture_output=True, text=True, timeout=90)
    except Exception:  # noqa: BLE001
        return None
    m = re.search(r"파일 (\d+)개 / (\d+)곳", r.stdout or "")
    return (int(m.group(1)), int(m.group(2))) if m else (0, 0)



# ---------- 입력 3: 4대 텔레그램 채널 24시간 핵심 3줄 ----------
def channel_3lines(hours=24, limit=3):
    env_path = HOME / ".hermes/runtime/config/db5434.env"
    if not env_path.is_file():
        return []
    db_env = {}
    for eline in env_path.read_text(encoding="utf-8", errors="ignore").splitlines():
        eline = eline.strip()
        if eline and not eline.startswith("#") and "=" in eline:
            k, v = eline.split("=", 1)
            db_env[k.strip()] = v.strip()
    channels = [
        ("자산제곱", ["assets_x2"]),
        ("차분남", ["chavoonnam", "3431183638"]),
        ("코봉", ["cobong_edu", "cobong_brother", "cobongbro7"]),
        ("지텐", ["jiten", "jiten_edu"]),
    ]
    noise = re.compile(
        r"(광고문의|레퍼럴|가입링크|가입\s*이벤트|만원챌린지|전용\s*링크|파트너스\s*코드|"
        r"리마인드|익절하세요|교육방 알림톡|CVD 구매|Powered by Material|"
        r"무료입장|선착순|타점방|코봉단은 했습니다|손절은?\s*(아직\s*)?0번|시드\s*\d+\s*%)"
    )
    try:
        import psycopg2
        conn = psycopg2.connect(
            host=db_env.get("DB_HOST", "127.0.0.1"),
            port=db_env.get("DB_PORT", "5434"),
            dbname=db_env.get("DB_NAME", "hermes"),
            user=db_env.get("DB_USER", "hermes"),
            password=db_env.get("DB_PASSWORD", ""),
            connect_timeout=5,
        )
    except Exception:
        return []
    picked = []
    try:
        with conn.cursor() as cur:
            for ch_name, unames in channels:
                cur.execute(
                    "SELECT content, created_at FROM raw_messages WHERE channel_username = ANY(%s) AND created_at > now() - (%s || ' hours')::interval ORDER BY created_at DESC LIMIT 20",
                    (unames, str(hours)),
                )
                for content, created in cur.fetchall():
                    txt = re.sub(r"\s+", " ", (content or "")).strip()
                    txt_no_url = re.sub(r"https?://\S+", "", txt).strip()
                    if len(txt_no_url) < 40 or noise.search(txt):
                        continue
                    snippet = txt_no_url[:88].rstrip(" ,·") + ("…" if len(txt_no_url) > 88 else "")
                    picked.append((created, ch_name, snippet))
                    break
    except Exception:
        pass
    finally:
        try:
            conn.close()
        except Exception:
            pass
    picked.sort(key=lambda x: x[0], reverse=True)
    return [f"- **{ch}** ({ts.strftime('%m/%d %H:%M')}) — {sn}" for ts, ch, sn in picked[:limit]]


# ---------- 브리프 작성 ----------
def build(slot):
    radar = load_radar()
    lv = research_levels()
    today = now_kst()
    lines, rows = [], []

    stats = {"up": 0, "down": 0, "os": [], "ob": [], "sig": [], "rsi": [], "bt": []}
    detail, cautions = [], []
    for sym, name, cur, kw in TICKERS:
        r = radar["by_sym"].get(sym) or {}
        price = r.get("price")
        rsi = r.get("rsi")
        trend = r.get("weekly_trend") or ""
        sigs = [s for s in (r.get("signals") or []) if s]
        bt = r.get("backtest_1y") or {}
        d = lv.get(kw, {})

        if r.get("err") or price is None:
            rows.append(f"| {name} | 데이터 없음 | — | — | — |")
            detail.append((name, "레이더에서 이 종목 값을 받지 못했습니다(수집 오류)."))
            continue

        if trend == "UP":
            stats["up"] += 1
        elif trend == "DOWN":
            stats["down"] += 1
        if rsi is not None:
            stats["rsi"].append(float(rsi))
            if float(rsi) <= 35:
                stats["os"].append(f"{name}({rsi})")
            elif float(rsi) >= 72:
                stats["ob"].append(f"{name}({rsi})")
        if sigs:
            stats["sig"].append(f"{name}: {', '.join(sigs[:2])}")
        if isinstance(bt, dict) and bt.get("win_rate_pct") is not None:
            stats["bt"].append("%s %.0f%%" % (name, float(bt["win_rate_pct"])))

        sup = d.get("지지") or (money(r.get("stop_loss"), cur) + "′(손절선)")
        res = d.get("저항") or "확인 안 됨"
        risk_tag = RISK_TAG.get(sym, "")
        full_risk = d.get("리스크") or ""

        sig_txt = ", ".join(sigs[:2]) if sigs else ("신호 없음" if trend else "—")
        trend_arrow = "↑" if trend == "UP" else ("↓" if trend == "DOWN" else "·")
        rsi_txt = f"{rsi} {trend_arrow}" if rsi is not None else trend_arrow
        rows.append(f"| {name} | {money(price, cur)} | {rsi_txt} | {sig_txt} | {sup} / {res} | {risk_tag} |")
        if full_risk:
            cautions.append((name, full_risk))
        detail.append((name, None))

    # 261227 INVEST_DECIMAL_GUARD_V1: 평균 RSI Decimal 평균 (INVEST_DECIMAL_GUARD_V1=0 이면 기존 round)
    rsi_avg = (_qzm.dec_avg(stats["rsi"], 1) if (_qzm is not None and _qzm.guard_enabled()) else (round(sum(stats["rsi"]) / len(stats["rsi"]), 1) if stats["rsi"] else None))
    sched = next_schedule()
    gate = weekday_gate()

    mood = "위험선호 약함" if stats["down"] > stats["up"] else ("위험선호 강함" if stats["up"] > stats["down"] else "혼조")
    if stats["os"]:
        mood += f" · 과매도 {', '.join(stats['os'])}"

    ts = radar.get("ts") or "확인 안 됨"
    head = [
        f"# 6종목 1분 브리프 · {today:%Y-%m-%d} {today:%H:%M} {'장전' if slot == '장전' else '아침'}",
        "",
        f"- 기준 데이터: 차분 레이더 {ts} (가격·RSI·추세·백테스트) — 장 마감 뒤에는 전일 종가 기준",
        f"- 리서치: {CHECKPOINT_DOC.name if CHECKPOINT_DOC.is_file() else '문서 없음'} 외 최근 문서",
        "",
        "## 3줄 요약",
        f"1. **시장 온도** — 주간추세 상승 {stats['up']} / 하락 {stats['down']} (평균 RSI {rsi_avg if rsi_avg is not None else '—'}) → {mood}.",
        f"2. **오늘 신호** — {('; '.join(stats['sig'])) if stats['sig'] else '눈에 띄는 신호 없음. 추격보다 관찰.'}",
        f"3. **주의** — {sched or '확인된 일정 없음'}"
        + (f". 과매도 {', '.join(stats['os'][:2])}" if stats["os"] else ". 과열 종목 없음"),
        "",
        "## 6종목 한눈에",
        "| 종목 | 현재가 | RSI | 신호 | 지지 / 저항 | 주의 |",
        "|---|---|---|---|---|---|",
    ]
    lines = head + rows + [""]
    ch_lines = channel_3lines()
    lines.append("## 지난 24시간 4대 채널 핵심 3줄")
    if ch_lines:
        lines.extend(ch_lines)
    else:
        lines.append("- 최근 24시간 내 수집된 채널 핵심 메시지가 없습니다.")
    lines.append("")
    if cautions:
        lines.append("## 주의 뉴스 3줄")
        for name, risk in cautions[:3]:
            lines.append(f"- **{name}** — {clean(risk, 88, cut_paren=False)}")
        lines.append("")
    if stats["bt"]:
        lines.append(f"- 1년 백테스트 승률(참고): {', '.join(stats['bt'])}")
    if stats["ob"]:
        lines.append(f"- 과열 경계: {', '.join(stats['ob'])}")
    for name, note in detail:
        if note:
            lines.append(f"- {name}: {note}")
    if gate:
        lines.append("- 요일 검증(리서치 최근 3일): " + (
            "이상 없음" if gate == (0, 0)
            else f"다른 리서치 문서 {gate[0]}개에 어긋난 표기 {gate[1]}곳 — `weekday_check.py`로 확인"))
    lines += [
        "",
        "> 정보 제공용 정리입니다. 투자 조언·매수 권유가 아닙니다. 가격은 레이더 수집 시점 기준이고,",
        "> 지지·저항은 최신 리서치에 적힌 확인된 가격대만 옮겼습니다.",
    ]
    return "\n".join(lines)


def post_event(text_paths, slot, summary):
    ev = {"source": "hermes", "to": "pickle",
          "task": f"투자 1분 브리프({slot}) — 6종목 신호·가격대·주의 요약",
          "status": "done", "summary": summary[:900],
          "files": [str(p) for p in text_paths]}
    # 261227-156 통신정본-1: 직접 POST 대신 정본 post_event (실패 시 Redis 폴백)
    try:
        if "/home/fred9303/.hermes/scripts" not in sys.path:
            sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        import queue_board_notify
        return queue_board_notify.post_event(ev, quiet=False) is not None
    except Exception as exc:  # noqa: BLE001
        Say = f"[warn] /events 게시 실패: {exc}"
        print(Say, file=sys.stderr)
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slot", choices=["장전", "아침"], default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--print", dest="print_only", action="store_true")
    a = ap.parse_args()

    now = now_kst()
    slot = a.slot or ("아침" if now.hour < 12 else "장전")
    text = build(slot)

    if a.print_only or a.dry_run:
        say(text)
        if a.dry_run:
            say("\n[dry-run] 파일·이벤트 쓰지 않았습니다.")
        return 0

    radar = load_radar()
    priced = [r for r in radar["by_sym"].values() if r.get("price") is not None and not r.get("err")]
    if radar.get("error") or not priced:
        say(f"[error] 레이더 가격 0종목(오류={radar.get('error')}) — 빈 브리프로 latest를 덮지 않고 종료.")
        return 1

    if not NAS.parent.is_mount() and not Path("/mnt/nas_10tb").is_mount():
        say("[error] NAS(/mnt/nas_10tb)가 마운트되어 있지 않습니다. 브리프를 쓰지 않고 종료.")
        return 2

    BRIEF_DIR.mkdir(parents=True, exist_ok=True)
    BRIEFING_MAILBOX.mkdir(parents=True, exist_ok=True)
    day = now.strftime("%Y-%m-%d")
    out = BRIEF_DIR / f"{day}_{slot}.md"
    _atomic_write_text(out, text + "\n")
    _atomic_write_text(BRIEF_DIR / "latest.md", text + "\n")

    mailbox = BRIEFING_MAILBOX / f"{day}_투자1분브리프.txt"
    _atomic_write_text(mailbox, text + "\n")

    # 기계용 요약(JSON) — 대시보드·다른 스크립트가 읽기 쉽게
    rows = [l for l in text.splitlines() if l.startswith("| ") and "---" not in l][1:]
    payload = {"ts": now.isoformat(timespec="seconds"), "slot": slot, "date": day,
               "source_radar_ts": load_radar().get("ts"), "rows": rows,
               "text_path": str(out), "mailbox_path": str(mailbox)}
    _atomic_write_text(BRIEF_DIR / "latest.json", json.dumps(payload, ensure_ascii=False, indent=2))

    core = [l for l in text.splitlines() if re.match(r"^[123]\. \*\*", l)]
    summary = " | ".join(re.sub(r"\*\*", "", c) for c in core)[:800] or "6종목 1분 브리프 생성"
    posted = post_event([out, mailbox], slot, summary)
    if not posted:
        say("[error] 브리프 파일은 썼으나 이벤트 게시 실패 — 성공으로 숨기지 않음.")
        return 1
    say(f"[완료] {out}")
    say(f"[사본] {mailbox}")
    say(f"줄 수 {len(text.splitlines())} · 문자 {len(text)}")
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
