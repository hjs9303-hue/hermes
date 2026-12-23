#!/usr/bin/env python3
"""
텔레그램 39채널 0토큰 도구 모음 (READ_ONLY · 자동매매 금지 · 삭제 0건)
정본: ~/.hermes/shared/gemini_designs/2026-12-21_텔레그램_39채널_70가지활용법.md 의 Top 5 구현
  ① 미국주식 PTP 세금 경고      (Polaristimes/files/stock-ptp-list.txt)
  ② 바른투자 월별 매매 성적표    (바른투자/files/*.xlsx → 승률·손익비·실수 패턴)
  ③ 39채널 HTML 통합 검색       (각 채널 messages*.html 의 text 블록)
  ④ AWAKE 52주 신고가 빈도 랭킹  (AWAKE - 52주 신고가 모니터링/messages*.html)
  ⑤ Post-IPO 오버행 키워드 알리미 (절대수익의 법칙/messages*.html)

원칙
- 추가 OCR 0건, 새 패키지 0건(표준 라이브러리 + openpyxl), 네트워크 0건.
- 모든 함수는 읽기 전용. 파일을 쓰거나 고치지 않는다(캐시만 ~/.hermes/state/tg39_cache/).
- NAS가 느리므로 채널 텍스트는 첫 호출 때 캐시(json)로 만들어 두고 다음부터 재사용한다.

CLI
  python3 tg39_zero_tools.py ptp AAPL [MSFT ...]   # PTP 해당 여부
  python3 tg39_zero_tools.py bareun                # 월별 매매 성적표
  python3 tg39_zero_tools.py search "키워드" [--limit 20] [--channel 이름일부]
  python3 tg39_zero_tools.py awake [--top 20]
  python3 tg39_zero_tools.py overhang [--days 90]
  python3 tg39_zero_tools.py all                   # 5종 요약
"""
from __future__ import annotations

import os
import re
import sys
import json
import time
import html
import hashlib
from pathlib import Path

BASE = Path(os.environ.get(
    "TG39_BASE",
    "/mnt/nas_10tb/hermes/02_투자_자산/투자자료/01_원본_자료/텔레그램_채널",
))
CACHE = Path(os.environ.get("TG39_CACHE", os.path.expanduser("~/.hermes/state/tg39_cache")))
READ_ONLY = True
CACHE_TTL = 6 * 3600  # 6시간


# ---------------------------------------------------------------- 공통
def _ch(name: str) -> Path:
    return BASE / name


def _cache_path(key: str) -> Path:
    CACHE.mkdir(parents=True, exist_ok=True)
    safe = re.sub(r"[^0-9A-Za-z가-힣_.-]+", "_", key)[:80]
    return CACHE / (safe + ".json")


def _cache_get(key: str):
    p = _cache_path(key)
    try:
        if p.exists() and time.time() - p.stat().st_mtime < CACHE_TTL:
            return json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        pass
    return None


