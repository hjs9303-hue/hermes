"""투자앱 '📚 NAS 보물창고 · 0토큰 실전 카드' 데이터 (261221-TG39CARD).

- 로컬 NVMe의 0토큰 리포트(markdown)만 읽어 JSON으로 돌려준다(외부 호출·LLM·OCR 없음).
    ~/.hermes/data/zero_reports/tg39/01_바른투자_매매성적표.md
    ~/.hermes/data/zero_reports/tg39/02_AWAKE_신고가_TOP20.md
    ~/.hermes/data/zero_reports/tg39/03_키워드_반대의견_샘플.md
    ~/.hermes/data/zero_reports/social_compound/00_신규글_교과서_합의충돌_요약.md
      (없으면 NAS .../03_실전_지식팩/daily_cards/00_신규글_교과서_합의충돌_요약.md)
- 꺼짐 플래그: 환경변수 INVEST_TG39_CARD=0 이면 {"ok": True, "disabled": True}만 돌려준다.
- 파일 mtime·size 서명 캐시 → 리포트가 바뀔 때만 다시 읽는다. 반복 요청은 1ms 미만.
- 정보 표시 전용. 매매 판단·주문 표현은 넣지 않는다.
"""
from __future__ import annotations

import datetime
import importlib.util
import os
import re
import threading
import time
from pathlib import Path

VERSION = 1
HOME = Path.home()
REPORT_DIR = HOME / ".hermes" / "data" / "zero_reports" / "tg39"
BAREUN_PATH = REPORT_DIR / "01_바른투자_매매성적표.md"
AWAKE_PATH = REPORT_DIR / "02_AWAKE_신고가_TOP20.md"
OPPOSING_PATH = REPORT_DIR / "03_키워드_반대의견_샘플.md"
SOCIAL_LOCAL = HOME / ".hermes" / "data" / "zero_reports" / "social_compound" / "00_신규글_교과서_합의충돌_요약.md"
SOCIAL_NAS = Path("/mnt/nas_10tb/hermes/02_투자_자산/투자자료/03_실전_지식팩/daily_cards/00_신규글_교과서_합의충돌_요약.md")
SUITE_PATH = HOME / ".hermes" / "scripts" / "zero_tg39_suite.py"
OFF_VALUES = ("0", "false", "off", "no", "n")

_LOCK = threading.Lock()
_CACHE = {"sig": None, "payload": None}
_SUITE = {"mod": None, "tried": False}


def is_enabled():
    """환경변수 INVEST_TG39_CARD=0 이면 꺼진다. 값이 없으면 켜짐."""
    raw = os.environ.get("INVEST_TG39_CARD")
    if raw is None:
        return True
    return str(raw).strip().lower() not in OFF_VALUES


def _disabled_payload():
    return {"ok": True, "disabled": True, "version": VERSION, "flag": "INVEST_TG39_CARD=0", "cards": {}}


# ---------------------------------------------------------------- 파일 읽기·캐시
def _social_path():
    if SOCIAL_LOCAL.is_file():
        return SOCIAL_LOCAL
    if SOCIAL_NAS.is_file():
        return SOCIAL_NAS
    return SOCIAL_LOCAL


def _stat_sig(path):
    try:
        st = path.stat()
        return (str(path), st.st_mtime_ns, st.st_size)
    except OSError:
        return (str(path), None, None)


def _file_sig():
    paths = (BAREUN_PATH, AWAKE_PATH, OPPOSING_PATH, _social_path())
    return tuple(_stat_sig(p) for p in paths)


def _read_text(path):
    try:
        return path.read_text(encoding="utf-8"), None
    except FileNotFoundError:
        return None, "파일 없음"
    except OSError as exc:
        return None, "파일을 읽지 못했어요: %s" % str(exc)[:80]


def _iso_mtime(path):
    try:
        ts = path.stat().st_mtime
        return datetime.datetime.fromtimestamp(ts).strftime("%Y-%m-%d %H:%M:%S")
    except OSError:
        return ""


