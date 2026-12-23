#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
zero_tg39_suite.py — 텔레그램 39채널 0토큰(무OCR·무LLM) 1차 4종 도구

1. is_ptp_ticker(ticker)            : Polaristimes stock-ptp-list.txt 기반 PTP 종목 조회
2. summarize_bareun_xlsx()           : 바른투자 xlsx 매매성적표 집계(zipfile+XML, 새 패키지 0)
3. grep_tg_notes_zero_token(keyword) : 37채널 학습노트 *.md + 코사/원금만 돌려줘 HTML 검색
   opposing_views(keyword)           : 위 검색 결과 중 리스크/경고/반대 문장만 필터
4. awake_52w_high_top20()            : AWAKE 52주 신고가 모니터링 HTML 63페이지 → TOP 20

출력: ~/.hermes/data/zero_reports/tg39/
  - 01_바른투자_매매성적표.md
  - 02_AWAKE_신고가_TOP20.md
  - 03_키워드_반대의견_샘플.md
"""
import os
import re
import sys
import html
import json
import time
import zipfile
import hashlib
import argparse
from datetime import datetime
from collections import Counter, defaultdict
import xml.etree.ElementTree as ET

TG_ROOT_CANDIDATES = [
    "/mnt/nas_10tb/hermes/02_투자_자산/투자자료/01_원본_자료/텔레그램_채널",
    "/mnt/nas_10tb/hermes/02_투자_자산/투자자료/텔레그램 채널 자료",
]
REPORT_DIR = os.path.expanduser("~/.hermes/data/zero_reports/tg39")
TICKER_MAP_PATH = os.path.expanduser("~/.hermes/data/master_ticker_map.json")

XLSX_NS = {"m": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
XLSX_T = "{http://schemas.openxmlformats.org/spreadsheetml/2006/main}t"

# 리스크·경고·반대 문장 판별 키워드 (0토큰 규칙 기반)
RISK_KEYWORDS = [
    "위험", "리스크", "조심", "주의", "경고", "우려", "불안", "하락", "폭락", "급락",
    "조정", "손절", "손실", "과열", "버블", "거품", "사기", "먹튀", "상폐", "상장폐지",
    "청산", "파산", "함정", "덫", "약세", "공매도", "숏", "고점", "매도", "익절",
    "분할", "레버리지", "대출", "빚", "신중", "회의", "반대", "비판", "부정", "무리",
    "과대", "침체", "불황", "위축", "비추천", "하지마", "하지 마", "추격", "패닉",
    "공포", "탐욕", "물리", "물려", "쏟아", "던지", "고난", "경계", "비중축소", "조심스",
]


# ---------------------------------------------------------------- 유틸
def find_tg_root():
    """TG_ROOT 후보 경로 중 실제 존재하며 대상 채널이 있는 경로 반환."""
    existing = [p for p in TG_ROOT_CANDIDATES if os.path.isdir(p)]
    if not existing:
        raise FileNotFoundError("TG_ROOT 후보 경로 없음: %s" % TG_ROOT_CANDIDATES)
    for p in existing:
        if os.path.isdir(os.path.join(p, "AWAKE - 52주 신고가 모니터링")) and \
           os.path.isdir(os.path.join(p, "바른투자")) and \
           os.path.isdir(os.path.join(p, "37채널_학습노트")):
            return p
    return existing[0]


def _ensure_report_dir():
    os.makedirs(REPORT_DIR, exist_ok=True)
    return REPORT_DIR


def _to_float(v):
    if v is None:
        return None
    s = str(v).strip().replace(",", "").replace("$", "").replace("%", "").replace("+", "")
    if s == "" or s == "-":
        return None
    try:
        return float(s)
    except Exception:
        return None


def _messages_files(dirpath):
    names = [f for f in os.listdir(dirpath) if re.match(r"messages\d*\.html$", f)]
    return sorted(names, key=lambda s: int(re.search(r"\d+", s).group()) if re.search(r"\d+", s) else 1)


def _clean_html_text(fragment):
    t = html.unescape(re.sub(r"<br\s*/?>", "\n", fragment))
    t = re.sub(r"<[^>]+>", "", t)
    return t.strip()


# ================================================================ 1. PTP
_PTP_CACHE = {}


def _locate_ptp_file(tg_root=None):
    root = tg_root or find_tg_root()
    base = os.path.join(root, "Polaristimes")
    direct = os.path.join(base, "files", "stock-ptp-list.txt")
    if os.path.isfile(direct):
        return direct
    for r, _dirs, files in os.walk(base):
        if "stock-ptp-list.txt" in files:
            return os.path.join(r, "stock-ptp-list.txt")
    raise FileNotFoundError("stock-ptp-list.txt 없음: %s" % base)


def load_ptp_tickers(tg_root=None, force=False):
    """PTP 티커 목록(순서 유지·중복 제거)과 원본 경로 반환."""
    key = (tg_root or find_tg_root())
    if not force and key in _PTP_CACHE:
        return _PTP_CACHE[key]
    path = _locate_ptp_file(tg_root)
    text = open(path, encoding="utf-8", errors="replace").read()
    out, seen = [], set()
    for line in text.splitlines():
        s = line.strip()
        if not s:
            continue
        low = s.lower()
        if low.startswith(("list of", "below is", "only and", "offered", "last update", "ticker")):
            continue
        m = re.match(r"^([A-Z][A-Z0-9.\-]{0,9})\s{2,}", s)
        if not m:
            continue
        tk = m.group(1)
        if tk.upper() in ("TICKER", "CUSIP", "ISIN"):
            continue
        if tk not in seen:
            seen.add(tk)
            out.append(tk)
    _PTP_CACHE[key] = (out, path)
    return _PTP_CACHE[key]


def is_ptp_ticker(ticker):
    """티커가 PTP(Publicly Traded Partnership) 목록에 있으면 True."""
    if not ticker:
        return False
    tickers, _ = load_ptp_tickers()
    return str(ticker).strip().upper() in {t.upper() for t in tickers}


# ================================================================ 2. 바른투자 xlsx
def _read_xlsx_grid(path):
    """zipfile + ElementTree로 첫 시트를 {(row:int, col:str): value} 로 읽는다."""
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        ss = []
        if "xl/sharedStrings.xml" in names:
            root = ET.fromstring(z.read("xl/sharedStrings.xml"))
            for si in root.findall("m:si", XLSX_NS):
                ss.append("".join(t.text or "" for t in si.iter(XLSX_T)))
        sheet = "xl/worksheets/sheet1.xml"
        if sheet not in names:
            cands = [n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")]
            if not cands:
                raise ValueError("시트 XML 없음: %s" % path)
            sheet = sorted(cands)[0]
        root = ET.fromstring(z.read(sheet))
        grid = {}
        for row in root.findall(".//m:sheetData/m:row", XLSX_NS):
            rnum = int(row.get("r"))
            for c in row.findall("m:c", XLSX_NS):
                ref = c.get("r") or ""
                colm = re.match(r"[A-Z]+", ref)
                if not colm:
                    continue
                col = colm.group(0)
                t = c.get("t")
                v = c.find("m:v", XLSX_NS)
                is_ = c.find("m:is", XLSX_NS)
                if t == "s" and v is not None:
                    val = ss[int(v.text)]
                elif t == "inlineStr" and is_ is not None:
                    val = "".join(x.text or "" for x in is_.iter(XLSX_T))
                elif v is not None:
                    val = v.text
                else:
                    val = ""
                if val is not None and str(val).strip() != "":
                    grid[(rnum, col)] = str(val).strip()
    return grid


def _read_xlsx_formulas(path):
    """셀 수식(있으면) {(row:int, col:str): 'SUM(...)'} 반환."""
    out = {}
    try:
        with zipfile.ZipFile(path) as z:
            names = z.namelist()
            sheet = "xl/worksheets/sheet1.xml"
            if sheet not in names:
                cands = [n for n in names if n.startswith("xl/worksheets/sheet") and n.endswith(".xml")]
                if not cands:
                    return out
                sheet = sorted(cands)[0]
            root = ET.fromstring(z.read(sheet))
            for c in root.findall(".//m:c", XLSX_NS):
                f = c.find("m:f", XLSX_NS)
                if f is None or not (f.text or "").strip():
                    continue
                ref = c.get("r") or ""
                cm = re.match(r"([A-Z]+)(\d+)", ref)
                if cm:
                    out[(int(cm.group(2)), cm.group(1))] = f.text.strip()
    except Exception:
        pass
    return out


def _grid_rows(grid):
    rows = defaultdict(dict)
    for (r, c), v in grid.items():
        rows[r][c] = v
    return rows


def _parse_month_info(filename):
    """파일명에서 월 키와 (1) 접미 번호(없으면 0) 추출."""
    m = re.search(r"(\d{2})년\s*(\d{1,2})월\s*매매내역", filename)
    if not m:
        return None, 0
    yy, mm = int(m.group(1)), int(m.group(2))
    key = f"{yy:02d}년 {mm}월"
    sm = re.search(r"\((\d+)\)\s*\.xlsx$", filename, re.I)
    suffix = int(sm.group(1)) if sm else 0
    return (2000 + yy, mm, key), suffix


def _day_key(s):
    m = re.search(r"(\d{1,2})월\s*(\d{1,2})일", str(s))
    if m:
        return f"{int(m.group(1)):02d}-{int(m.group(2)):02d}"
    return str(s).strip()


def _parse_bareun_sheet(path):
    grid = _read_xlsx_grid(path)
    formulas = _read_xlsx_formulas(path)
    rows = _grid_rows(grid)
    if not rows:
        return None
    header_row = None
    for r in sorted(rows):
        if rows[r].get("A", "").strip() == "날짜":
            header_row = r
            break
    if header_row is None:
        return None
    headers = {c: rows[header_row].get(c, "") for c in "ABCDEFGHI"}

    acc_row = None
    for r in sorted(rows):
        if r > header_row and rows[r].get("A", "").strip().startswith("누적"):
            acc_row = r
            break
    if acc_row is None:
        acc_row = (max(rows) + 1) if rows else header_row + 1

    data_rows = entry_rows = win_rows = loss_rows = 0
    wins_sum = losses_sum = 0.0          # 부호 그대로 합산(E열 전체 / G열 전체) - 누적행 검산용
    pos_g_rows = []                       # G열에 양수로 적힌 행(원본 표기 그대로 보고)
    days = set()
    for r in range(header_row + 1, acc_row):
        cells = rows.get(r)
        if not cells:
            continue
        vals = {c: cells.get(c, "") for c in "ABCDEFGHI"}
        if not any(str(v).strip() for v in vals.values()):
            continue
        data_rows += 1
        b = str(vals.get("B", "")).upper()
        if "LONG" in b or "SHORT" in b:
            entry_rows += 1
        e = _to_float(vals.get("E"))
        g = _to_float(vals.get("G"))
        if e is not None:
            if e > 0:
                win_rows += 1
            wins_sum += e
        if g is not None:
            if g < 0:
                loss_rows += 1
            elif g > 0:
                pos_g_rows.append((r, g))
            losses_sum += g
        a = str(vals.get("A", "")).strip()
        if a:
            days.add(_day_key(a))

    acc = rows.get(acc_row, {})
    acc_formulas = {c: formulas.get((acc_row, c), "") for c in "DEFG"}
    acc_d = _to_float(acc.get("D"))
    acc_e = _to_float(acc.get("E"))
    acc_f = _to_float(acc.get("F"))
    acc_g = _to_float(acc.get("G"))

    # ----- 요약 블록 파싱 (형식 2종) -----
    summary = {}
    max_row = max(rows) if rows else acc_row
    for r in range(acc_row + 1, max_row + 1):
        cells = rows.get(r, {})
        if not cells:
            continue
        vals = list(cells.values())
        # 형식 A: 라벨행 "초기 자금" ... 다음 행에 값
        if "초기 자금" in vals:
            label_cols = {c: cells[c] for c in cells}
            val_row = rows.get(r + 1, {})
            for c, label in label_cols.items():
                if c in val_row:
                    summary[label] = val_row[c]
            continue
        # 형식 B: "월간 수익률" 라벨 옆 셀에 값
        for c, v in cells.items():
            if v == "월간 수익률":
                nxt = chr(ord(c) + 1)
                summary["월간 수익률"] = cells.get(nxt, "")
            if v == "월간 수익금":
                nxt = chr(ord(c) + 1)
                summary["월간 수익금"] = cells.get(nxt, "")
                nxt2 = chr(ord(nxt) + 1) if len(nxt) == 1 else nxt + "A"
                if cells.get(nxt2):
                    summary["비고"] = cells.get(nxt2)

    # ----- 월 수익률 정규화(%) -----
    pct_raw = summary.get("월 수익률(%)")
    if pct_raw is None:
        pct_raw = summary.get("월간 수익률")
    pct_norm = None
    if pct_raw not in (None, ""):
        f = _to_float(pct_raw)
        if f is not None:
            if "%" in str(pct_raw):
                pct_norm = f
            else:
                pct_norm = f * 100.0  # 엑셀 소수 표기(0.1037=10.37%)

    monthly_profit = None
    for k in ("금월 수익", "월간 수익금"):
        if summary.get(k) not in (None, ""):
            monthly_profit = _to_float(summary.get(k))
            break

    net_acc = None
    if acc_e is not None and acc_g is not None:
        net_acc = acc_e + acc_g
    net_calc = wins_sum + losses_sum

    return {
        "headers": headers,
        "header_row": header_row,
        "acc_row": acc_row,
        "rows_total": len(rows),
        "data_rows": data_rows,
        "entry_rows": entry_rows,
        "win_rows": win_rows,
        "loss_rows": loss_rows,
        "days_count": len(days),
        "wins_sum_calc": wins_sum,
        "losses_sum_calc": losses_sum,
        "pos_g_rows": pos_g_rows,
        "net_calc": net_calc,
        "acc_d": acc_d, "acc_e": acc_e, "acc_f": acc_f, "acc_g": acc_g,
        "acc_formulas": acc_formulas,
        "net_acc": net_acc,
        "summary": summary,
        "pct_raw": pct_raw,
        "pct_norm": pct_norm,
        "monthly_profit": monthly_profit,
    }


def summarize_bareun_xlsx(tg_root=None, write_report=True):
    """바른투자 폴더의 모든 xlsx를 해시 중복제거·월별 최신본 선택 후 집계."""
    root = tg_root or find_tg_root()
    base = os.path.join(root, "바른투자")
    xlsx_paths = []
    for r, _dirs, files in os.walk(base):
        for fn in sorted(files):
            if fn.lower().endswith(".xlsx") and not fn.startswith("~$"):
                xlsx_paths.append(os.path.join(r, fn))
    xlsx_paths.sort()

    # 해시 기준 중복 그룹 + 월별 최신 변형(가장 큰 접미 번호) 선택
    by_month = {}  # month_key -> {"order":(yy,mm,key), "variants": {hash: {...}}}
    for p in xlsx_paths:
        fn = os.path.basename(p)
        mkey, suffix = _parse_month_info(fn)
        if not mkey:
            continue
        h = hashlib.sha256(open(p, "rb").read()).hexdigest()[:16]
        month = by_month.setdefault(mkey[2], {"order": mkey, "variants": {}, "all_files": []})
        month["all_files"].append(fn)
        v = month["variants"].setdefault(h, {"hash": h, "max_suffix": -1, "count": 0, "sample": fn, "sample_suffix": -1})
        v["count"] += 1
        if suffix > v["max_suffix"]:
            v["max_suffix"] = suffix
            v["sample"] = fn
            v["sample_suffix"] = suffix

    months = []
    for label, info in sorted(by_month.items(), key=lambda kv: kv[1]["order"]):
        variants = list(info["variants"].values())
        chosen = max(variants, key=lambda v: (v["max_suffix"], v["count"]))
        path = os.path.join(base, "files", chosen["sample"])
        if not os.path.isfile(path):
            # files 하위가 아닐 수도 있으니 탐색
            for p in xlsx_paths:
                if os.path.basename(p) == chosen["sample"]:
                    path = p
                    break
        parsed = _parse_bareun_sheet(path) or {}
        months.append({
            "label": label,
            "chosen_file": chosen["sample"],
            "chosen_hash": chosen["hash"],
            "copies": chosen["count"],
            "all_files_count": len(info["all_files"]),
            "variants_count": len(variants),
            "variant_info": sorted(variants, key=lambda v: v["max_suffix"]),
            **parsed,
        })

    result = {
        "base_dir": base,
        "files_total": len(xlsx_paths),
        "unique_hashes": sum(len(v["variants"]) for v in by_month.values()),
        "months_count": len(months),
        "months": months,
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    if write_report:
        _ensure_report_dir()
        out = os.path.join(REPORT_DIR, "01_바른투자_매매성적표.md")
        open(out, "w", encoding="utf-8").write(_render_bareun_report(result))
        result["report_path"] = out
    return result


def _fmt_money(v):
    if v is None:
        return "-"
    return f"{v:,.2f}"


def _render_bareun_report(res):
    L = []
    L.append("# 바른투자 텔레그램 매매성적표 (xlsx 0토큰 집계)")
    L.append("")
    L.append(f"- 생성: {res['generated_at']} (N100 로컬)")
    L.append(f"- 원본: `{res['base_dir']}`")
    L.append(f"- xlsx 파일 **{res['files_total']}개** → 내용 SHA-256 기준 고유본 **{res['unique_hashes']}개** → 월별 최신본 **{res['months_count']}개월**")
    L.append("- 읽기 방식: 새 패키지 없이 `zipfile` + `xml.etree.ElementTree` (openpyxl 미사용)")
    L.append("- 중복 규칙: 텔레그램 재다운로드분(`파일명 (1)`, `(2)` …)은 내용 해시로 묶고, 같은 달에 내용이 다른 변형이 있으면 **가장 큰 접미 번호(가장 늦게 올라온 본)**를 최신본으로 선택")
    L.append("")
    L.append("## 원본 시트 구조 (13개월 공통)")
    L.append("- 시트 1개(`xl/worksheets/sheet1.xml`). 6행 헤더:")
    L.append("  `A 날짜 | B 진입 포지션 | C 총 진입량($) | D 익절(%) | E 익절() | F 손절(%) | G 손절($) | H 포지션 정리` (일부 달은 I열에 '홀딩' 메모)")
    L.append("- 데이터 아래 `누적` 행: D=누적 익절%, E=누적 익절($), F=누적 손절%, G=누적 손절($)")
    L.append("- 그 아래 요약 블록(원본 라벨 그대로): `초기 자금 / 금월 수익 / 수익 합계 / 월 수익률(%) / 비고`")
    L.append("  (25년 4월만 `월간 수익률 / 월간 수익금` 형식, 수익률 셀이 문자열 `+85.05%`)")
    L.append("")
    L.append("## 월별 요약")
    L.append("| 월 | 사용 파일 | 중복파일 | 기록행 | 진입횟수 | 익절행 | 손절행 | 거래일수 | 익절 합계($) | 손절 합계($) | 순손익($) | 월수익률 | 비고(원본) |")
    L.append("|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---|")
    tot_win = tot_loss = tot_net = 0.0
    tot_rows = tot_entries = tot_days = 0
    for m in res["months"]:
        s = m.get("summary", {})
        pct = m.get("pct_norm")
        pct_s = f"{pct:.2f}%" if pct is not None else "-"
        note = s.get("비고", "")
        net = m.get("net_acc")
        if net is None:
            net = m.get("monthly_profit")
        L.append("| {label} | {f} | {cp} | {dr} | {en} | {wr} | {lr} | {dc} | {ws} | {ls} | {net} | {pct} | {note} |".format(
            label=m["label"], f=m["chosen_file"], cp=m["copies"], dr=m.get("data_rows", 0),
            en=m.get("entry_rows", 0), wr=m.get("win_rows", 0), lr=m.get("loss_rows", 0),
            dc=m.get("days_count", 0), ws=_fmt_money(m.get("acc_e") if m.get("acc_e") is not None else m.get("wins_sum_calc")),
            ls=_fmt_money(m.get("acc_g") if m.get("acc_g") is not None else m.get("losses_sum_calc")),
            net=_fmt_money(net), pct=pct_s, note=note if note not in (None, "") else "-"))
        if m.get("acc_e") is not None:
            tot_win += m["acc_e"]
        if m.get("acc_g") is not None:
            tot_loss += m["acc_g"]
        if net is not None:
            tot_net += net
        tot_rows += m.get("data_rows", 0)
        tot_entries += m.get("entry_rows", 0)
        tot_days += m.get("days_count", 0)
    L.append("| **합계(13개월)** |  |  | **%d** | **%d** |  |  | **%d** | **%s** | **%s** | **%s** |  |  |" % (
        tot_rows, tot_entries, tot_days, _fmt_money(tot_win), _fmt_money(tot_loss), _fmt_money(tot_net)))
    L.append("")
    L.append("> 계산 정의")
    L.append("> - `기록행`: 헤더~`누적` 행 사이에서 값이 하나라도 있는 행 수")
    L.append("> - `진입횟수`: B열(진입 포지션)에 LONG 또는 SHORT가 적힌 행 수")
    L.append("> - `익절행/손절행`: E열(익절 $)이 0 초과인 행 / G열(손절 $)이 0 미만인 행 수")
    L.append("> - `익절 합계/손절 합계/순손익`: 시트 `누적` 행의 E·G·(E+G) 값 — 원본 계산 그대로")
    L.append("> - 검산의 `행 합계`는 E·G 열의 숫자를 부호 그대로 모두 더한 값(예: G열에 양수로 적힌 행이 있으면 그대로 합산)")
    L.append("> - `월수익률`: 요약 셀 원본값을 %로 통일(소수 표기 0.1037 → 10.37%, 문자열 `+85.05%` → 85.05%)")
    L.append("> - `비고`: 원본 요약 블록 비고 셀 그대로(가공 없음)")
    L.append("")
    L.append("## 월별 원본 셀 값과 검산")
    for m in res["months"]:
        s = m.get("summary", {})
        L.append("")
        L.append(f"### {m['label']} — `{m['chosen_file']}` (같은 내용 {m['copies']}개 / 이 달 파일 {m['all_files_count']}개·고유 변형 {m['variants_count']}개)")
        L.append(f"- 누적 행(행 {m.get('acc_row')}): D(익절%) `{m.get('acc_d')}` · E(익절$) `{m.get('acc_e')}` · F(손절%) `{m.get('acc_f')}` · G(손절$) `{m.get('acc_g')}`")
        af = m.get('acc_formulas') or {}
        if any(af.values()):
            L.append("- 원본 누적 행 수식(셀에 적힌 그대로): " + " · ".join(f"{c}=`={af[c]}`" for c in "DEFG" if af.get(c)))
        L.append(f"- 행 전체 합계(참고, E열 {_fmt_money(m.get('wins_sum_calc'))} + G열 {_fmt_money(m.get('losses_sum_calc'))}) = **{_fmt_money(m.get('net_calc'))}** / 누적 행 E+G = **{_fmt_money(m.get('net_acc'))}**")
        if abs((m.get('net_calc') or 0) - (m.get('net_acc') or 0)) <= 0.01:
            L.append("- 원본 누적 행 = 전체 행 합계 **일치**")
        else:
            L.append(f"- 원본 `누적` 수식은 위 범위만 합산(전체 행 합계와 차이 {_fmt_money((m.get('net_calc') or 0) - (m.get('net_acc') or 0))}) — 표의 손익은 원본 누적 행 값 그대로 사용")
        if m.get("pos_g_rows"):
            pr = ", ".join(f"행 {r}: +{_fmt_money(v)}" for r, v in m["pos_g_rows"])
            L.append(f"- 참고: G(손절 $)열에 양수로 적힌 행 있음 — {pr} (원본 부호 그대로 보고)")
        parts = []
        for k in ("초기 자금", "금월 수익", "수익 합계", "월 수익률(%)", "월간 수익률", "월간 수익금", "비고"):
            if k in s:
                parts.append(f"{k}=`{s[k]}`")
        L.append("- 요약 셀 원본: " + " · ".join(parts) if parts else "- 요약 셀 원본: (없음)")
        mp = m.get("monthly_profit")
        net_acc = m.get("net_acc")
        if mp is not None and net_acc is not None:
            diff = mp - net_acc
            if abs(diff) <= 0.01:
                L.append(f"- 검산(요약 금월수익 vs 누적 E+G): **일치** ({_fmt_money(mp)})")
            else:
                L.append(f"- 검산(요약 금월수익 vs 누적 E+G): **불일치** — 요약 {_fmt_money(mp)} vs 누적계산 {_fmt_money(net_acc)} (차이 {_fmt_money(diff)}) [원본 시트 값 그대로 보고]")
        init_f = _to_float(s.get("초기 자금"))
        total_f = _to_float(s.get("수익 합계"))
        if init_f is not None and mp is not None and total_f is not None:
            exp_total = init_f + mp
            if abs(total_f - exp_total) > 0.01:
                L.append(f"- 검산(요약 수익 합계): **불일치** — 수익 합계 `{_fmt_money(total_f)}` vs 초기 자금+금월 수익 `{_fmt_money(exp_total)}` (차이 {_fmt_money(total_f - exp_total)}) [원본 셀 값 그대로 보고]")
            else:
                L.append(f"- 검산(요약 수익 합계 = 초기 자금+금월 수익): **일치** ({_fmt_money(total_f)})")
        note = str(s.get("비고", "") or "")
        nm_num = re.search(r'→\s*([\d,.]+)', note)
        if nm_num and total_f is not None:
            try:
                note_val = float(nm_num.group(1).replace(",", ""))
                cmp_val = total_f if total_f is not None else exp_total
                if abs(note_val - cmp_val) > 1.5:
                    L.append(f"- 참고: 비고 문구 `{note}`의 금액 {note_val:,.2f}이(가) 요약 수익 합계 {_fmt_money(total_f)}와 다름 [원본 문구 그대로]")
            except Exception:
                pass
        pct_norm = m.get("pct_norm")
        if init_f and mp is not None and pct_norm is not None:
            pct_exp = mp / init_f * 100.0
            if abs(pct_norm - pct_exp) > 0.05:
                L.append(f"- 참고: 월수익률 셀 {pct_norm:.2f}%는 금월 수익 {_fmt_money(mp)} 기준 {pct_exp:.2f}%와 다름(수익 합계 셀 기준 수익률) [원본 셀 그대로]")
            else:
                L.append(f"- 검산(월수익률 vs 금월수익/초기자금): **일치** ({pct_exp:.2f}%)")
        variants = [v for v in m.get("variant_info", []) if v["hash"] != m.get("chosen_hash")]
        if variants:
            vs = ", ".join(f"`{v['sample']}`(x{v['count']})" for v in variants)
            L.append(f"- 이 달의 다른 변형(참고): {vs}")
    L.append("")
    return "\n".join(L)


# ================================================================ 3. 검색/반대의견
def _iter_tg_snippets(keyword, tg_root=None):
    """37채널 학습노트 *.md + 코사 + 원금만 돌려줘 HTML에서 키워드 포함 스니펫 수집."""
    root = tg_root or find_tg_root()
    kw = keyword.strip().lower()
    if not kw:
        return []
    out = []
    # (a) 37채널 학습노트
    notes_dir = os.path.join(root, "37채널_학습노트")
    if os.path.isdir(notes_dir):
        for fn in sorted(os.listdir(notes_dir)):
            if not fn.lower().endswith(".md"):
                continue
            p = os.path.join(notes_dir, fn)
            with open(p, encoding="utf-8", errors="replace") as f:
                for i, line in enumerate(f, 1):
                    s = line.strip()
                    if s and kw in s.lower():
                        out.append({
                            "source": "37채널_학습노트",
                            "channel": fn[:-3],
                            "file": fn,
                            "line": i,
                            "date": "",
                            "text": s,
                        })
    # (b) HTML 두 채널
    text_re = re.compile(r'<div class="text">(.*?)</div>', re.S)
    date_re = re.compile(r'<div class="pull_right date details" title="([^"]+)"')
    for ch in ("코인은 사기다 [코사]", "원금만 돌려줘 시즌 1"):
        d = os.path.join(root, ch)
        if not os.path.isdir(d):
            continue
        for fn in _messages_files(d):
            try:
                raw = open(os.path.join(d, fn), encoding="utf-8", errors="replace").read()
            except Exception:
                continue
            for part in raw.split('<div class="message default clearfix')[1:]:
                m = text_re.search(part)
                if not m:
                    continue
                t = _clean_html_text(m.group(1))
                if kw not in t.lower():
                    continue
                dm = date_re.search(part)
                date = dm.group(1) if dm else ""
                out.append({
                    "source": ch,
                    "channel": ch,
                    "file": fn,
                    "line": 0,
                    "date": date,
                    "text": t,
                })
    return out


def grep_tg_notes_zero_token(keyword, tg_root=None):
    """키워드 원문 검색(0토큰). 반환: [{'source','channel','file','line','date','text'}, ...]"""
    return _iter_tg_snippets(keyword, tg_root=tg_root)


def _risk_words_in(text):
    low = text.lower()
    return [w for w in RISK_KEYWORDS if w.lower() in low]


def opposing_views(keyword, tg_root=None):
    """키워드가 나온 문장/메시지 중 리스크·경고·반대 뉘앙스 키워드가 함께 있는 것만 반환."""
    res = []
    for it in _iter_tg_snippets(keyword, tg_root=tg_root):
        hits = _risk_words_in(it["text"])
        if hits:
            d = dict(it)
            d["risk_words"] = hits
            res.append(d)
    return res


def write_search_sample_report(keywords=("SOXL", "비트코인", "ETF"), tg_root=None):
    root = tg_root or find_tg_root()
    lines = ["# 37채널 학습노트·코사·원금만 돌려줘 키워드 검색 및 반대의견 샘플 (0토큰)", "",
             f"- 생성: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}",
             f"- 검색 대상: `{root}/37채널_학습노트/*.md`, `{root}/코인은 사기다 [코사]/messages*.html`, `{root}/원금만 돌려줘 시즌 1/messages*.html`",
             f"- 반대의견 필터 키워드(규칙 기반): {', '.join(RISK_KEYWORDS)}", ""]
    summary = {}
    for kw in keywords:
        greps = grep_tg_notes_zero_token(kw, tg_root=root)
        opps = opposing_views(kw, tg_root=root)
        by_source = Counter(x["source"] for x in greps)
        opp_by_source = Counter(x["source"] for x in opps)
        summary[kw] = {
            "grep": len(greps),
            "opposing": len(opps),
            "by_source": dict(by_source),
            "opposing_by_source": dict(opp_by_source),
        }
        def _fmt_cnt(d):
            return ", ".join(f"{k} {v}건" for k, v in d.items()) if d else "없음"
        lines.append(f"## 키워드: `{kw}`")
        lines.append(f"- 원문 검색 {len(greps)}건 ({_fmt_cnt(by_source)}) / 반대·경고 문장 {len(opps)}건 ({_fmt_cnt(opp_by_source)})")
        lines.append("- ※ 학습노트는 줄 단위, 코사·원금만 돌려줘 HTML은 메시지 단위로 키워드와 리스크 키워드가 함께 있는지 판정(규칙 기반)")
        lines.append("")
        lines.append(f"### 반대·경고 문장 상위 {min(6, len(opps))}건")
        for it in opps[:6]:
            loc = f"{it['source']} / {it['file']}" + (f":{it['line']}" if it.get("line") else "") + (f" / {it['date']}" if it.get("date") else "")
            txt = re.sub(r"\s+", " ", it["text"]).strip()
            if len(txt) > 260:
                txt = txt[:260] + "…"
            lines.append(f"- [{loc}] (위험어: {', '.join(it['risk_words'][:5])}) {txt}")
        if not opps:
            lines.append("- (해당 키워드와 리스크·경고 키워드가 함께 나온 문장 없음)")
        lines.append("")
        lines.append(f"### 원문 검색 상위 {min(4, len(greps))}건")
        for it in greps[:4]:
            loc = f"{it['source']} / {it['file']}" + (f":{it['line']}" if it.get("line") else "") + (f" / {it['date']}" if it.get("date") else "")
            txt = re.sub(r"\s+", " ", it["text"]).strip()
            if len(txt) > 200:
                txt = txt[:200] + "…"
            lines.append(f"- [{loc}] {txt}")
        lines.append("")
    _ensure_report_dir()
    out = os.path.join(REPORT_DIR, "03_키워드_반대의견_샘플.md")
    open(out, "w", encoding="utf-8").write("\n".join(lines))
    return {"summary": summary, "report_path": out}


# ================================================================ 4. AWAKE TOP20
def _load_ticker_map():
    """master_ticker_map.json에서 한글 종목명 → 티커 매핑 구성 (없으면 빈 dict)."""
    name2tk = {}
    try:
        d = json.load(open(TICKER_MAP_PATH, encoding="utf-8"))
    except Exception:
        return name2tk
    t2k = d.get("ticker_to_korean", {}) or {}
    for tk, nm in t2k.items():
        base = re.sub(r"\s*\(.*\)\s*$", "", str(nm)).strip()
        if not base:
            continue
        # 국내 6자리 코드(.KS/.KQ)를 우선
        if base not in name2tk or (re.match(r"^\d{6}\.(KS|KQ)$", tk) and not re.match(r"^\d{6}\.(KS|KQ)$", name2tk.get(base, ""))):
            name2tk[base] = tk
    a2t = d.get("alias_to_ticker", {}) or {}
    for k, v in a2t.items():
        if not isinstance(v, str):
            continue
        if k not in name2tk and re.search(r"\d", v):
            name2tk[k] = v
    return name2tk


NAME_ALIASES = {
    "LS ELECTRIC": "엘에스일렉트릭",
}


def awake_52w_high_top20(tg_root=None, write_report=True, top_n=20):
    """AWAKE 52주 신고가 모니터링 messages*.html에서 종목별 52주 신고가 돌파 알림 집계."""
    root = tg_root or find_tg_root()
    base = os.path.join(root, "AWAKE - 52주 신고가 모니터링")
    files = _messages_files(base)
    text_re = re.compile(r'<div class="text">(.*?)</div>', re.S)
    date_re = re.compile(r'<div class="pull_right date details" title="([^"]+)"')
    alert_re = re.compile(r'^[✅📌]\s*(.+?)\s*\(\s*[+\-]?[\d.,]+\s*%\s*\)')

    counts = Counter()
    days = defaultdict(set)
    first_seen = {}
    last_seen = {}
    ticker_by_code = {}
    phrases = Counter()
    alerts_total = 0
    dmin = dmax = None
    msgs_total = 0
    daily_counts = Counter()
    daily_msgs = 0

    for fn in files:
        raw = open(os.path.join(base, fn), encoding="utf-8", errors="replace").read()
        for part in raw.split('<div class="message default clearfix')[1:]:
            m = text_re.search(part)
            if not m:
                continue
            msgs_total += 1
            t = _clean_html_text(m.group(1))
            # 참고: 일일 '신고가 종목 현황' 리스트 등장 빈도(별도 집계)
            if t.startswith("📌 신고가 종목 현황"):
                daily_msgs += 1
                for nm, _n in re.findall(r'\)\s*([^\n()]{1,30}?)\s*\(\s*(\d+)주\s*\)', t):
                    daily_counts[nm.strip()] += 1
            lines = [x.strip() for x in t.split("\n") if x.strip()]
            if not lines:
                continue
            first = lines[0]
            am = alert_re.match(first)
            if not am or "수급" in first or "요약" in first:
                continue
            head = " ".join(lines[1:5])
            if "52주 신고가" not in head:
                continue
            nm = re.sub(r"\s+", " ", am.group(1)).strip()
            counts[nm] += 1
            alerts_total += 1
            for ln in lines[1:5]:
                if "52주 신고가" in ln:
                    phrases[re.sub(r"\s+", " ", ln)[:40]] += 1
                    break
            dt = None
            dm = date_re.search(part)
            if dm:
                try:
                    dt = datetime.strptime(dm.group(1)[:10], "%d.%m.%Y").date()
                except Exception:
                    dt = None
            if dt:
                days[nm].add(dt)
                if nm not in first_seen or dt < first_seen[nm]:
                    first_seen[nm] = dt
                if nm not in last_seen or dt > last_seen[nm]:
                    last_seen[nm] = dt
                if dmin is None or dt < dmin:
                    dmin = dt
                if dmax is None or dt > dmax:
                    dmax = dt
            cm = re.search(r"code=(\d{6})", part)
            if cm:
                ticker_by_code.setdefault(nm, cm.group(1))

    trusted = _load_ticker_map()
    ranked = sorted(counts.items(), key=lambda kv: (-kv[1], -len(days[kv[0]]), kv[0]))[:top_n]
    top = []
    for i, (nm, c) in enumerate(ranked, 1):
        alias = NAME_ALIASES.get(nm)
        tk = (trusted.get(nm) or (trusted.get(alias) if alias else "") or
              trusted.get(nm.replace(" ", "")) or ticker_by_code.get(nm, ""))
        top.append({
            "rank": i, "name": nm, "ticker": tk,
            "alerts": c, "days": len(days[nm]),
            "first": first_seen[nm].isoformat() if nm in first_seen else "",
            "last": last_seen[nm].isoformat() if nm in last_seen else "",
        })

    result = {
        "base_dir": base,
        "pages": len(files),
        "messages_total": msgs_total,
        "alerts_total": alerts_total,
        "stocks_total": len(counts),
        "date_min": dmin.isoformat() if dmin else "",
        "date_max": dmax.isoformat() if dmax else "",
        "top": top,
        "phrases": phrases.most_common(),
        "daily_list_msgs": daily_msgs,
        "daily_top": daily_counts.most_common(10),
        "generated_at": datetime.now().strftime("%Y-%m-%d %H:%M:%S"),
    }
    if write_report:
        _ensure_report_dir()
        out = os.path.join(REPORT_DIR, "02_AWAKE_신고가_TOP20.md")
        open(out, "w", encoding="utf-8").write(_render_awake_report(result))
        result["report_path"] = out
    return result


def _render_awake_report(res):
    L = []
    L.append("# AWAKE 52주 신고가 돌파 종목 TOP 20")
    L.append("")
    L.append(f"- 생성: {res['generated_at']} (N100 로컬, 0토큰 정규식 파싱)")
    L.append(f"- 원본: `{res['base_dir']}/messages*.html` ({res['pages']}페이지, 텍스트 메시지 {res['messages_total']:,}건)")
    L.append(f"- 메시지 날짜 범위(신고가 알림 기준): **{res['date_min']} ~ {res['date_max']}**")
    L.append("- 집계 방법: `✅ 종목명(+x.xx%)` 형식의 종목 알림 메시지 중 상단 4줄 안에 `52주 신고가` 문구가 있는 것만 집계")
    L.append("  (문구 유형: `❗️ 52주 신고가 돌파를 이어가는 중` / `돌파` / `다시 돌파` / `📌 52주 신고가`)")
    L.append(f"- 집계 결과: **52주 신고가 알림 {res['alerts_total']:,}건**, 고유 종목 **{res['stocks_total']:,}개**")
    L.append("- 티커: `~/.hermes/data/master_ticker_map.json`의 한글 종목명 매핑(없으면 메시지 내 네이버 `code=` 링크)")
    L.append("")
    L.append("| 순위 | 종목 | 티커 | 52주 신고가 알림(건) | 신고가 일수(고유 날짜) | 첫 알림 | 마지막 알림 |")
    L.append("|---:|---|---|---:|---:|---|---|")
    for t in res["top"]:
        L.append(f"| {t['rank']} | {t['name']} | {t['ticker'] or '-'} | {t['alerts']} | {t['days']} | {t['first']} | {t['last']} |")
    L.append("")
    L.append("## 문구 유형별 건수")
    for p, c in res["phrases"]:
        L.append(f"- `{p}`: {c:,}건")
    L.append("")
    L.append("## 참고: 일일 '📌 신고가 종목 현황' 리스트 등장 빈도 (별도 집계, TOP 10)")
    L.append(f"- 이런 요약 메시지 {res['daily_list_msgs']}건에서 `종목명(N주)` 표기를 추출 — 신고가 돌파 알림 건수와 단위가 달라 위 순위에는 합산하지 않음")
    for nm, c in res["daily_top"]:
        L.append(f"- {nm}: {c}회")
    L.append("")
    return "\n".join(L)


# ================================================================ main
def main(argv=None):
    ap = argparse.ArgumentParser(description="텔레그램 39채널 0토큰 1차 4종 도구")
    ap.add_argument("--ptp", metavar="TICKER", action="append", help="PTP 여부 확인할 티커(여러 번 가능)")
    ap.add_argument("--grep", metavar="KW", help="37채널 노트/HTML 키워드 검색만 실행")
    ap.add_argument("--opposing", metavar="KW", help="키워드 반대·경고 의견만 실행")
    ap.add_argument("--keyword", action="append", help="샘플 검색에 쓸 키워드(기본 SOXL/비트코인/ETF)")
    ap.add_argument("--no-write", action="store_true", help="보고서 파일 쓰지 않음")
    args = ap.parse_args(argv)

    t0 = time.time()
    root = find_tg_root()
    if args.grep:
        hits = grep_tg_notes_zero_token(args.grep, tg_root=root)
        print(json.dumps({"keyword": args.grep, "hits": len(hits), "items": hits}, ensure_ascii=False, indent=2))
        return 0
    if args.opposing:
        hits = opposing_views(args.opposing, tg_root=root)
        print(json.dumps({"keyword": args.opposing, "opposing": len(hits), "items": hits}, ensure_ascii=False, indent=2))
        return 0

    # 1) PTP
    ptp_tickers, ptp_path = load_ptp_tickers(root)
    ptp_checks = {}
    sample_tickers = ptp_tickers[:3] + ["MSFT", "SOXL"]
    if args.ptp:
        sample_tickers = args.ptp + ["MSFT"]
    for tk in sample_tickers:
        ptp_checks[tk] = is_ptp_ticker(tk)

    # 2) 바른투자
    barun = summarize_bareun_xlsx(tg_root=root, write_report=not args.no_write)

    # 3) 검색/반대의견 샘플
    kws = tuple(args.keyword) if args.keyword else ("SOXL", "비트코인", "ETF")
    search = write_search_sample_report(keywords=kws, tg_root=root) if not args.no_write else {"summary": {}}

    # 4) AWAKE
    awake = awake_52w_high_top20(tg_root=root, write_report=not args.no_write, top_n=20)

    out = {
        "elapsed_sec": round(time.time() - t0, 2),
        "tg_root": root,
        "ptp": {"path": ptp_path, "count": len(ptp_tickers), "unique": len(set(ptp_tickers)), "checks": ptp_checks},
        "bareun": {
            "files_total": barun["files_total"], "unique_hashes": barun["unique_hashes"],
            "months_count": barun["months_count"], "report_path": barun.get("report_path"),
            "monthly": [{"month": m["label"], "file": m["chosen_file"], "net": m.get("net_acc"),
                         "pct": m.get("pct_norm"), "rows": m.get("data_rows"),
                         "entries": m.get("entry_rows")} for m in barun["months"]],
        },
        "search": {k: {"grep": v["grep"], "opposing": v["opposing"]} for k, v in search.get("summary", {}).items()},
        "awake": {
            "pages": awake["pages"], "alerts_total": awake["alerts_total"], "stocks_total": awake["stocks_total"],
            "date_range": [awake["date_min"], awake["date_max"]],
            "report_path": awake.get("report_path"),
            "top20": awake["top"],
        },
    }
    print(json.dumps(out, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_tg39_suite', 1, True)
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