def _cache_put(key: str, obj) -> None:
    try:
        p = _cache_path(key)
        p.write_text(json.dumps(obj, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _strip_tags(s: str) -> str:
    s = re.sub(r"<br\s*/?>", "\n", s)
    s = re.sub(r"<[^>]+>", "", s)
    return html.unescape(s).strip()


def _html_files(channel: str):
    d = _ch(channel)
    if not d.is_dir():
        return []
    out = []
    for f in d.iterdir():
        if f.is_file() and f.name.startswith("messages") and f.name.endswith(".html"):
            out.append(f)
    # messages.html, messages2.html ... 숫자 순
    def key(f):
        m = re.search(r"(\d+)", f.name)
        return int(m.group(1)) if m else 0
    return sorted(out, key=key)


_TEXT_BLOCK = re.compile(r'<div class="text">\s*(.*?)\s*</div>', re.S)
_DATE_ATTR = re.compile(r'title="(\d{2}\.\d{2}\.\d{4} \d{2}:\d{2}:\d{2})')


def channel_blocks(channel: str, use_cache: bool = True):
    """채널의 모든 messages*.html 에서 (날짜, 본문) 목록을 뽑는다. 캐시 사용."""
    ck = "blocks::" + channel
    if use_cache:
        got = _cache_get(ck)
        if got is not None:
            return got
    rows = []
    for f in _html_files(channel):
        try:
            t = f.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        # 날짜는 각 text 블록 바로 앞의 pull_right date details title 에서 가져온다
        dates = [m.group(1) for m in _DATE_ATTR.finditer(t)]
        blocks = _TEXT_BLOCK.findall(t)
        n = min(len(dates), len(blocks))
        # 날짜 개수와 블록 개수가 다르면 앞에서부터 맞춰 넣고 나머지는 날짜 없음
        for i, b in enumerate(blocks):
            d = dates[i] if i < n else ""
            txt = _strip_tags(b)
            if txt:
                rows.append({"d": d, "t": txt})
    if use_cache:
        _cache_put(ck, rows)
    return rows


def channels():
    if not BASE.is_dir():
        return []
    return sorted(p.name for p in BASE.iterdir() if p.is_dir())


# ---------------------------------------------------------------- ① PTP
_PTP_ROW = re.compile(r"^\s*([A-Z]{1,6})\s{2,}(.+?)\s{2,}([0-9A-Z]{8,12})\s*(.*)$")


def ptp_list():
    p = _ch("Polaristimes") / "files" / "stock-ptp-list.txt"
    out = {}
    if not p.exists():
        return out
    for line in p.read_text(encoding="utf-8", errors="replace").splitlines():
        m = _PTP_ROW.match(line)
        if m:
            out[m.group(1)] = {"name": m.group(2).strip(), "cusip": m.group(3), "isin": m.group(4).strip()}
    return out


def ptp_check(tickers):
    lst = ptp_list()
    res = {"source": "Polaristimes/files/stock-ptp-list.txt",
           "last_update_on_file": "11/1/2022",
           "total_tickers": len(lst), "checked": [], "warnings": []}
    if not lst:
        res["warnings"].append("PTP 목록 파일을 찾지 못했어요(NAS 경로 확인 필요).")
        return res
    for t in tickers:
        tk = t.strip().upper()
        hit = lst.get(tk)
        res["checked"].append({"ticker": tk, "ptp": bool(hit), "name": hit["name"] if hit else None})
    if any(c["ptp"] for c in res["checked"]):
        res["warnings"].append(
            "PTP(공개거래파트너십)는 미국 계좌에서 세금 원천징수·양도 제한 이슈가 있어요. "
            "매수 전 증권사에 'PTP 해당 여부·과세 방식'을 확인하세요. 이 목록은 2022-11-01 기준 참고용이라 최신 공시와 다를 수 있어요."
        )
    return res


# ---------------------------------------------------------------- ② 바른투자 성적표
def _num(v):
    if v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    s = str(v).replace(",", "").replace("$", "").replace("%", "").strip()
    if not s or s in {"-", "—"}:
        return None
    try:
        return float(s)
    except Exception:
        return None


_MONTH_KEY = re.compile(r"(\d{2})년\s*(\d{1,2})월")


def _month_key(fname: str):
    m = _MONTH_KEY.search(fname)
    if not m:
        return None
    return (2000 + int(m.group(1)), int(m.group(2)))


def bareun_scorecard():
    """바른투자 월별 매매내역 xlsx 를 집계. 같은 달 사본은 행 서명으로 중복 제거."""
    d = _ch("바른투자") / "files"
    res = {"source": "바른투자/files/*.xlsx", "months": [], "warnings": []}
    if not d.is_dir():
        res["warnings"].append("바른투자/files 폴더를 찾지 못했어요.")
        return res
    try:
        import openpyxl
    except Exception:
        res["warnings"].append("openpyxl 이 없어 엑셀을 읽지 못했어요.")
        return res

    files = [f for f in sorted(d.iterdir()) if f.suffix.lower() == ".xlsx"]
    by_month = {}
    for f in files:
        mk = _month_key(f.name)
        if not mk:
            continue
        by_month.setdefault(mk, []).append(f)

    total = {"trades": 0, "wins": 0, "losses": 0, "gain": 0.0, "loss": 0.0,
             "addbuy": 0, "stop": 0}
    for mk in sorted(by_month):
        best = None  # (행수, 서명, rows)
        for f in by_month[mk]:
            try:
                wb = openpyxl.load_workbook(f, data_only=True, read_only=True)
                # 첫 시트가 차트시트(Chart1)인 장부가 있다 → 값이 있는 워크시트 중 가장 많은 행을 고른다.
                rows = []
                for ws in wb.worksheets:
                    try:
                        cand = []
                        for r in ws.iter_rows(values_only=True):
                            if not r or all(v is None for v in r):
                                continue
                            cand.append([v for v in r[:9]])
                    except Exception:
                        continue
                    if len(cand) > len(rows):
                        rows = cand
                wb.close()
            except Exception:
                continue
            if not rows:
                continue
            sig = hashlib.md5(json.dumps(rows, default=str, ensure_ascii=False).encode()).hexdigest()
            if best is None or len(rows) > best[0]:
                best = (len(rows), sig, rows)
        if not best:
            continue

        st = {"trades": 0, "wins": 0, "losses": 0, "gain": 0.0, "loss": 0.0,
              "addbuy": 0, "stop": 0}
        for r in best[2]:
            note = str(r[7] or "")
            if "진입" not in note and "익절" not in note and "손절" not in note:
                continue
            st["trades"] += 1
            if "추가매수" in note or "물타기" in note:
                st["addbuy"] += 1
            if "손절" in note:
                st["stop"] += 1
            g = _num(r[4])   # 익절()
            l = _num(r[6])   # 손절($)
            if g is not None and g > 0:
                st["wins"] += 1
                st["gain"] += g
            if l is not None and l < 0:
                st["losses"] += 1
                st["loss"] += abs(l)
        closed = st["wins"] + st["losses"]
        st.update({
            "month": f"{mk[0]}-{mk[1]:02d}",
            "file": best[2] and by_month[mk][0].name,
            "files_in_month": len(by_month[mk]),
            "win_rate": round(st["wins"] / closed * 100, 1) if closed else None,
            "profit_factor": round(st["gain"] / st["loss"], 2) if st["loss"] else None,
            "net": round(st["gain"] - st["loss"], 2),
            "addbuy_ratio": round(st["addbuy"] / st["trades"] * 100, 1) if st["trades"] else None,
        })
        res["months"].append(st)
        for k in total:
            total[k] += st[k]

    closed = total["wins"] + total["losses"]
    res["total"] = {
        **{k: (round(v, 2) if isinstance(v, float) else v) for k, v in total.items()},
        "win_rate": round(total["wins"] / closed * 100, 1) if closed else None,
        "profit_factor": round(total["gain"] / total["loss"], 2) if total["loss"] else None,
        "net": round(total["gain"] - total["loss"], 2),
        "addbuy_ratio": round(total["addbuy"] / total["trades"] * 100, 1) if total["trades"] else None,
        "months": len(res["months"]),
    }
    if res["months"]:
        res["warnings"].append(
            "금액은 장부에 적힌 통화(달러 표기 '$') 그대로예요. 같은 달 사본이 여러 개면 가장 많은 행을 가진 파일 하나만 셌어요."
        )
    else:
        res["warnings"].append("집계할 매매 행을 찾지 못했어요(표 구조가 다를 수 있어요).")
    skipped = sorted(
        f"{y}-{m:02d}" for (y, m) in by_month
        if f"{y}-{m:02d}" not in {s["month"] for s in res["months"]}
    )
    if skipped:
        res["warnings"].append("집계하지 못한 달: " + ", ".join(skipped))
    return res


# ---------------------------------------------------------------- ③ 통합 검색
def search39(query: str, limit: int = 20, channel_filter: str = ""):
    q = query.strip().lower()
    res = {"query": query, "hits": [], "scanned_channels": 0, "warnings": []}
    if not q:
        res["warnings"].append("검색어가 비어 있어요.")
        return res
    chs = [c for c in channels() if not channel_filter or channel_filter.lower() in c.lower()]
    for ch in chs:
        res["scanned_channels"] += 1
        for row in channel_blocks(ch):
            if q in row["t"].lower():
                txt = row["t"].replace("\n", " ")
                res["hits"].append({
                    "channel": ch, "date": row["d"],
                    "snippet": txt[:220] + ("…" if len(txt) > 220 else ""),
                })
                if len(res["hits"]) >= limit:
                    return res
    if not res["hits"]:
        res["warnings"].append("해당 낱말이 든 본문을 찾지 못했어요(첨부 PDF 안 글자는 검색되지 않아요).")
    return res


# ---------------------------------------------------------------- ④ AWAKE 신고가
_STOCK = re.compile(r"📌\s*([^\n<(（]{2,25}?)\s*[（(]\s*([+\-]?\d+(?:\.\d+)?)\s*%")


def awake_rank(top: int = 20):
    res = {"source": "AWAKE - 52주 신고가 모니터링/messages*.html",
           "rank": [], "warnings": [], "mentions": 0}
    ch = "AWAKE - 52주 신고가 모니터링"
    if not _ch(ch).is_dir():
        res["warnings"].append("AWAKE 채널 폴더를 찾지 못했어요.")
        return res
    cnt = {}
    for row in channel_blocks(ch):
        for m in _STOCK.finditer(row["t"]):
            name = m.group(1).strip()
            if not name:
                continue
            e = cnt.setdefault(name, {"name": name, "count": 0, "first": row["d"], "last": row["d"]})
            e["count"] += 1
            res["mentions"] += 1
            if row["d"] and (not e["first"] or row["d"] < e["first"]):
                e["first"] = row["d"]
            if row["d"] and (not e["last"] or row["d"] > e["last"]):
                e["last"] = row["d"]
    ranked = sorted(cnt.values(), key=lambda x: (-x["count"], x["name"]))[:top]
    for i, e in enumerate(ranked, 1):
        e["rank"] = i
        res["rank"].append(e)
    if not ranked:
        res["warnings"].append("신고가 종목 표기를 찾지 못했어요.")
    else:
        res["warnings"].append(
            "빈도 = 이 채널이 '상승 특징주'로 올린 횟수예요(과거 자료 전체 기준). 오늘 신고가라는 뜻이 아니고, 종목 추천도 아니에요."
        )
    return res


# ---------------------------------------------------------------- ⑤ 오버행 알리미
_OVER_KEY = ("보호예수", "오버행", "락업", "lock-up", "lockup", "의무보유")


def overhang_alert(days: int = 90, limit: int = 15):
    res = {"source": "절대수익의 법칙/messages*.html", "days": days,
           "hits": [], "warnings": []}
    ch = "절대수익의 법칙"
    if not _ch(ch).is_dir():
        res["warnings"].append("절대수익의 법칙 채널 폴더를 찾지 못했어요.")
        return res
    rows = channel_blocks(ch)
    # 날짜 내림차순 정렬(dd.mm.yyyy)
    def dkey(s):
        try:
            dd, mm, yy = s.split(" ")[0].split(".")
            return (yy, mm, dd)
        except Exception:
            return ("0", "0", "0")
    rows = sorted(rows, key=lambda r: dkey(r["d"]), reverse=True)
    for r in rows:
        t = r["t"]
        if any(k.lower() in t.lower() for k in _OVER_KEY):
            txt = t.replace("\n", " ")
            res["hits"].append({"date": r["d"], "snippet": txt[:260] + ("…" if len(txt) > 260 else "")})
            if len(res["hits"]) >= limit:
                break
    if not res["hits"]:
        res["warnings"].append("보호예수·오버행 관련 본문을 찾지 못했어요.")
    else:
        res["warnings"].append(
            "본문에 그 낱말이 나온 글을 최신순으로 모은 목록이에요. 해제 일정 표가 아니라 원문 발췌라서, 매매 전 공시로 다시 확인하세요."
        )
    return res


# ---------------------------------------------------------------- 출력
def _print_ptp(r):
    print("[① 미국주식 PTP 세금 경고]")
    print(f"- 목록 파일: {r['source']} (파일 기준 최종 갱신 {r['last_update_on_file']}, {r['total_tickers']}종)")
    for c in r["checked"]:
        print(f"  · {c['ticker']}: " + ("⚠️ PTP 목록에 있음 — " + (c["name"] or "") if c["ptp"] else "목록에 없음"))
    for w in r["warnings"]:
        print("  ! " + w)


def _print_bareun(r):
    print("[② 바른투자 월별 매매 성적표]")
    t = r.get("total") or {}
    if not r["months"]:
        for w in r["warnings"]:
            print("  ! " + w)
        return
    print(f"- 집계 {t.get('months')}개월 · 매매기록 {t.get('trades')}건 · 익절 {t.get('wins')} / 손절 {t.get('losses')}")
    print(f"- 승률 {t.get('win_rate')}% · 손익비(이익합/손실합) {t.get('profit_factor')} · 순손익 {t.get('net')}")
    print(f"- 추가매수(물타기) 비중 {t.get('addbuy_ratio')}% · 손절 처리 {t.get('stop')}건")
    for m in r["months"]:
        print(f"  · {m['month']}: {m['trades']}건 승률 {m['win_rate']}% 손익비 {m['profit_factor']} 순 {m['net']}")
    for w in r["warnings"]:
        print("  ! " + w)


def _print_search(r):
    print(f"[③ 39채널 통합 검색] '{r['query']}' — 채널 {r['scanned_channels']}개 훑음, {len(r['hits'])}건")
    for h in r["hits"]:
        print(f"  · [{h['channel']}] {h['date']} — {h['snippet']}")
    for w in r["warnings"]:
        print("  ! " + w)


def _print_awake(r):
    print(f"[④ AWAKE 52주 신고가 빈도 랭킹] 표기 {r['mentions']}건 집계")
    for e in r["rank"]:
        print(f"  {e['rank']:>2}. {e['name']} — {e['count']}회 ({e['first']} ~ {e['last']})")
    for w in r["warnings"]:
        print("  ! " + w)


def _print_over(r):
    print(f"[⑤ Post-IPO 오버행 키워드] 최신 {len(r['hits'])}건")
    for h in r["hits"]:
        print(f"  · {h['date']} — {h['snippet']}")
    for w in r["warnings"]:
        print("  ! " + w)


def main(argv):
    if not BASE.is_dir():
        print(f"[tg39] 자료 폴더를 찾지 못했어요: {BASE}", file=sys.stderr)
        return 2
    a = argv[1] if len(argv) > 1 else "all"
    if a == "ptp":
        tks = argv[2:] or ["AAPL"]
        _print_ptp(ptp_check(tks))
    elif a == "bareun":
        _print_bareun(bareun_scorecard())
    elif a == "search":
        q = argv[2] if len(argv) > 2 else ""
        lim, chf = 20, ""
        if "--limit" in argv:
            lim = int(argv[argv.index("--limit") + 1])
        if "--channel" in argv:
            chf = argv[argv.index("--channel") + 1]
        _print_search(search39(q, lim, chf))
    elif a == "awake":
        top = 20
        if "--top" in argv:
            top = int(argv[argv.index("--top") + 1])
        _print_awake(awake_rank(top))
    elif a == "overhang":
        _print_over(overhang_alert())
    elif a == "channels":
        for c in channels():
            print(c, len(_html_files(c)))
    else:
        _print_ptp(ptp_check(["AAPL", "MSFT", "USO"]))
        print()
        _print_bareun(bareun_scorecard())
        print()
        _print_awake(awake_rank(10))
        print()
        _print_over(overhang_alert(limit=5))
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main(sys.argv))