# ---------------------------------------------------------------- 공통 파서 도우미
def _strip_md(s):
    s = str(s or "").replace("**", "").replace("`", "")
    return re.sub(r"\s+", " ", s).strip()


def _num(s):
    if s is None:
        return None
    t = str(s).replace("*", "").replace(",", "").replace("$", "").replace("%", "").replace("+", "").strip()
    if not t or t in ("-", "—", "–"):
        return None
    try:
        return float(t)
    except ValueError:
        return None


def _int(s):
    v = _num(s)
    return int(round(v)) if v is not None else None


def _split_row(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _is_sep_row(cells):
    if not any(c.strip() for c in cells):
        return False
    return all(re.fullmatch(r":?-{2,}:?", c.strip()) for c in cells if c.strip())


# ---------------------------------------------------------------- 1. 바른투자 매매성적표
def _parse_bareun(text):
    generated = ""
    m = re.search(r"^-\s*생성:\s*(.+)$", text, re.M)
    if m:
        generated = _strip_md(m.group(1))
    file_count = unique_files = months_count = None
    m = re.search(r"xlsx 파일\s*\*\*([\d,]+)개\*\*.*?고유본\s*\*\*([\d,]+)개\*\*.*?월별 최신본\s*\*\*([\d,]+)개월\*\*", text)
    if m:
        file_count = int(m.group(1).replace(",", ""))
        unique_files = int(m.group(2).replace(",", ""))
        months_count = int(m.group(3).replace(",", ""))
    months = []
    total = None
    in_sec = False
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("## "):
            in_sec = s.startswith("## 월별 요약")
            continue
        if not in_sec or not s.startswith("|"):
            continue
        cells = _split_row(s)
        if len(cells) < 12 or _is_sep_row(cells):
            continue
        first = _strip_md(cells[0])
        if not first or first == "월":
            continue
        row = {
            "month": first,
            "file": _strip_md(cells[1]),
            "dup_files": _int(cells[2]),
            "record_rows": _int(cells[3]),
            "entries": _int(cells[4]),
            "gain_rows": _int(cells[5]),
            "loss_rows": _int(cells[6]),
            "trade_days": _int(cells[7]),
            "gain_sum": _num(cells[8]),
            "loss_sum": _num(cells[9]),
            "net": _num(cells[10]),
            "return_pct": _num(cells[11]),
            "note": _strip_md(cells[12]) if len(cells) > 12 else "",
        }
        if first.startswith("합계"):
            total = row
        elif re.match(r"^\d{2}년\s*\d{1,2}월$", first):
            months.append(row)
    if not months:
        raise ValueError("월별 요약 표를 찾지 못했어요")
    rets = [r for r in months if r.get("return_pct") is not None]
    best = max(rets, key=lambda r: r["return_pct"]) if rets else None
    worst = min(rets, key=lambda r: r["return_pct"]) if rets else None
    pick = lambda r: ({"month": r["month"], "return_pct": r["return_pct"], "net": r["net"]} if r else None)
    return {
        "generated": generated,
        "file_count": file_count,
        "unique_files": unique_files,
        "months_count": months_count,
        "months": months,
        "total": total,
        "positive_months": sum(1 for r in rets if r["return_pct"] > 0),
        "negative_months": sum(1 for r in rets if r["return_pct"] < 0),
        "best": pick(best),
        "worst": pick(worst),
    }


# ---------------------------------------------------------------- 2. AWAKE 52주 신고가 TOP 20
def _parse_awake(text):
    generated = ""
    m = re.search(r"^-\s*생성:\s*(.+)$", text, re.M)
    if m:
        generated = _strip_md(m.group(1))
    date_range = ""
    m = re.search(r"메시지 날짜 범위[^:]*:\s*\*\*([^*]+)\*\*", text)
    if m:
        date_range = _strip_md(m.group(1))
    total_alerts = unique_tickers = None
    m = re.search(r"52주 신고가 알림\s*([\d,]+)\s*건", text)
    if m:
        total_alerts = int(m.group(1).replace(",", ""))
    m = re.search(r"고유 종목\s*\*\*([\d,]+)개\*\*", text)
    if m:
        unique_tickers = int(m.group(1).replace(",", ""))
    rows, phrases, daily_top = [], [], []
    section = ""
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("## "):
            section = s[3:]
            continue
        if s.startswith("|"):
            cells = _split_row(s)
            if len(cells) >= 7 and not _is_sep_row(cells):
                rank = _int(cells[0])
                if rank is not None and 1 <= rank <= 100 and cells[1] and cells[2]:
                    rows.append({
                        "rank": rank,
                        "name": _strip_md(cells[1]),
                        "ticker": _strip_md(cells[2]),
                        "alerts": _int(cells[3]),
                        "days": _int(cells[4]),
                        "first": _strip_md(cells[5]),
                        "last": _strip_md(cells[6]),
                    })
            continue
        if section.startswith("문구 유형별"):
            m = re.match(r"^-\s*`(.+?)`\s*:\s*([\d,]+)\s*건", s)
            if m:
                phrases.append({"label": m.group(1).strip(), "count": int(m.group(2).replace(",", ""))})
        elif section.startswith("참고"):
            m = re.match(r"^-\s*(.+?)\s*:\s*([\d,]+)\s*회", s)
            if m:
                daily_top.append({"name": m.group(1).strip(), "count": int(m.group(2).replace(",", ""))})
    if not rows:
        raise ValueError("신고가 TOP 20 표를 찾지 못했어요")
    rows.sort(key=lambda r: r["rank"])
    return {
        "generated": generated,
        "date_range": date_range,
        "total_alerts": total_alerts,
        "unique_tickers": unique_tickers,
        "rows": rows[:20],
        "phrases": phrases,
        "daily_top": daily_top[:10],
    }


# ---------------------------------------------------------------- 3. 신규 글 vs 교과서 합의/충돌
def _parse_social(text):
    lines = text.splitlines()
    generated = ""
    if lines:
        m = re.search(r"\(([\d]{4}-[\d]{2}-[\d]{2}\s+[\d]{2}:[\d]{2})\)", lines[0])
        if m:
            generated = m.group(1).strip()
    info = []
    rows = []
    principles = []
    conclusion = []
    section = ""
    for line in lines:
        s = line.strip()
        if s.startswith("## "):
            section = s[3:]
            continue
        if section.startswith("1."):
            if s.startswith("- "):
                body = s[2:].strip()
                if ": " in body:
                    k, v = body.split(": ", 1)
                elif ":" in body:
                    k, v = body.split(":", 1)
                else:
                    k, v = body, ""
                info.append({"k": _strip_md(k), "v": _strip_md(v)})
        elif section.startswith("2."):
            if not s.startswith("|"):
                continue
            cells = _split_row(s)
            if len(cells) < 6 or _is_sep_row(cells):
                continue
            if _strip_md(cells[0]) == "키워드":
                continue
            kw = _strip_md(cells[0])
            if not kw:
                continue
            if len(cells) > 6:
                count_raw = _strip_md(cells[3])
                quote = _strip_md("|".join(cells[4:-1]))
                tone = _strip_md(cells[2])
            else:
                count_raw = _strip_md(cells[3])
                quote = _strip_md(cells[4])
                tone = _strip_md(cells[2])
            mm = re.search(r"([\d,]+)개", count_raw)
            rows.append({
                "keyword": kw,
                "direction": _strip_md(cells[1]),
                "textbook_files": int(mm.group(1).replace(",", "")) if mm else None,
                "textbook_files_raw": count_raw,
                "quote": quote,
                "tone": tone,
                "verdict": _strip_md(cells[-1]),
            })
        elif section.startswith("3."):
            if s.startswith("- "):
                principles.append(_strip_md(s[2:]))
        elif section.startswith("4."):
            if s.startswith("- "):
                conclusion.append(_strip_md(s[2:]))
    textbook_total = None
    m = re.search(r"교과서 파일\s*([\d,]+)개\s*훑음", text)
    if m:
        textbook_total = int(m.group(1).replace(",", ""))
    if not rows and not principles:
        raise ValueError("대조표를 찾지 못했어요")
    return {
        "generated": generated,
        "info": info,
        "rows": rows,
        "principles": principles[:5],
        "conclusion": conclusion[:3],
        "textbook_total": textbook_total,
    }


# ---------------------------------------------------------------- 4. 키워드 반대의견 샘플
def _parse_opposing(text):
    generated = ""
    m = re.search(r"^-\s*생성:\s*(.+)$", text, re.M)
    if m:
        generated = _strip_md(m.group(1))
    keywords = []
    blocks = re.split(r"^##\s*키워드:\s*`([^`]+)`\s*$", text, flags=re.M)
    for i in range(1, len(blocks) - 1, 2):
        kw = blocks[i].strip()
        body = blocks[i + 1]
        entry = {"keyword": kw, "total_hits": None, "opposing_hits": None,
                 "total_by_source": "", "opposing_by_source": "", "opposing": [], "originals": []}
        m = re.search(
            r"^-\s*원문 검색\s*([\d,]+)\s*건(?:\s*\(([^)]*)\))?\s*/\s*반대·경고 문장\s*([\d,]+)\s*건(?:\s*\(([^)]*)\))?",
            body, re.M)
        if m:
            entry["total_hits"] = int(m.group(1).replace(",", ""))
            entry["total_by_source"] = (m.group(2) or "").strip()
            entry["opposing_hits"] = int(m.group(3).replace(",", ""))
            entry["opposing_by_source"] = (m.group(4) or "").strip()
        sub = ""
        for line in body.splitlines():
            s = line.strip()
            if s.startswith("### "):
                sub = s[4:]
                continue
            if not s.startswith("- ["):
                continue
            mm = re.match(r"^-\s*\[([^\]]*)\]\s*(?:\(위험어:\s*([^)]*)\)\s*)?(.*)$", s)
            if not mm:
                continue
            src = mm.group(1).strip()
            risk = [w.strip() for w in (mm.group(2) or "").split(",") if w.strip()]
            txt = mm.group(3).strip()
            if len(txt) > 400:
                txt = txt[:400].rstrip() + "…"
            item = {"source": src, "text": txt}
            if risk:
                item["risk_words"] = risk
            if sub.startswith("반대·경고"):
                entry["opposing"].append(item)
            elif sub.startswith("원문 검색"):
                entry["originals"].append(item)
        keywords.append(entry)
    if not keywords:
        raise ValueError("키워드 구역을 찾지 못했어요")
    return {"generated": generated, "keywords": keywords}


# ---------------------------------------------------------------- 카드 묶음
def _load_card(path, parser, label):
    card = {"ok": False, "source": path.name, "mtime": _iso_mtime(path)}
    text, err = _read_text(path)
    if text is None:
        card["error"] = err or "파일 없음"
        return card
    try:
        card.update(parser(text))
        card["ok"] = True
    except Exception as exc:  # noqa: BLE001
        card["error"] = "해석 실패: %s" % str(exc)[:100]
    return card


def build_payload(force=False):
    """보물창고 카드 4종 데이터. 꺼짐 플래그면 disabled만 돌려준다."""
    if not is_enabled():
        return _disabled_payload()
    with _LOCK:
        sig = _file_sig()
        if not force and _CACHE["sig"] == sig and _CACHE["payload"] is not None:
            out = dict(_CACHE["payload"])
            out["cached"] = True
            return out
        t0 = time.perf_counter()
        social_card = _load_card(_social_path(), _parse_social, "social")
        social_card["used_nas"] = str(_social_path()) == str(SOCIAL_NAS)
        cards = {
            "awake": _load_card(AWAKE_PATH, _parse_awake, "awake"),
            "bareun": _load_card(BAREUN_PATH, _parse_bareun, "bareun"),
            "social": social_card,
            "opposing": _load_card(OPPOSING_PATH, _parse_opposing, "opposing"),
        }
        payload = {
            "ok": True,
            "disabled": False,
            "version": VERSION,
            "ts": datetime.datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
            "read_ms": round((time.perf_counter() - t0) * 1000.0, 2),
            "cached": False,
            "cards": cards,
        }
        _CACHE["sig"] = sig
        _CACHE["payload"] = payload
        return payload


# ---------------------------------------------------------------- 빠른 조회 (PTP + 반대의견)
def _load_suite():
    if _SUITE["tried"]:
        return _SUITE["mod"]
    _SUITE["tried"] = True
    try:
        if SUITE_PATH.is_file():
            spec = importlib.util.spec_from_file_location("zero_tg39_suite", str(SUITE_PATH))
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            _SUITE["mod"] = mod
    except Exception:  # noqa: BLE001
        _SUITE["mod"] = None
    return _SUITE["mod"]


# ---------------------------------------------------------------- 네이버 카페 수집분 (0토큰 캐시)
_CAFE_CACHE = {"sig": None, "posts": [], "ts": "", "total": 0}
_SOCIAL_RAW_DIR = HOME / ".hermes" / "data" / "zero_reports" / "social_compound" / "raw"
_SOCIAL_CRAWL_STATE = HOME / ".hermes" / "data" / "zero_reports" / "social_compound" / "naver_crawl_state.json"

_TICKER_ALIASES = {
    "NVDA": ["NVDA", "엔비디아", "젠슨황"],
    "TSLA": ["TSLA", "테슬라", "머스크"],
    "GOOGL": ["GOOGL", "GOOG", "구글", "알파벳"],
    "BTC-USD": ["BTC", "비트코인", "코인"],
    "005380.KS": ["현대차", "005380"],
    "005930.KS": ["삼성전자", "삼전", "005930"],
    "SOXL": ["SOXL", "속슬", "반도체"],
    "TQQQ": ["TQQQ", "무한매수"],
    "QQQ": ["QQQ", "나스닥"],
    "SPY": ["SPY", "S&P"],
    "배당": ["배당"],
    "ETF": ["ETF"],
}


def _load_naver_raw_posts():
    """zero_social_compound가 모은 네이버 카페 원문 마크다운을 캐시해 반환한다."""
    import json as _json
    try:
        dir_mtime = _SOCIAL_RAW_DIR.stat().st_mtime_ns if _SOCIAL_RAW_DIR.is_dir() else None
        files = sorted(_SOCIAL_RAW_DIR.glob("naver_*.md")) if _SOCIAL_RAW_DIR.is_dir() else []
        state_mtime = _SOCIAL_CRAWL_STATE.stat().st_mtime_ns if _SOCIAL_CRAWL_STATE.is_file() else None
        sig = (dir_mtime, len(files), state_mtime)
    except OSError:
        return [], "", 0
    if _CAFE_CACHE["sig"] == sig:
        return _CAFE_CACHE["posts"], _CAFE_CACHE["ts"], _CAFE_CACHE["total"]

    cafe_ts = ""
    if _SOCIAL_CRAWL_STATE.is_file():
        try:
            st_data = _json.loads(_SOCIAL_CRAWL_STATE.read_text(encoding="utf-8"))
            raw_ts = str(st_data.get("ts") or "").strip()
            if raw_ts:
                cafe_ts = raw_ts.replace("T", " ")[:19]
        except Exception:  # noqa: BLE001
            cafe_ts = ""

    posts = []
    seen_titles = set()
    for p in sorted(files, key=lambda x: x.stat().st_mtime_ns if x.exists() else 0, reverse=True):
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        lines = txt.splitlines()
        title = ""
        author = ""
        cafe_id = ""
        if lines and lines[0].startswith("# "):
            head = lines[0][2:].strip()
            m = re.match(r"^\[([^\]]+)\]\s*(.+)$", head)
            if m:
                author = m.group(1).strip()
                title = m.group(2).strip()
            else:
                title = head
        for ln in lines[1:6]:
            if ln.startswith("- 카페:"):
                mc = re.search(r"카페:\s*(\S+)", ln)
                ma = re.search(r"작성자:\s*(.+)$", ln)
                if mc:
                    cafe_id = mc.group(1).strip()
                if ma and not author:
                    author = ma.group(1).strip()
        body = "\n".join(ln for ln in lines[4:] if ln.strip() and not ln.startswith("- 출처:")).strip()
        if not title:
            title = p.stem
        dedup_key = (title.lower(), author.lower())
        if dedup_key in seen_titles:
            continue
        seen_titles.add(dedup_key)
        posts.append({
            "file": p.name,
            "title": title[:80],
            "author": author[:30] or "카페회원",
            "cafe_id": cafe_id,
            "search_blob": (title + "\n" + body[:800]).lower(),
        })

    _CAFE_CACHE["sig"] = sig
    _CAFE_CACHE["posts"] = posts
    _CAFE_CACHE["ts"] = cafe_ts
    _CAFE_CACHE["total"] = len(posts)
    return posts, cafe_ts, len(posts)


def _match_naver_posts(ticker, query):
    posts, cafe_ts, total = _load_naver_raw_posts()
    aliases = list(_TICKER_ALIASES.get(ticker, []))
    for cand in (ticker, query):
        c = str(cand or "").strip()
        if c and c not in aliases:
            aliases.append(c)
    if "." in ticker:
        base = ticker.split(".", 1)[0]
        if base and base not in aliases:
            aliases.append(base)
    matched = []
    for post in posts:
        blob = post["search_blob"]
        hit = False
        for al in aliases:
            low = al.lower()
            if re.fullmatch(r"[a-z0-9\-]+", low):
                if re.search(r"(?<![a-z0-9])" + re.escape(low) + r"(?![a-z0-9])", blob):
                    hit = True
                    break
            elif low in blob:
                hit = True
                break
        if hit:
            matched.append({"title": post["title"], "author": post["author"], "cafe_id": post["cafe_id"]})
            if len(matched) >= 3:
                break
    return matched, cafe_ts, total


def _short_quote(text, limit=78):
    s = re.sub(r"\s+", " ", str(text or "")).strip()
    if not s:
        return ""
    # 중복 발췌('A / A') 제거
    if " / " in s:
        parts = [p.strip() for p in s.split(" / ") if p.strip()]
        if len(parts) >= 2 and parts[0][:20] == parts[1][:20]:
            s = parts[0]
    s = re.sub(r"\s*—\s*[^\s]+\.(?:txt|md)\b", "", s).strip()
    return (s[:limit].rstrip() + "…") if len(s) > limit else s


def _build_summary_and_badge(ticker, query, out, social_card, cafe_posts, cafe_ts, cafe_total):
    social_row = out.get("social")
    tb_cnt = (social_row or {}).get("textbook_files")
    tb_quote = _short_quote((social_row or {}).get("quote") or "")
    if social_row and tb_quote:
        cnt_lbl = f"{tb_cnt}개" if isinstance(tb_cnt, int) else "확인"
        line1 = f"교재(차분남·자산제곱·지텐 {cnt_lbl}): {tb_quote}"
    elif social_card.get("ok") and social_card.get("principles"):
        pr = " · ".join(social_card["principles"][:2])
        line1 = f"교재 공통 원칙(차분남·자산제곱·지텐): {_short_quote(pr, 72)}"
    else:
        line1 = "교재(차분남·자산제곱·지텐): 해당 종목 직접 발췌 미확인"

    if cafe_posts:
        top = cafe_posts[0]
        line2 = f"카페 수집글 {len(cafe_posts)}건: \"{top['title']}\" ({top['author']})"
    elif cafe_total > 0:
        line2 = f"카페 수집글 {cafe_total}건 중 '{query}' 직접 언급 0건 (미확인)"
    else:
        line2 = "카페 수집글: 수집본 없음 (미확인)"

    opp_cnt = (out.get("keyword_counts") or {}).get("opposing_hits")
    verdict = (social_row or {}).get("verdict") or "미확인"
    parts3 = [f"판정: {verdict}"]
    if isinstance(opp_cnt, int):
        parts3.append(f"반대·경고 {opp_cnt}건")
    if out.get("ptp_checked") and out.get("ptp"):
        parts3.append("PTP 세금 주의")
    parts3.append("읽기 전용")
    line3 = " · ".join(parts3)

    # 데이터 안전배지(신뢰도·기준시각)
    as_of = str(social_card.get("generated") or cafe_ts or social_card.get("mtime") or "").strip() or "미확인"
    has_tb = bool(social_row and tb_quote)
    has_cafe = bool(cafe_posts)
    if has_tb and has_cafe:
        level, label, tone = "높음", "신뢰도 높음", "ok"
    elif has_tb or has_cafe or social_card.get("ok"):
        level, label, tone = "보통", "신뢰도 보통", "warn"
    else:
        level, label, tone = "미확인", "데이터 미확인", "muted"

    return {
        "summary_3lines": [line1, line2, line3],
        "safety_badge": {
            "level": level,
            "label": label,
            "tone": tone,
            "as_of": as_of,
            "read_only": True,
            "sources_count": {
                "textbook_files": tb_cnt if isinstance(tb_cnt, int) else 0,
                "cafe_matched": len(cafe_posts),
                "cafe_total": cafe_total,
                "opposing_hits": opp_cnt if isinstance(opp_cnt, int) else 0,
            },
        },
    }


def lookup(q):
    """티커·키워드 빠른 조회: PTP(미국 파트너십) 여부 + 반대의견 샘플 + 3줄 요약·안전배지."""
    if not is_enabled():
        return _disabled_payload()
    query = str(q or "").strip()
    if not query:
        return {"ok": False, "error": "티커나 키워드를 넣어 주세요"}
    if len(query) > 40:
        query = query[:40]
    ticker = query.upper()
    out = {"ok": True, "q": query, "ticker": ticker, "ptp": None, "ptp_checked": False,
           "ptp_count": None, "ptp_source": "", "keyword": None, "keyword_counts": None,
           "opposing": [], "social": None, "cafe_posts": [], "summary_3lines": [],
           "safety_badge": None, "message": ""}
    try:
        mod = _load_suite()
        if mod is not None and hasattr(mod, "is_ptp_ticker"):
            tickers, path = mod.load_ptp_tickers()
            out["ptp_count"] = len(tickers)
            out["ptp_source"] = Path(path).name
            out["ptp"] = bool(mod.is_ptp_ticker(ticker))
            out["ptp_checked"] = True
    except Exception as exc:  # noqa: BLE001
        out["ptp_error"] = str(exc)[:120]
    payload = build_payload()
    cards = payload.get("cards") or {}
    opp = cards.get("opposing") or {}
    if opp.get("ok"):
        for kw in opp.get("keywords") or []:
            name = str(kw.get("keyword", ""))
            if name.upper() == ticker or name.lower() == query.lower():
                out["keyword"] = name
                out["keyword_counts"] = {"total_hits": kw.get("total_hits"), "opposing_hits": kw.get("opposing_hits")}
                out["opposing"] = (kw.get("opposing") or [])[:3]
                break
    social = cards.get("social") or {}
    if social.get("ok"):
        for row in social.get("rows") or []:
            if str(row.get("keyword", "")).upper() == ticker:
                out["social"] = {"keyword": row.get("keyword"), "tone": row.get("tone"),
                                 "quote": row.get("quote"), "verdict": row.get("verdict"),
                                 "textbook_files": row.get("textbook_files"),
                                 "direction": row.get("direction")}
                break
    cafe_posts, cafe_ts, cafe_total = _match_naver_posts(ticker, query)
    out["cafe_posts"] = cafe_posts[:2]
    sb = _build_summary_and_badge(ticker, query, out, social, cafe_posts, cafe_ts, cafe_total)
    out["summary_3lines"] = sb["summary_3lines"]
    out["safety_badge"] = sb["safety_badge"]
    if out["ptp_checked"] and out["ptp"]:
        out["message"] = "PTP(미국 파트너십) 목록에 있는 티커예요 — 세금·원천징수 주의."
    elif out["keyword"]:
        cnt = out.get("keyword_counts") or {}
        out["message"] = "반대·경고 문장 %s건(원문 %s건) 중 상위 샘플이에요." % (cnt.get("opposing_hits"), cnt.get("total_hits"))
    elif out["ptp_checked"]:
        out["message"] = "PTP 목록에는 없어요. 반대의견 샘플에 이 키워드는 없습니다."
    return out
