#!/usr/bin/env python3
"""0토큰 3단 복리 수집기 v2 (5칸 구조 대응)
- 스레드·네이버카페·유튜브 원문 수집 + 종목/인물 누적 + 합의/반전 신호
- 02_소화_텍스트/ (교과서 OCR·비PDF 변환·외부피드) 0토큰 대조
- 03_실전_지식팩/daily_cards/00_신규글_교과서_합의충돌_요약.md 생성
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
import datetime, hashlib, html as html_lib, json, os, random, re, subprocess, sys, time, urllib.request  # 261224 GATEFIX: 누락 import sys / 261227 HOLD: hashlib·subprocess
from pathlib import Path

HOME = Path.home()
OUT = HOME / ".hermes/data/zero_reports/social_compound"
OUT.mkdir(parents=True, exist_ok=True)
(OUT / "raw").mkdir(exist_ok=True)
(OUT / "tickers").mkdir(exist_ok=True)
(OUT / "authors").mkdir(exist_ok=True)

BASE = Path("/mnt/nas_10tb/hermes/02_투자_자산/투자자료")
TEXT_ROOT = BASE / "02_소화_텍스트"
OCR_ROOT = TEXT_ROOT / "ocr_text"
NON_PDF = TEXT_ROOT / "non_pdf_text"
EXT_FEEDS = TEXT_ROOT / "external_feeds"
PACK = BASE / "03_실전_지식팩"
DAILY = PACK / "daily_cards"
CHECKLIST = PACK / "매수_전_체크리스트.md"

CONFIG = {
    "threads": ["thebeekeep_er", "orza_kr", "asset.x2"],
    "naver_cafes": [
        {"club": "likeusstock", "clubid": "28497937", "authors": ["예서아빠", "오렌지사세요"]},
        {"club": "divclub", "clubid": "31050378", "authors": []},
    ],
    "youtube_channels": [],
    "tickers": ["SOXL", "SOXX", "QQQ", "SPY", "NVDA", "TSLA", "MU", "마이크론", "삼성전자", "하이닉스", "코스피", "코스닥", "커버드콜", "배당", "ETF", "RISE"],
}
_atomic_write_text(OUT / "sources_config.json", json.dumps(CONFIG, ensure_ascii=False, indent=2))

# 교과서 대조용 어휘 (0토큰 로컬 규칙)
BULL_CUES = ["매수", "상승", "강세", "반등", "돌파", "기회", "우상향", "매집", "불장", "상승장", "오를", "저점 매수", "분할매수", "분할 매수"]
BEAR_CUES = ["손절", "위험", "경고", "리스크", "조정", "과열", "거품", "버블", "신중", "관망", "폭락", "하락", "손실", "물타기", "추격", "변동성", "비중 축소"]
RISK_KEYWORDS = ["손절", "리스크", "위험", "분할매수", "분할 매수", "물타기", "추격", "FOMO", "과열", "과매수", "레버리지", "변동성", "거품", "버블", "현금", "관망", "비중", "손실", "금리", "환율", "유가"]
DEFAULT_WATCH_KEYWORDS = ["NVDA", "TSLA", "QQQ", "SPY", "ETF", "배당", "SOXL", "삼성전자", "하이닉스", "커버드콜"]

TEXTBOOK_DIRS = [
    OCR_ROOT / "자산제곱",
    OCR_ROOT / "지텐 퇴근후스쿨",
    OCR_ROOT / "차분남",
    OCR_ROOT / "투자 자료",
    NON_PDF,
    EXT_FEEDS,
]
LEGACY_TEXTBOOK_DIRS = [
    BASE / "ocr_text" / "자산제곱",
    BASE / "ocr_text" / "지텐 퇴근후스쿨",
    BASE / "ocr_text" / "차분남",
    BASE / "ocr_text" / "투자 자료",
    BASE / "_non_pdf_materials",
]


def count_kw(text: str, kw: str) -> int:
    """영문 약어는 단어 경계로만 센다 (예: MU가 must에 걸리지 않게)"""
    if re.fullmatch(r"[A-Za-z0-9]+", kw):
        return len(re.findall(r"(?<![A-Za-z])" + re.escape(kw) + r"(?![A-Za-z])", text, re.I))
    return text.count(kw)


def cue_score(sentence: str):
    b = sum(1 for w in BULL_CUES if w in sentence)
    r = sum(1 for w in BEAR_CUES if w in sentence)
    return b, r


def index_nas_invest_archive() -> str:
    """NAS 02_소화_텍스트/ (+기존 경로) 0토큰 복리 허브 인덱스"""
    import os
    targets = [
        ("02_소화_텍스트/ocr_text", OCR_ROOT),
        ("02_소화_텍스트/non_pdf_text", NON_PDF),
        ("02_소화_텍스트/external_feeds", EXT_FEEDS),
        ("03_실전_지식팩", PACK),
        ("01_원본_자료/차분남_교과서", BASE / "01_원본_자료" / "차분남_교과서"),
        ("01_원본_자료/지텐_퇴근후스쿨", BASE / "01_원본_자료" / "지텐_퇴근후스쿨"),
    ]
    # 5칸 이전 구조 호환
    if not (BASE / "01_원본_자료").is_dir():
        targets = [
            ("ocr_text", BASE / "ocr_text"),
            ("차분남_기술적분석_정통교과서_전권", BASE / "차분남_기술적분석_정통교과서_전권"),
            ("지텐 퇴근후스쿨", BASE / "지텐 퇴근후스쿨"),
            ("자산제곱", BASE / "자산제곱"),
            ("_non_pdf_materials", BASE / "_non_pdf_materials"),
        ]
    indexed = []
    for label, sd in targets:
        if not sd.is_dir():
            continue
        cnt = 0
        samples = []
        for root, _, files in os.walk(sd):
            for fn in files:
                if fn.lower().endswith((".md", ".txt", ".json")):
                    cnt += 1
                    if len(samples) < 5:
                        samples.append(fn[:40])
        indexed.append((label, cnt, samples))

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    (OUT / "nas_invest_index.json").write_text(
        json.dumps({"updated": now, "base": str(BASE), "folders": indexed}, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    lines = [f"# NAS 투자자료 0토큰 연결 인덱스 ({now})", ""]
    tot = 0
    for sub, cnt, samples in indexed:
        tot += cnt
        lines.append(f"- **{sub}**: 텍스트/JSON {cnt}건 (예: {', '.join(samples[:3])})")
    _atomic_write_text(OUT / "00_NAS_투자자료_인덱스.md", "\n".join(lines) + "\n")
    return f"nas_idx={tot}"


def active_textbook_dirs():
    dirs = [d for d in TEXTBOOK_DIRS if d.is_dir()]
    if not dirs:
        dirs = [d for d in LEGACY_TEXTBOOK_DIRS if d.is_dir()]
    return dirs


def read_feed_posts():
    """02_소화_텍스트/external_feeds/ 및 스레드 수집 본문 읽기"""
    posts = []
    seen = set()
    if EXT_FEEDS.is_dir():
        files = sorted([p for p in EXT_FEEDS.iterdir() if p.is_file() and p.suffix.lower() in (".md", ".txt")],
                       key=lambda p: p.stat().st_mtime, reverse=True)[:30]
        for p in files:
            try:
                t = p.read_text(encoding="utf-8", errors="ignore")[:20000]
                posts.append((p.name, t))
                seen.add(p.name)
            except Exception:
                continue
    adir = OUT / "authors"
    if adir.is_dir():
        for p in sorted(adir.glob("threads_*.md")):
            if p.name not in seen:
                try:
                    t = p.read_text(encoding="utf-8", errors="ignore")[:20000]
                    if "## 최근 글 본문" in t:
                        posts.append((p.name, t))
                except Exception:
                    continue
    rdir = OUT / "raw"
    if rdir.is_dir():
        nfiles = sorted(rdir.glob("naver_*.md"), key=lambda p: p.stat().st_mtime, reverse=True)[:25]
        for p in nfiles:
            if p.name not in seen:
                try:
                    posts.append((p.name, p.read_text(encoding="utf-8", errors="ignore")[:10000]))
                    seen.add(p.name)
                except Exception:
                    continue
    return posts


def social_keywords_from_authors():
    kws = []
    adir = OUT / "authors"
    if adir.is_dir():
        for f in sorted(adir.glob("*.md")):
            try:
                txt = f.read_text(encoding="utf-8", errors="ignore")
            except Exception:
                continue
            m = re.search(r"감지 키워드:\s*(.+)", txt)
            if m:
                line = m.group(1).strip()
                if line and line != "없음":
                    for k in re.split(r",\s*", line):
                        k = k.strip()
                        if k and k not in kws:
                            kws.append(k)
    return kws


def scan_textbook(keywords, max_sec=6.0, max_file_chars=250000):
    """02_소화_텍스트 교과서를 한 번 훑어 키워드별 언급·원칙 문장 수집 (0토큰)"""
    t0 = time.monotonic()
    stats = {k: {"files": 0, "snippets": [], "bull": 0, "bear": 0} for k in keywords}
    scanned = 0
    risk_lines = []
    for d in active_textbook_dirs():
        for root, _, files in os.walk(d):
            for fn in sorted(files):
                if time.monotonic() - t0 > max_sec:
                    break
                if not fn.lower().endswith((".txt", ".md")):
                    continue
                fp = Path(root) / fn
                try:
                    if fp.stat().st_size < 200:
                        continue
                    with open(fp, "r", encoding="utf-8", errors="ignore") as f:
                        text = f.read(max_file_chars)
                except Exception:
                    continue
                scanned += 1
                low = text.lower()
                for kw in keywords:
                    if kw.lower() not in low:
                        continue
                    if count_kw(text, kw) <= 0:
                        continue
                    st = stats[kw]
                    st["files"] += 1
                    if len(st["snippets"]) < 2:
                        for line in text.splitlines():
                            line = line.strip()
                            if count_kw(line, kw) > 0 and len(line) >= 12:
                                sn = re.sub(r"\s+", " ", line)[:180]
                                st["snippets"].append((sn, fp.name))
                                b, r = cue_score(sn)
                                st["bull"] += b
                                st["bear"] += r
                                break
                # 공통 리스크 문장 샘플 (최대 6개)
                if len(risk_lines) < 6:
                    for line in text.splitlines():
                        if any(w in line for w in ["손절", "3대 금지", "손실 한도", "분할매수", "과열"]):
                            sn = re.sub(r"\s+", " ", line).strip()[:160]
                            if 15 <= len(sn):
                                risk_lines.append((sn, fp.name))
                                break
            if time.monotonic() - t0 > max_sec:
                break
        if time.monotonic() - t0 > max_sec:
            break
    return stats, risk_lines, scanned


def build_agreement_conflict_card():
    """신규 글(소셜) vs 교과서 합의/충돌 1장 요약 카드"""
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    posts = read_feed_posts()
    kw_authors = social_keywords_from_authors()

    # 최근 글 본문에서 뽑은 키워드 (external_feeds 우선)
    kw_posts = []
    for _, t in posts:
        for k in CONFIG["tickers"] + DEFAULT_WATCH_KEYWORDS:
            if k not in kw_posts and count_kw(t, k) > 0:
                kw_posts.append(k)
    keywords = []
    for k in kw_posts + kw_authors:
        if k not in keywords:
            keywords.append(k)
    src_note = []
    if kw_posts:
        src_note.append(f"external_feeds 신규 글 {len(posts)}건")
    if kw_authors:
        src_note.append("Threads 프로필 감지 키워드")
    if not keywords:
        keywords = DEFAULT_WATCH_KEYWORDS[:8]
        src_note.append("오늘 감지 키워드 없음 → 기본 관심 키워드로 대조")
    elif len(keywords) < 3:
        extra = [k for k in DEFAULT_WATCH_KEYWORDS if k not in keywords][:5]
        keywords += extra
        if extra:
            src_note.append("감지 키워드가 적어 기본 관심 키워드로 보충")
    keywords = keywords[:8]

    stats, risk_lines, scanned = scan_textbook(keywords)
    tg_stats = {}
    if int(os.environ.get("TG_CROSSCHECK_V1", "1") or 1):
        try:
            import sys
            sys.path.insert(0, str(Path(__file__).resolve().parent))
            import kr3_crosscheck as KC
            for kw in keywords:
                try:
                    tg_stats[kw] = KC.tg_hits(kw, limit=2)
                except Exception:
                    tg_stats[kw] = {"count": 0, "items": []}
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)

    # 소셜 글 방향성 (external_feeds 본문에 있을 때만 계산)
    social_dir = {}
    for kw in keywords:
        b = r = 0
        for _, t in posts:
            for line in t.splitlines():
                if count_kw(line, kw) > 0:
                    bb, rr = cue_score(line)
                    b += bb
                    r += rr
        if b + r == 0:
            social_dir[kw] = "미수집"
        elif r > b:
            social_dir[kw] = "경계/비관"
        elif b > r:
            social_dir[kw] = "낙관/매수"
        else:
            social_dir[kw] = "혼재"

    lines = []
    lines.append(f"# 신규 글 vs 교과서 합의/충돌 1장 요약 ({now})")
    lines.append("")
    lines.append("> 0토큰 로컬 대조 카드 · 교과서=`02_소화_텍스트/` (자산제곱·지텐·차분남·투자 자료·non_pdf_text·external_feeds)")
    lines.append("")
    lines.append("## 1. 오늘의 소셜 신호")
    lines.append(f"- 수집 소스: Threads {', '.join('@' + h for h in CONFIG['threads'])} / 네이버카페 {len(CONFIG['naver_cafes'])}곳 설정")
    lines.append(f"- 비교에 쓴 키워드: {', '.join(keywords)}")
    lines.append(f"- 키워드 출처: {', '.join(src_note)}")
    if not posts:
        lines.append("- 참고: `02_소화_텍스트/external_feeds/`에 새 글이 아직 없어서 소셜 글 방향성(매수/경계)은 `미수집`입니다. (Threads 원문 HTML은 로그인 벽·JS 셸이라 프로필 소개만 수집됨)")
    lines.append("")
    lines.append("## 2. 키워드별 교과서 대조표")
    lines.append("")
    lines.append("| 키워드 | 소셜 방향 | 텔레그램 39채널 | 교과서 언급(파일) | 교과서 원칙·리스크 문장(발췌) | 종합 판정 |")
    lines.append("|---|---|---|---|---|---|")
    for kw in keywords:
        st = stats.get(kw, {"files": 0, "snippets": [], "bull": 0, "bear": 0})
        tg = tg_stats.get(kw, {"count": 0, "items": []})
        tg_n = int(tg.get("count") or 0)
        tg_snip = ""
        if tg.get("items"):
            it0 = tg["items"][0]
            tg_snip = f"[{it0.get('channel','')}] {re.sub(r'\s+', ' ', it0.get('text',''))[:65]}"
        tg_cell = f"{tg_n}건 · {tg_snip}" if tg_n else "0건"
        tg_cell = tg_cell.replace("|", "/")
        if st["bear"] > st["bull"]:
            tone = "신중·리스크 강조"
        elif st["bull"] > st["bear"]:
            tone = "기회·매수 강조"
        elif st["files"]:
            tone = "중립·혼재"
        else:
            tone = "교과서 무언급"
        sd = social_dir.get(kw, "미수집")
        if sd == "미수집":
            verdict = "근거 확인(소셜 미수집)" if (st["files"] or tg_n) else "근거 없음"
        elif st["files"] == 0 and tg_n == 0:
            verdict = "과거 근거 없음"
        elif st["files"] == 0:
            verdict = f"채널만 {tg_n}건(교과서 무언급)"
        elif (sd in ("낙관/매수", "경계/비관")) and (tone == "기회·매수 강조") == (sd == "낙관/매수"):
            verdict = f"합의({tone})"
        elif sd == "혼재" or tone == "중립·혼재":
            verdict = f"혼재({tone})"
        else:
            verdict = f"충돌({tone})"
        snip = " / ".join(f"{s} — {fn[:28]}" for s, fn in st["snippets"][:2]) if st["snippets"] else "—"
        snip = snip.replace("|", "/").replace("\n", " ")[:240]
        lines.append(f"| {kw} | {sd} | {tg_cell} | {st['files']}개 | {snip} | {verdict} |")
    lines.append("")
    lines.append("## 3. 교과서 공통 리스크 원칙 3줄")
    n = 0
    if CHECKLIST.is_file():
        try:
            for cl in CHECKLIST.read_text(encoding="utf-8", errors="ignore").splitlines():
                s = cl.strip()
                if s.startswith("- [ ]") and any(w in s for w in ["손절", "손실 한도", "3대 금지", "분할매수", "과열"]):
                    lines.append(f"- {s[5:].strip()}")
                    n += 1
                    if n >= 3:
                        break
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    for s, fn in risk_lines:
        if n >= 3:
            break
        lines.append(f"- {s} ({fn[:30]})")
        n += 1
    if n == 0:
        lines.append("- 교과서에서 리스크 문장을 찾지 못했습니다.")
    lines.append("")
    lines.append("## 4. 한 줄 결론")
    gre_m = sum(1 for k in keywords if stats.get(k, {}).get("files", 0) > 0)
    lines.append(f"- 오늘 키워드 {len(keywords)}개 중 {gre_m}개가 교과서에 언급됨. 소셜 글 방향성이 쌓이면 같은 표에서 자동으로 합의/충돌이 판정됩니다. 매수 전에는 `03_실전_지식팩/매수_전_체크리스트.md` + `easy_investment_suite.py cross <종목>`으로 한 번 더 확인하세요.")
    lines.append("")
    lines.append(f"_생성: zero_social_compound.py · {now} · 교과서 파일 {scanned}개 훑음 · 0토큰_")
    lines.append("")

    DAILY.mkdir(parents=True, exist_ok=True)
    card = DAILY / "00_신규글_교과서_합의충돌_요약.md"
    _atomic_write_text(card, "\n".join(lines))
    # ~/.hermes/data 쪽에도 사본 (대시보드·알림에서 읽기 편하게)
    _atomic_write_text(OUT / "00_신규글_교과서_합의충돌_요약.md", "\n".join(lines))
    return f"card={card} scanned={scanned} kw={len(keywords)}"



# ===================== NAVER_CRAWL_V1 (261221-NAVER-CRAWL1) =====================
# 저장된 네이버 프로필 2개(naver_1/naver_2)로 카페 과거글·신규글 0토큰 수집.
# NAVER_CRAWL_V1=0 이면 즉시 OFF (기존 동작 그대로).
NAVER_CRAWL_V1 = int(os.environ.get("NAVER_CRAWL_V1", "1") or 1)
NAVER_PROFILES = ["naver_1", "naver_2"]
NAVER_PROFILE_DIR = HOME / ".hermes/data/browser_profiles"
NAVER_CURSOR = OUT / "naver_cursor.json"
NAVER_STATE = OUT / "naver_crawl_state.json"
NAVER_MAX_PER_RUN = 25          # 회당 최대 수집 건수(증분)
NAVER_DELAY_RANGE = (3.0, 6.0)  # 요청 간 랜덤 지연(초)
NAVER_LOAD_LIMIT = 12.0         # 부하 문지기
NAVER_CAFE_IDS = {              # targets_watchlist.json 의 cafe 이름 → cafeId
    "likeusstock": "28497937",
    "divclub": "31050378",
    "infinitebuying": "30372164",
}

# ===================== NAVER_CAFE_HOLD_V1 (261227) =====================
# 네이버 로그인 쿠키 만료(로그인 안 됨) + 공개 폴백까지 0건일 때만 조용한 보류 출구.
# NAVER_CAFE_HOLD_V1=0 이면 기존 동작(매 회차 재시도·실패 기록·하트비트 0건 누적) 그대로 롤백.
# 상태 파일에는 쿠키 파일 지문(mtime·size·sha256 앞 12자)만 남긴다 — 원문 쿠키 값은 기록하지 않는다.
# 보류 중(지문 그대로)에는 회원 전용 재시도·공개 폴백까지 전부 스킵하고, 쿠키 파일의
# mtime이나 내용(지문)이 바뀌면 다음 회차에 보류를 자동 해제해 정상 수집을 재개한다.
NAVER_COOKIE_FILE = HOME / ".hermes/secrets/naver_cookies.json"
NAVER_CAFE_HOLD_STATE = OUT / "naver_cafe_hold.json"


def _naver_cafe_hold_v1():
    return os.environ.get("NAVER_CAFE_HOLD_V1", "1") != "0"


def _naver_cookie_fp():
    """쿠키 파일 지문(존재·mtime·크기·sha256 앞 12자)만 돌려준다. 쿠키 값은 담지 않는다."""
    try:
        stt = NAVER_COOKIE_FILE.stat()
        h = hashlib.sha256(NAVER_COOKIE_FILE.read_bytes()).hexdigest()[:12]
        return {"exists": True, "mtime": int(stt.st_mtime), "size": int(stt.st_size), "sha256_12": h}
    except Exception:
        return {"exists": False, "mtime": 0, "size": 0, "sha256_12": ""}


def _naver_fp_equal(a, b):
    return (isinstance(a, dict) and isinstance(b, dict)
            and a.get("exists") == b.get("exists")
            and a.get("mtime") == b.get("mtime")
            and a.get("sha256_12") == b.get("sha256_12"))


def _naver_hold_read():
    try:
        d = json.loads(NAVER_CAFE_HOLD_STATE.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _naver_hold_write(d):
    try:
        NAVER_CAFE_HOLD_STATE.parent.mkdir(parents=True, exist_ok=True)
        tmp = NAVER_CAFE_HOLD_STATE.with_name(NAVER_CAFE_HOLD_STATE.name + ".tmp")
        _atomic_write_text(tmp, json.dumps(d, ensure_ascii=False, indent=1))
        os.replace(tmp, NAVER_CAFE_HOLD_STATE)
    except Exception:
        pass


def _naver_hold_heartbeat_quiet(since=None):
    """보류 중 하트비트: '연속 0건'·'26시간 정체' 경보가 반복되지 않게 held 표시로 갱신한다.
    실제 마지막 수집 성공 시각은 last_collect_ok_ts 에 보존한다."""
    try:
        if "/home/fred9303/.hermes/scripts" not in sys.path:
            sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        import kv_state as _kvs
        prev = _kvs.kv_get("collector:hb:naver_cafe", default={}) or {}
        if not isinstance(prev, dict):
            prev = {}
        now_iso = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        rec = dict(prev)
        if not rec.get("last_collect_ok_ts") and prev.get("last_ok_ts"):
            rec["last_collect_ok_ts"] = prev.get("last_ok_ts")
        rec.update({
            "source": "naver_cafe",
            "last_run_ts": now_iso,
            "last_ok_ts": now_iso,
            "fetched_count": 0,
            "consecutive_zero_count": 0,
            "last_error": "보류: 네이버 쿠키 만료 — 갱신 대기",
            "held": True,
            "held_since": since or rec.get("held_since") or now_iso,
        })
        _kvs.kv_set("collector:hb:naver_cafe", rec)
    except Exception:
        pass


def _naver_hold_notify(since=None):
    """보류 안내 1회 발송(ntfy 쪽 중복차단이 함께 걸려 있어 쿨다운 간격을 넘겨야만 다시 간다)."""
    try:
        subprocess.Popen(["n100-notify", "네이버 카페 수집 보류",
                          "네이버 쿠키 세션이 만료돼(로그인 안 됨) 카페 수집을 조용히 보류했습니다. 쿠키를 새로 받으면 자동으로 다시 시작해요."])
    except Exception:
        pass


def _naver_hold_enter(st):
    """로그인 안 됨 + 공개 폴백 0건 → 보류 상태 저장 + 최초 1회(또는 쿨다운 간격)만 안내."""
    now = time.time()
    now_iso = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
    fp = _naver_cookie_fp()
    prev = _naver_hold_read()
    cooldown_sec = int(os.environ.get("NAVER_CAFE_HOLD_REMIND_SEC", "86400") or 86400)
    same_hold = bool(prev.get("held")) and _naver_fp_equal(prev.get("fingerprint"), fp)
    since = prev.get("since") if same_hold and prev.get("since") else now_iso
    last_announce = float(prev.get("last_announce_epoch") or 0)
    announce = (not same_hold) or (now - last_announce >= cooldown_sec)
    state = {
        "held": True,
        "since": since,
        "fingerprint": fp,
        "reason": "; ".join((st.get("errors") or [])[:2])[:200],
        "announce_count": int(prev.get("announce_count") or 0) + (1 if announce else 0),
        "last_announce_ts": now_iso if announce else prev.get("last_announce_ts"),
        "last_announce_epoch": now if announce else last_announce,
    }
    _naver_hold_write(state)
    if announce:
        try:
            with open(OUT / "naver_crawl_failures.log", "a", encoding="utf-8") as f:
                f.write("%s | collected=0 | why: %s → 보류(쿠키 갱신 대기, 지문 %s/mtime %s)\n" % (
                    st.get("ts"), "; ".join((st.get("errors") or [])[:3]),
                    fp.get("sha256_12") or "-", fp.get("mtime")))
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
        _naver_hold_notify(since)
    _naver_hold_heartbeat_quiet(since)
    return "naver_crawl=보류 (네이버 쿠키 만료 — 갱신 대기, since %s)" % since


def _naver_hold_gate():
    """보류 중이고 쿠키 지문이 그대로면 스킵 사유 문자열을 돌려준다.
    쿠키 파일 mtime/지문이 바뀌면 보류를 풀고 None 을 돌려 정상 수집으로 보낸다."""
    if not _naver_cafe_hold_v1():
        return None
    hold = _naver_hold_read()
    if not hold.get("held"):
        return None
    fp_now = _naver_cookie_fp()
    if _naver_fp_equal(hold.get("fingerprint"), fp_now):
        _naver_hold_heartbeat_quiet(hold.get("since"))
        return "naver_crawl=보류 (네이버 쿠키 만료 — 갱신 대기, since %s)" % hold.get("since")
    # 쿠키 파일이 새로 바뀜 → 보류 해제하고 정상 수집 재개
    hold.update({
        "held": False,
        "released_at": datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
        "released_reason": "cookie_changed",
        "fingerprint": fp_now,
    })
    _naver_hold_write(hold)
    return None


def _naver_load_ok():
    try:
        import load_gate
        return float(load_gate.check(persist=False).get("load1") or 0.0) < NAVER_LOAD_LIMIT  # 261227 load_gate 정본
    except Exception:
        return True


def _naver_targets():
    """targets_watchlist.json 의 naver_cafe 항목 → {cafeId: set(author)}."""
    tgt = {}
    wl = OUT / "targets_watchlist.json"
    try:
        d = json.loads(wl.read_text(encoding="utf-8"))
    except Exception:
        return tgt
    for it in d.get("naver_cafe") or []:
        cafe = str(it.get("cafe") or "").strip()
        cid = NAVER_CAFE_IDS.get(cafe)
        if not cid:
            continue
        author = str(it.get("author") or "").strip()
        s = tgt.setdefault(cid, set())
        if author and author not in ("전체/관심", "전체"):
            s.add(author)
    return tgt


def _clean_naver_body(text: str) -> str:
    """본문에서 U+200B·U+FEFF·제로폭문자, 게시판 공지 헤더, 과다 공백을 제거한다."""
    t = re.sub(r"[\u200b\ufeff\u200c\u200d\u2060]", "", str(text or ""))
    t = re.sub(r"-{15,}[\s\S]{0,500}?(?:게시판|제보|공지)[\s\S]{0,200}?-{15,}\s*", "", t)
    t = re.sub(r"^\s*-{15,}[\s\S]{0,500}?-{15,}\s*", "", t)
    lines = [re.sub(r"[ \t]+", " ", ln).strip() for ln in t.splitlines()]
    lines = [ln for ln in lines if ln]
    return "\n".join(lines).strip()


def _naver_html_to_text(html_text):
    import html as _h
    raw = str(html_text or "")
    # 261225-P1-TOOLS-ENGINE-WIRE: trafilatura 본문 추출 1순위, 실패·과소 시 기존 정규식 폴백
    try:
        from zr_modules import tools_engine as _te
        ext = _te.extract_main_text(raw)
    except Exception:
        ext = ""
    txt = re.sub(r"<br\s*/?>", "\n", raw)
    txt = re.sub(r"</(p|div|li|tr)>", "\n", txt)
    txt = re.sub(r"<[^>]+>", "", txt)
    fallback = _clean_naver_body(_h.unescape(txt))
    ext_clean = _clean_naver_body(ext) if ext else ""
    if ext_clean and len(re.sub(r"\s+", "", ext_clean)) >= max(30, int(len(re.sub(r"\s+", "", fallback)) * 0.5)):
        return ext_clean
    return fallback



def _naver_public_fallback(targets, cur, st, cafe_got, got):
    """쿠키 만료 시 비로그인 공개글(openArticle=True)만 0토큰 HTTP로 수집한다."""
    if not int(os.environ.get("NAVER_PUBLIC_FALLBACK_V1", "1") or 1):
        return got
    import urllib.request as _ur
    _kw_pool = list(dict.fromkeys(CONFIG["tickers"] + DEFAULT_WATCH_KEYWORDS))
    for cid in list(targets.keys()):
        if got >= NAVER_MAX_PER_RUN:
            break
        c = cur.setdefault(cid, {"page": 1, "seen": [], "backfill_done": False})
        seen = set(str(x) for x in (c.get("seen") or []))
        page_no = int(c.get("page") or 1)
        lurl = (f"https://apis.naver.com/cafe-web/cafe2/ArticleListV2.json"
                f"?search.clubid={cid}&search.queryType=lastArticle&search.page={page_no}&search.perPage=15")
        try:
            req = _ur.Request(lurl, headers={"User-Agent": "Mozilla/5.0", "Referer": f"https://m.cafe.naver.com/ca-fe/web/cafes/{cid}"})
            with _ur.urlopen(req, timeout=10) as r:
                ld = json.loads(r.read().decode("utf-8"))
            lst = (((ld.get("message") or {}).get("result") or {}).get("articleList")) or []
        except Exception as e:
            st["errors"].append(f"public/{cid}: list {e!r}"[:160])
            continue
        open_items = [it for it in lst if it.get("openArticle") is True and str(it.get("articleId") or "") not in seen]
        if not open_items:
            continue
        for it in open_items:
            if got >= NAVER_MAX_PER_RUN:
                break
            aid = str(it.get("articleId") or "")
            subj = str(it.get("subject") or "")
            nick = str(it.get("writerNickname") or "")
            ts_ms = it.get("writeDateTimestamp") or 0
            burl = f"https://apis.naver.com/cafe-web/cafe-articleapi/v2.1/cafes/{cid}/articles/{aid}?useCafeId=true"
            try:
                breq = _ur.Request(burl, headers={"User-Agent": "Mozilla/5.0"})
                with _ur.urlopen(breq, timeout=10) as br:
                    aj = json.loads(br.read().decode("utf-8"))
                art = (aj.get("result") or {}).get("article") or {}
                body = _naver_html_to_text(art.get("contentHtml") or art.get("content") or "")
                real_chars = len(re.sub(r"\s+", "", body))
                if real_chars < 30:
                    seen.add(aid)
                    continue
                fn = OUT / "raw" / (f"naver_{cid}_{aid}.md")
                fn.write_text(
                    f"# [{nick or '?'}] {subj}\n- 카페: {cid} / 작성자: {nick}\n- 시각(ms): {ts_ms}\n- 출처: https://cafe.naver.com/f-e/cafes/{cid}/articles/{aid}\n\n{body[:20000]}\n",
                    encoding="utf-8")
                _match_text = f"{subj}\n{body}"
                hits = [k for k in _kw_pool if count_kw(_match_text, k) > 0]
                if nick:
                    ap = OUT / "authors" / (f"naver_{re.sub(r'[^0-9A-Za-z가-힣_.-]', '_', nick)}.md")
                    old = ap.read_text(encoding="utf-8") if ap.exists() else (f"# 네이버카페 {nick} ({cid})\n- 감지 키워드: 없음\n")
                    add = f"- [{subj[:60]}] {fn.name} · {','.join(hits) if hits else '-'}\n"
                    if fn.name not in old:
                        _atomic_write_text(ap, old + add)
                for tk in hits:
                    tp = OUT / "tickers" / (f"{re.sub(r'[^0-9A-Za-z가-힣_.-]', '_', tk)}.md")
                    told = tp.read_text(encoding="utf-8") if tp.exists() else (f"# 종목 누적 노트: {tk}\n")
                    if fn.name not in told:
                        _atomic_write_text(tp, told + (f"- [네이버 {cid}/{nick or '?'}] {subj[:60]} · {fn.name}\n"))
                seen.add(aid)
                st["collected"].append({"cafe": cid, "id": aid, "nick": nick, "subject": subj[:60], "chars": real_chars, "mode": "public_fallback"})
                got += 1
                cafe_got[cid] = cafe_got.get(cid, 0) + 1
                time.sleep(0.5)
            except Exception as e:
                st["errors"].append(f"public/{cid}/{aid}: {e!r}"[:160])
        c["seen"] = list(seen)[-4000:]
        cur[cid] = c
    return got

# ===================== NAVER_PUBLIC_FIRST_V1 (261228 NAVER-KAKAO-SESSION-SLIM-SLOT4) =====================
# 공개 글 수집은 로그인 쿠키 없이도 공식 공개 API(openArticle 목록)를 먼저 시도한다.
#   - 쿠키(NID_AUT·NID_SES)가 없으면 회원 전용 Playwright 수집은 건너뛴다(헛돌기 0).
#   - 공개 0건 + 쿠키 없음/로그인 실패 → 기존 보류(NAVER_CAFE_HOLD_V1)로 조용히 전환.
#   - 보류 중에도 쿠키 지문이 그대로면 공개 글만 얕게 다시 시도한다(보류 안내 재발송 0).
#   - 롤백(1초): NAVER_PUBLIC_FIRST_V1=0 → 예전(Playwright 먼저 → 0건이면 공개 폴백) 그대로.
def _naver_public_first_on():
    return os.environ.get("NAVER_PUBLIC_FIRST_V1", "1").strip() != "0"


def _naver_cookie_ready():
    """secrets/naver_cookies.json 에 NID_AUT·NID_SES 가 비어있지 않게 있는지(값은 읽지 않음)."""
    try:
        ck = json.loads(NAVER_COOKIE_FILE.read_text(encoding="utf-8"))
        if isinstance(ck, dict):
            return bool(ck.get("NID_AUT")) and bool(ck.get("NID_SES"))
    except Exception:
        pass
    return False


def _naver_public_only_pass(why_held=None):
    """보류 중 공개 글만 수집(비로그인). 보류 안내는 다시 보내지 않는다."""
    targets = _naver_targets()
    if not targets:
        return why_held or "대상 카페 없음"
    if not _naver_load_ok():
        return "load>=%.1f — 이번 회차 건너뜀" % NAVER_LOAD_LIMIT
    try:
        cur = json.loads(NAVER_CURSOR.read_text(encoding="utf-8"))
    except Exception:
        cur = {}
    st = {"ts": datetime.datetime.now().isoformat(timespec="seconds"), "collected": [], "attempts": [], "errors": []}
    cafe_got = {cid: 0 for cid in targets}
    try:
        got = _naver_public_fallback(targets, cur, st, cafe_got, 0)
    except Exception as e:
        got = 0
        st["errors"].append("public_first: %r" % e)
    if got > 0:
        try:
            _atomic_write_text(NAVER_CURSOR, json.dumps(cur, ensure_ascii=False, indent=1))
            _atomic_write_text(NAVER_STATE, json.dumps(st, ensure_ascii=False, indent=1))
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    hold = _naver_hold_read() if _naver_cafe_hold_v1() else {}
    _naver_hold_heartbeat_quiet(hold.get("since"))
    if got > 0:
        return "naver_crawl=공개 %d건 (보류 중 — 쿠키 갱신 대기, since %s)" % (got, hold.get("since"))
    return why_held or "naver_crawl=보류 (네이버 쿠키 만료 — 갱신 대기)"


def naver_crawl_collect():
    """Playwright persistent context 로 카페 글 수집. 실패 시 5-Why 1줄 기록."""
    if not NAVER_CRAWL_V1:
        return "NAVER_CRAWL_V1=0 (OFF)"
    _pf = _naver_public_first_on()
    _hold_msg = _naver_hold_gate()
    if _hold_msg:
        if _pf:
            return _naver_public_only_pass(_hold_msg)
        return _hold_msg
    if not _naver_load_ok():
        return "load>=%.1f — 이번 회차 건너뜀" % NAVER_LOAD_LIMIT

    targets = _naver_targets()
    if not targets:
        return "대상 카페 없음"
    try:
        cur = json.loads(NAVER_CURSOR.read_text(encoding="utf-8"))
    except Exception:
        cur = {}
    st = {"ts": datetime.datetime.now().isoformat(timespec="seconds"), "collected": [], "attempts": [], "errors": []}
    got = 0
    done_all = False
    pending_cids = list(targets.keys())
    cafe_got = {cid: 0 for cid in targets}
    cafe_errs = {cid: [] for cid in targets}

    # 261228 NAVER_PUBLIC_FIRST_V1: 공개 글은 로그인 전에 공식 공개 API로 먼저 시도한다.
    if _pf:
        try:
            got = _naver_public_fallback(targets, cur, st, cafe_got, got)
        except Exception as e:
            st["errors"].append("public_first: %r" % e)
        if not _naver_cookie_ready():
            # 쿠키 없음 → 회원 전용(Playwright) 수집은 건너뛴다. 공개 0건이면 아래에서 보류 진입.
            st["login_fail_profiles"] = list(NAVER_PROFILES)
            st["errors"].append("쿠키 없음: 회원 전용 수집 스킵(공개 우선 분기)")
            pending_cids = []

    if pending_cids and got < NAVER_MAX_PER_RUN:
        # 261228: 공개 우선 분기에서 회원 전용 수집을 건너뛰면 playwright import 도 하지 않는다.
        try:
            from playwright.sync_api import sync_playwright
        except Exception as e:
            if not _pf:
                return "playwright 없음: %r" % e
            st["errors"].append("playwright 없음: %r" % e)
            pending_cids = []

    for prof in NAVER_PROFILES:
        if not pending_cids or got >= NAVER_MAX_PER_RUN:
            break
        pdir = NAVER_PROFILE_DIR / prof
        if not pdir.exists():
            st["errors"].append(f"{prof}: 프로필 폴더 없음")
            continue
        retry_cids = []
        try:
            pw = sync_playwright().start()
            ctx = pw.chromium.launch_persistent_context(
                str(pdir), headless=True, args=["--no-sandbox", "--disable-dev-shm-usage"])
            page = ctx.pages[0] if ctx.pages else ctx.new_page()
            _ckf = HOME / ".hermes/secrets/naver_cookies.json"
            if _ckf.exists():
                try:
                    _ck = json.loads(_ckf.read_text(encoding="utf-8"))
                    _add = [{"name": k, "value": v, "domain": ".naver.com", "path": "/"} for k, v in _ck.items() if v]
                    if _add: ctx.add_cookies(_add)
                except Exception: pass
            page.goto("https://cafe.naver.com/likeusstock", wait_until="domcontentloaded", timeout=30000)
            time.sleep(1.5)
            ck_names = {c.get("name") for c in ctx.cookies() if "naver.com" in (c.get("domain") or "")}
            ok_login = ("NID_AUT" in ck_names and "NID_SES" in ck_names)
            if not ok_login:
                st["errors"].append(f"{prof}: 로그인 안 됨 (쿠키 없음)")
                st.setdefault("login_fail_profiles", []).append(prof)
                ctx.close(); pw.stop()
                continue

            for cid in pending_cids:
                authors = targets[cid]
                c = cur.setdefault(cid, {"page": 1, "seen": [], "backfill_done": False})
                if time.time() < float(c.get("auth_blocked_until") or 0):
                    st.setdefault("skipped", []).append(f"{cid}: auth_cooldown")
                    continue
                page_no = int(c.get("page") or 1)
                auth_fail = 0   # 이 페이지에서 본문 인증(401/403) 실패 건수
                got_cid = 0
                api = ("https://apis.naver.com/cafe-web/cafe-boardlist-api/v1/cafes/%s/menus/0/articles"
                       "?page=%d&pageSize=15&sortBy=LATEST&viewType=L" % (cid, page_no))
                try:
                    res = page.evaluate("""async (u) => { const r = await fetch(u, {credentials:'include'});
                        const t = await r.text(); return {s:r.status, t:t}; }""", api)
                except Exception as e:
                    msg = f"{prof}/{cid}: boardlist {e!r}"[:200]
                    st["errors"].append(msg); cafe_errs[cid].append(msg)
                    retry_cids.append(cid)
                    continue
                if res.get("s") != 200:
                    msg = f"{prof}/{cid}: boardlist HTTP {res.get('s')}"
                    st["errors"].append(msg); cafe_errs[cid].append(msg)
                    retry_cids.append(cid)
                    continue
                try:
                    j = json.loads(res["t"])
                    lst = (j.get("result") or {}).get("articleList") or []
                except Exception:
                    msg = f"{prof}/{cid}: boardlist JSON 오류"
                    st["errors"].append(msg); cafe_errs[cid].append(msg)
                    retry_cids.append(cid)
                    continue
                seen = set(c.get("seen") or [])
                matched = []
                for row in lst:
                    it = row.get("item") or {}
                    aid = it.get("articleId")
                    nick = ((it.get("writerInfo") or {}).get("nickName") or "").strip()
                    if not aid or aid in seen:
                        continue
                    _rc = int(it.get("readCount") or 0)
                    _cc = int(it.get("commentCount") or 0)
                    _lc = int(it.get("likeItCount") or it.get("likeCount") or 0)
                    _is_pop = (_rc >= 500) or (_cc >= 10) or (_lc >= 10)
                    if authors and (nick not in authors) and (not _is_pop):
                        continue
                    matched.append((aid, nick, it.get("subject") or "", it.get("writeDateTimestamp") or 0))
                for aid, nick, subj, ts_ms in matched:
                    if got >= NAVER_MAX_PER_RUN:
                        done_all = True
                        break
                    try:
                        ares = page.evaluate("""async (u) => { const r = await fetch(u, {credentials:'include'});
                            const t = await r.text(); return {s:r.status, t:t}; }""",
                            "https://apis.naver.com/cafe-web/cafe-articleapi/v2.1/cafes/%s/articles/%s" % (cid, aid))
                        if ares.get("s") != 200:
                            if ares.get("s") in (401, 403):
                                auth_fail += 1
                            msg = f"{cid}/{aid}: article HTTP {ares.get('s')}"
                            st["errors"].append(msg); cafe_errs[cid].append(msg)
                            continue
                        aj = json.loads(ares["t"])
                        art = (aj.get("result") or {}).get("article") or {}
                        body = _naver_html_to_text(art.get("contentHtml") or art.get("content") or "")
                        real_chars = len(re.sub(r"\s+", "", body))
                        if real_chars < 30:
                            seen.add(aid)
                            st.setdefault("empty", []).append({"cafe": cid, "id": aid, "nick": nick, "subject": subj[:60], "chars": real_chars})
                            continue
                        saved_body = body
                        fn = OUT / "raw" / ("naver_%s_%s.md" % (cid, aid))
                        fn.write_text(
                            "# [%s] %s\n- 카페: %s / 작성자: %s\n- 시각(ms): %s\n- 출처: https://cafe.naver.com/f-e/cafes/%s/articles/%s\n\n%s\n"
                            % (nick or "?", subj, cid, nick, ts_ms, cid, aid, saved_body[:20000]),
                            encoding="utf-8")
                        _match_text = f"{subj}\n{body}"
                        _kw_pool = list(dict.fromkeys(CONFIG["tickers"] + DEFAULT_WATCH_KEYWORDS))
                        hits = [k for k in _kw_pool if count_kw(_match_text, k) > 0]
                        # 2단: 인물 누적 노트 (감지 키워드 헤더 병합)
                        if nick:
                            ap = OUT / "authors" / ("naver_%s.md" % re.sub(r"[^0-9A-Za-z가-힣_.-]", "_", nick))
                            old = ap.read_text(encoding="utf-8") if ap.exists() else ("# 네이버카페 %s (%s)\n- 감지 키워드: 없음\n" % (nick, cid))
                            if hits:
                                m_kw = re.search(r"^(- 감지 키워드:\s*)(.+)$", old, re.M)
                                if m_kw:
                                    cur_kw = [] if m_kw.group(2).strip() == "없음" else [x.strip() for x in m_kw.group(2).split(",") if x.strip()]
                                    merged = list(dict.fromkeys(cur_kw + hits))
                                    old = old[:m_kw.start()] + m_kw.group(1) + ", ".join(merged) + old[m_kw.end():]
                            add = "- [%s] %s · %s\n" % (subj[:60], fn.name, ",".join(hits) if hits else "-")
                            if fn.name not in old:
                                _atomic_write_text(ap, old + add)
                        # 2단: 종목 누적 노트
                        for tk in hits:
                            tp = OUT / "tickers" / ("%s.md" % re.sub(r"[^0-9A-Za-z가-힣_.-]", "_", tk))
                            told = tp.read_text(encoding="utf-8") if tp.exists() else ("# 종목 누적 노트: %s\n" % tk)
                            if fn.name not in told:
                                _atomic_write_text(tp, told + ("- [네이버 %s/%s] %s · %s\n" % (cid, nick or "?", subj[:60], fn.name)))
                        seen.add(aid)
                        st["collected"].append({"cafe": cid, "id": aid, "nick": nick, "subject": subj[:60], "chars": real_chars})
                        got += 1
                        got_cid += 1
                        cafe_got[cid] = cafe_got.get(cid, 0) + 1
                        time.sleep(random.uniform(*NAVER_DELAY_RANGE))
                    except Exception as e:
                        msg = f"{cid}/{aid}: {e!r}"[:160]
                        st["errors"].append(msg); cafe_errs[cid].append(msg)
                if done_all:
                    break
                # 다음 페이지로 이동(과거글로 backfill)
                # 본문 인증 실패(401/403)만 나고 1건도 못 읽은 페이지는 커서를 넘기지 않는다.
                if auth_fail and got_cid == 0:
                    msg = "%s/%s: 커서 유지(본문 인증 실패 %d건, page %d)" % (prof, cid, auth_fail, page_no)
                    st["errors"].append(msg); cafe_errs[cid].append(msg)
                    c["seen"] = list(seen)[-4000:]
                    cur[cid] = c
                    retry_cids.append(cid)
                else:
                    if len(lst) < 15:
                        c["backfill_done"] = True
                    else:
                        c["page"] = page_no + 1
                    c["seen"] = list(seen)[-4000:]
                    cur[cid] = c
                time.sleep(random.uniform(*NAVER_DELAY_RANGE))
            ctx.close(); pw.stop()
            pending_cids = retry_cids
            if got >= NAVER_MAX_PER_RUN or not pending_cids:
                break
        except Exception as e:
            st["errors"].append(f"{prof}: {e!r}"[:200])
            try:
                ctx.close(); pw.stop()
            except Exception:
                pass
    if got == 0 and not _pf:
        got = _naver_public_fallback(targets, cur, st, cafe_got, got)
    if _naver_cafe_hold_v1() and got == 0 and st.get("login_fail_profiles"):
        # 로그인 만료 + 공개 폴백까지 0건 → 보류 진입(공개 폴백이 수집하면 보류 안 함)
        try:
            _atomic_write_text(NAVER_CURSOR, json.dumps(cur, ensure_ascii=False, indent=1))
            _atomic_write_text(NAVER_STATE, json.dumps(st, ensure_ascii=False, indent=1))
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
        return _naver_hold_enter(st)
    try:
        _atomic_write_text(NAVER_CURSOR, json.dumps(cur, ensure_ascii=False, indent=1))
        _atomic_write_text(NAVER_STATE, json.dumps(st, ensure_ascii=False, indent=1))
    except Exception:
        pass
    # 둘 다 실패한 카페 또는 전체 0건 실패 시 5-Why 1줄 기록 + 401 반복 카페 6시간 쿨다운
    failed_cids = [cid for cid, cnt in cafe_got.items() if cnt == 0 and cafe_errs.get(cid)]
    cooldown_sec = int(os.environ.get("NAVER_AUTH_COOLDOWN_SEC", "21600") or 21600)
    _auth401_cids = []
    for fcid in failed_cids:
        if any("401" in e or "403" in e or "인증 실패" in e for e in cafe_errs.get(fcid, [])):
            cur.setdefault(fcid, {"page": 1, "seen": [], "backfill_done": False})["auth_blocked_until"] = time.time() + cooldown_sec
            _auth401_cids.append(fcid)
    if _auth401_cids:
        # SKILL-TO-GATE STG-05: 401/403 만료 → 헛도는 재시도 대신 1회 중단(쿨다운) + 서킷브레이커 + Apprise 즉시 경보
        try:
            if "/home/fred9303/.hermes/scripts" not in sys.path:
                sys.path.insert(0, "/home/fred9303/.hermes/scripts")
            from zr_modules import zr_apps as _za_auth
            _za_auth.auth_circuit_alert(
                "🔐 네이버 카페 세션 만료(401/403) — 수집 6시간 중단",
                "카페 %s 수집이 인증 실패(401/403)로 %d분 중단됐어요. 쿠키를 갱신해 주세요." % (",".join(_auth401_cids[:3]), cooldown_sec // 60),
                key="auth:naver_cookie_401", blocked_until=time.time() + cooldown_sec)
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    if failed_cids:
        try:
            _atomic_write_text(NAVER_CURSOR, json.dumps(cur, ensure_ascii=False, indent=1))
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    if (got == 0 and st["errors"]) or failed_cids:
        try:
            with open(OUT / "naver_crawl_failures.log", "a", encoding="utf-8") as f:
                if got == 0 and st["errors"]:
                    f.write("%s | collected=0 | why: %s\n" % (st["ts"], "; ".join(st["errors"][:3])))
                for fcid in failed_cids:
                    f.write("%s | cafe=%s | collected=0 | why: naver_1·naver_2 모두 접근 실패(%s) → 보류\n" % (
                        st["ts"], fcid, cafe_errs[fcid][-1][:80]))
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    try:
        if "/home/fred9303/.hermes/scripts" not in sys.path:
            sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        from kv_state import record_collector_heartbeat
        record_collector_heartbeat(
            "naver_cafe", got, error="; ".join(st["errors"][:2]) if st["errors"] else None
        )
    except Exception:
        pass
    return "naver_crawl=%d (page_cursor=%s, err=%d)" % (got, {k: v.get("page") for k, v in cur.items()}, len(st["errors"]))

def run():
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    collected = []
    def _fetch_threads_text(handle: str):
        url = f"https://www.threads.com/@{handle}"
        try:
            from scrapling.fetchers import DynamicFetcher
            page = DynamicFetcher.fetch(url, headless=True, timeout=20000)
            raw_txt = page.get_all_text() if hasattr(page, "get_all_text") else ""
            ui_skip = {
                "Threads", "Say more", "Home", "Create", "New thread", "Search",
                "Messages", "Notifications", "Activity", "Profile", "Insights",
                "Log in", "More", "Back", "Replies", "Media", "Reposts", handle,
            }
            kept = []
            for ln in raw_txt.splitlines():
                s = ln.strip()
                if not s or s in ui_skip or len(s) < 4:
                    continue
                kept.append(s)
            body = "\n".join(kept)[:15000]
            if len(body) >= 80:
                return body, "scrapling"
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
        req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
        html = urllib.request.urlopen(req, timeout=8).read().decode("utf-8", errors="replace")
        _atomic_write_text(OUT / "raw" / f"threads_{handle}.html", html[:120000])
        m = re.search(r'<meta[^>]+(?:property|name)="og:description"[^>]+content="([^"]*)"', html)
        desc = html_lib.unescape(m.group(1))[:200] if m else ""
        return desc, "urllib"

    for h in CONFIG["threads"]:
        url = f"https://www.threads.com/@{h}"
        try:
            body, mode = _fetch_threads_text(h)
            hits = [t for t in CONFIG["tickers"] + DEFAULT_WATCH_KEYWORDS if count_kw(body, t) > 0]
            hits = list(dict.fromkeys(hits))
            md_txt = (
                f"# Threads @{h} ({now} · {mode})\n"
                f"- 감지 키워드: {', '.join(hits) if hits else '없음'}\n"
                f"- 출처: {url}\n\n"
                f"## 최근 글 본문\n{body}\n"
            )
            _atomic_write_text(OUT / "authors" / f"threads_{h}.md", md_txt)
            if EXT_FEEDS.is_dir():
                _atomic_write_text(EXT_FEEDS / f"threads_{h}_latest.md", md_txt)
            collected.append((h, len(body), hits))
        except Exception as e:
            collected.append((h, 0, [str(e)[:30]]))
    (OUT / "00_복리수집_최신.md").write_text(
        f"# 0토큰 3단 복리 수집 현황 ({now})\n\n" +
        "\n".join(f"- **@{h}**: {sz}B / 키워드 {hits}" for h, sz, hits in collected) + "\n",
        encoding="utf-8",
    )
    try:
        if "/home/fred9303/.hermes/scripts" not in sys.path:
            sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        from kv_state import record_collector_heartbeat
        threads_ok = sum(1 for _, sz, _ in collected if sz > 0)
        record_collector_heartbeat(
            "threads", threads_ok, error=None if threads_ok > 0 else "threads_0_bytes"
        )
    except Exception:
        pass
    nas_res = index_nas_invest_archive()
    naver_res = naver_crawl_collect() if NAVER_CRAWL_V1 else "NAVER_CRAWL_V1=0"
    card_res = build_agreement_conflict_card()
    print("SOCIAL_OK:", collected, nas_res, card_res, naver_res)


def selftest():
    """261228 구조개선-44: 공개 우선/보류(세션 만료) 로직 회귀 검사. 부작용 없음(임시 파일만)."""
    import tempfile as _tf
    # 1) 롤백 스위치 2종: 기본 켜짐, "0" 이면 꺼짐
    assert _naver_cafe_hold_v1() is True
    assert _naver_public_first_on() is True
    _old_h = os.environ.get("NAVER_CAFE_HOLD_V1")
    _old_p = os.environ.get("NAVER_PUBLIC_FIRST_V1")
    os.environ["NAVER_CAFE_HOLD_V1"] = "0"
    os.environ["NAVER_PUBLIC_FIRST_V1"] = "0"
    try:
        assert _naver_cafe_hold_v1() is False
        assert _naver_public_first_on() is False
    finally:
        for _k, _v in (("NAVER_CAFE_HOLD_V1", _old_h), ("NAVER_PUBLIC_FIRST_V1", _old_p)):
            if _v is None:
                os.environ.pop(_k, None)
            else:
                os.environ[_k] = _v
    # 2) 쿠키 지문 비교: 같은 지문만 True (mtime/sha 변경 감지)
    _fp = {"exists": True, "mtime": 1700000000, "size": 120, "sha256_12": "abc123def456"}
    assert _naver_fp_equal(_fp, dict(_fp)) is True
    assert _naver_fp_equal(_fp, dict(_fp, mtime=1700000001)) is False
    assert _naver_fp_equal(_fp, dict(_fp, sha256_12="000000000000")) is False
    assert _naver_fp_equal(_fp, None) is False
    # 3) 보류 상태 읽기/쓰기 왕복 (임시 경로로 바꿔 실제 상태 파일은 안 건드림)
    _st_old, _ck_old = NAVER_CAFE_HOLD_STATE, NAVER_COOKIE_FILE
    _td = _tf.mkdtemp(prefix="zsc_selftest_")
    try:
        globals()["NAVER_CAFE_HOLD_STATE"] = Path(_td) / "hold.json"
        _d = {"held": True, "since": "2026-12-28T00:00:00+09:00", "fingerprint": _fp}
        _naver_hold_write(_d)
        assert _naver_hold_read() == _d
        # 4) 쿠키 준비 판정: NID_AUT·NID_SES 둘 다 있어야 True
        _ck = Path(_td) / "cookies.json"
        globals()["NAVER_COOKIE_FILE"] = _ck
        _ck.write_text(json.dumps({"NID_AUT": "", "NID_SES": ""}), encoding="utf-8")
        assert _naver_cookie_ready() is False
        _ck.write_text(json.dumps({"NID_AUT": "x", "NID_SES": "y"}), encoding="utf-8")
        assert _naver_cookie_ready() is True
        assert _naver_cookie_fp().get("exists") is True
    finally:
        globals()["NAVER_CAFE_HOLD_STATE"] = _st_old
        globals()["NAVER_COOKIE_FILE"] = _ck_old
        for _f in os.listdir(_td):
            try:
                os.remove(os.path.join(_td, _f))
            except Exception:
                pass
        try:
            os.rmdir(_td)
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
    # 5) 본문 정리: 제로폭 문자 제거
    assert "\u200b" not in _clean_naver_body("가\u200b나\ufeff다")
    print("SELFTEST OK")
    return 0


if __name__ == "__main__":
    if "--selftest" in sys.argv:
        raise SystemExit(selftest())
    import atexit as _zr_atexit, sys as _zr_sys

    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_social_compound', 1, True)
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    run()
