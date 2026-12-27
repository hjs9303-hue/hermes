#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""미리 준비해요 — 지우님 습관을 배워서 시키기 전에 준비해 둡니다 (지우님 #261212-210).

한 줄: 큐 티켓과 음악·공부 자료를 읽어 지우님이 무엇을 언제 몰아서 시키는지 배우고,
그 시간대가 오면 "시키기 전에" 쓸 수 있는 카드(목록·순서·명령 한 줄)를 만들어 둡니다.

쓰는 법:
  python3 ~/.hermes/scripts/prepare_ahead.py learn              # 습관 다시 배우기
  python3 ~/.hermes/scripts/prepare_ahead.py rules              # 규칙 보기
  python3 ~/.hermes/scripts/prepare_ahead.py status             # 오늘 준비한 것·다음 시간
  python3 ~/.hermes/scripts/prepare_ahead.py tick               # 타이머가 30분마다 부름
  python3 ~/.hermes/scripts/prepare_ahead.py tick --dry-run     # 파일 안 쓰고 미리보기
  python3 ~/.hermes/scripts/prepare_ahead.py tick --force       # 시간대 무시하고 지금 준비
  python3 ~/.hermes/scripts/prepare_ahead.py tick --only lyrics_sync

안전 규칙 (지우님 지시 그대로):
  - 준비만 해요. 실행은 지우님이 시킬 때 해요. (돈 쓰기·삭제·계정 변경 없음)
  - 큐 티켓을 옮기거나 지우지 않아요. 읽기만 해요.
  - 비밀 파일(토큰·비밀번호)·금지 경로(/mnt/nas_10tb/인우/ 등)는 열지 않아요.
  - 준비물은 공유/미리준비/날짜/ 아래에만 써요. NAS가 끊기면 ~/.hermes/reports/prepare_ahead/.

정본: 공유/미리준비_규칙.json · 공유/미리준비_패턴.json · 공유/미리준비_상태.json
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.request
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

KST = ZoneInfo("Asia/Seoul")
SHARE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
QUEUE = SHARE / "백로그_큐"
READY_ROOT = SHARE / "미리준비"
RULES_JSON = SHARE / "미리준비_규칙.json"
RULES_MD = SHARE / "미리준비_규칙.md"
PATTERN_JSON = SHARE / "미리준비_패턴.json"
PATTERN_MD = SHARE / "미리준비_패턴.md"
STATE_JSON = SHARE / "미리준비_상태.json"
LOG_MD = SHARE / "미리준비_기록.md"
CACHE_JSON = Path.home() / ".hermes/state/prepare_ahead_tickets.json"
# 261227 슬롯3 NAS 핫경로·연비2차: 티켓 캐시는 슬림본(7필드, -48%)을 읽고 쓴다.
CACHE_SLIM = Path.home() / ".hermes/state/prepare_ahead_tickets_slim.json"
META_CACHE = Path.home() / ".hermes/state/prepare_ahead_tickets_meta.json"
STUDY_CACHE = Path.home() / ".hermes/state/prepare_ahead_study_cache.json"
FALLBACK = Path.home() / ".hermes/reports/prepare_ahead"
MUSIC_META = Path("/mnt/nas_10tb/music/music_metadata.json")
LYRICS_STATE = Path("/mnt/nas_10tb/music/lyrics_offset_bulk_state.json")
STUDY = Path("/mnt/nas_10tb/hermes/01_부산교통공사_운전직")
BACKLOG = "http://127.0.0.1:8082/api/backlog"
SNAPSHOT = Path.home() / ".hermes/services/runtime/dashboard/hot_cache/backlog_snapshot.json"
SOURCE = "pickle_2"
CACHE_TTL_MIN = 30      # 티켓 목록을 다시 훑는 주기 (30분이면 장부가 충분히 새로워요)
PATTERN_TTL_H = 12      # 습관을 다시 배우는 주기
MAX_PER_TICK = 3
KEEP_DAYS = 14          # 오래된 준비물은 지우지 않고 두되, 상태에서만 뺌

OWNER_KR = {"keyring": "키링", "keyring_2": "키링2", "keyring_3": "키링3", "pickle": "피클", "pickle_2": "피클2",
            "pickle_3": "피클3", "muse": "뮤즈", "hermes": "헤르메스", "queing": "큐잉", "gemini": "제미나이", "any": "공용"}
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
WEEKDAY_KR = {"mon": "월", "tue": "화", "wed": "수", "thu": "목", "fri": "금", "sat": "토", "sun": "일"}

# 지우님이 반복해서 말하는 아픈 곳 (티켓 제목에서 찾아요)
PAIN_PATTERNS = [
    ("가사 싱크", r"가사|싱크|lyrics"),
    ("안 됨·고장", r"안 ?(?:됨|돼|되|나와|맞|보이|들|열|움직|떠)"),
    ("검은 화면·멈춤", r"검은 ?화면|멈춤|멈춰|먹통|무한로딩|로딩만"),
    ("없음·누락", r"없어|없음|누락|빠졌|빠진"),
    ("느림·버벅", r"느려|느린|버벅|지연|느리"),
    ("오류·깨짐", r"오류|에러|깨짐|깨져|깨진|실패|튕")]
# 공부 이야기인지 가려내는 말 (다리·큐 얘기와 섞이지 않게)
STUDY_RE = r"공부|NCS|기출|오답|암기|학습|법령|개념|모의고사|CBT|610제|문제 ?은행|수험|단어장|3역학|면접"
STUDY_EXCLUDE_RE = r"투자|주식|시세|백테스트|포트폴리오|ETF|퀀트|FinRL|무한매수|리밸런싱|설치|다운로드|대시보드|모듈 ?분리"

TOPICS = {
    "공부·시험": r"공부|시험|문제|NCS|기출|오답|암기|학습|강의|단어|법령|개념|모의고사|CBT",
    "음악": r"음악|노래|가사|싱크|앨범|재생목록",
    "투자": r"투자|주식|시세|백테스트|포트폴리오|ETF|무한매수|리밸런싱",
    "대시보드·앱": r"대시보드|웹앱|화면|앱|카드|디자인|UI|UX",
    "큐·에이전트": r"에이전트|큐|티켓|다리|브리지|자동|워커",
    "백업·정리": r"백업|정리|삭제|중복|용량",
    "브리핑·보고": r"브리핑|아침|보고|결산",
}

DEFAULT_RULES = [
    {
        "key": "queue_burst",
        "title": "저녁 지시 대비 카드",
        "windows": [{"days": WEEKDAYS, "from": 16, "to": 18}],
        "every": "day",
        "job": "queue_pressure",
        "why": "지우님은 저녁에 지시를 몰아서 냅니다 — 지금까지 티켓이 19시대 78건, 20시대 35건으로 가장 많아요.",
        "what": "대기·진행중을 미리 세어 두고, 오래 묶인 것과 다음에 할 3건을 카드로 준비합니다.",
    },
    {
        "key": "repeat_complaint",
        "title": "같은 불평 반복 정리",
        "windows": [{"days": WEEKDAYS, "from": 12, "to": 15}],
        "every": "day",
        "job": "repeat_complaints",
        "why": "지우님은 같은 아픈 곳(가사 싱크·검은 화면·안 됨)을 여러 번 말합니다 — 14시대 티켓이 70건으로 두 번째로 많아요.",
        "what": "티켓 제목에서 같은 불평을 모아 세고, 세 번 듣기 전에 고칠 3건을 순서와 함께 준비합니다.",
    },
    {
        "key": "weekend_study",
        "title": "주말 공부 준비",
        "windows": [{"days": ["fri"], "from": 15, "to": 23}, {"days": ["sat"], "from": 6, "to": 10}],
        "every": "week",
        "job": "weekend_study",
        "why": "금요일 저녁·토요일 아침이면 주말에 볼 공부 자료를 미리 챙겨 두면 좋습니다 (지우님 예시 그대로).",
        "what": "이번 주 새로 들어온 학습 자료와 아직 안 끝난 학습 티켓을 모아 주말 3블록으로 나눠 준비합니다.",
    },
    {
        "key": "lyrics_sync",
        "title": "새 노래 가사 싱크 준비",
        "windows": [{"days": WEEKDAYS, "from": 9, "to": 11}],
        "every": "day",
        "job": "lyrics_prep",
        "why": "새 노래가 들어오면 가사 싱크를 미리 재 두면 '싱크 안 맞아요' 티켓이 줄어요 (지우님 예시 그대로).",
        "what": "음악 장부에서 아직 오프셋이 안 적힌 곡을 세고, 우선 잴 20곡과 명령 한 줄을 준비합니다.",
    }]


# ---------------------------------------------------------------- 기본 도구
def now():
    return datetime.now(KST)


def now_iso():
    return now().strftime("%Y-%m-%dT%H:%M:%S+09:00")


def parse_ts(ts):
    """'2026-12-15 09:00' 처럼 생략된 시각도 받아요."""
    txt = str(ts or "").strip().replace(" ", "T")[:19]
    for fmt, size in (("%Y-%m-%dT%H:%M:%S", 19), ("%Y-%m-%dT%H:%M", 16), ("%Y-%m-%d", 10)):
        try:
            return datetime.strptime(txt[:size], fmt).replace(tzinfo=KST)
        except Exception:
            continue
    return None


def read_json(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def write_json(path, data, compact=False):
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(path.suffix + ".tmp")
        if compact:
            text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
        else:
            text = json.dumps(data, ensure_ascii=False, indent=2)
        tmp.write_text(text + "\n", encoding="utf-8")
        tmp.replace(path)
        return True
    except Exception:
        return False


def _hotpath_cache_on():
    """NAS_HOTPATH_CACHE_V1=0 이면 슬림 캐시·목록 캐시를 끄고 예전처럼 전체를 읽는다(롤백)."""
    return os.environ.get("NAS_HOTPATH_CACHE_V1", "1").strip().lower() not in ("0", "false", "off", "no", "")


def _env_int(name, default):
    try:
        return int(os.environ.get(name, str(default)) or default)
    except (TypeError, ValueError):
        return default


def write_text(path, text):
    """NAS가 끊겨도 준비물을 잃지 않게, 실패하면 집 쪽으로 대신 씁니다."""
    path = Path(path)
    for target in (path, FALLBACK / path.name):
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            tmp = target.with_suffix(target.suffix + ".tmp")
            tmp.write_text(text, encoding="utf-8")
            tmp.replace(target)
            return str(target)
        except Exception:
            continue
    return ""


def read_meta(path):
    """머리말만 읽는다 — 전체 파일(수십 KB) 대신 앞 8KB만 읽는다(같은 결과)."""
    try:
        with open(path, "rb") as fh:
            raw = fh.read(8192)
    except Exception:
        return {}
    head = raw.decode("utf-8", "replace")[:2000]
    m = re.match(r"^---\n(.*?)\n---\n", head, re.S)
    meta = {}
    if m:
        for line in m.group(1).splitlines():
            if ":" in line:
                k, v = line.split(":", 1)
                meta[k.strip()] = v.split("#")[0].strip().strip('"').strip("'")
    if not meta.get("title"):
        body = raw.decode("utf-8", "replace")
        if not any(l.startswith("# ") for l in body.splitlines()):
            # 앞 8KB에 못 찾았을 때만 예전처럼 전체를 읽는다
            try:
                body = Path(path).read_text(encoding="utf-8", errors="replace")
            except Exception:
                pass
        for line in body.splitlines():
            if line.startswith("# "):
                meta["title"] = line[2:].strip()
                break
    return meta


# ---------------------------------------------------------------- 읽기: 티켓
_META_KEYS = ("id", "title", "owner", "created", "resume_after", "prio")


def scan_tickets():
    """대기·진행중·완료·보류 티켓의 머리말만 읽어 목록을 만듭니다 (읽기 전용).

    261227 슬롯3 NAS 핫경로: ① 네 폴더만 곧바로 glob(전체 **/*.md 216ms → 48ms)
    ② 파일마다 전체가 아니라 앞 8KB만 읽기 ③ mtime·size 지문 캐시로 안 바뀐 티켓은 다시 안 연다.
    롤백: NAS_HOTPATH_CACHE_V1=0 (지문 캐시를 끄고 매번 머리말을 읽는다).
    """
    paths = []
    for col in ("대기", "진행중", "완료", "보류"):
        d = QUEUE / col
        if d.is_dir():
            paths.extend(d.glob("**/*.md"))
    paths.sort(key=lambda p: str(p))
    hot = _hotpath_cache_on()
    meta_cache = read_json(META_CACHE, {}) if hot else {}
    new_cache = {}
    items = []
    for p in paths:
        if ".bak" in p.name or p.name.startswith("."):
            continue
        if hot:
            sp = str(p)
            try:
                st = p.stat()
                sig = [int(st.st_mtime), st.st_size]
            except OSError:
                continue
            ce = meta_cache.get(sp)
            if ce and isinstance(ce, list) and len(ce) == 3 and ce[0] == sig[0] and ce[1] == sig[1] and isinstance(ce[2], list):
                m = dict(zip(_META_KEYS, ce[2]))
                vals = ce[2]
            else:
                m = read_meta(p)
                vals = [m.get(k) or "" for k in _META_KEYS]
            new_cache[sp] = [sig[0], sig[1], vals]
        else:
            m = read_meta(p)
        if not m.get("id"):
            continue
        item = {
            "id": m.get("id"),
            "col": p.relative_to(QUEUE).parts[0],
            "title": (m.get("title") or "").strip(),
            "owner": (m.get("owner") or "any").lower(),
            "created": m.get("created") or "",
            "resume_after": m.get("resume_after") or "",
            "prio": m.get("prio") or "",
        }
        if not hot:
            item["source"] = m.get("source") or ""
            item["claimed_at"] = m.get("claimed_at") or ""
            item["completed_at"] = m.get("completed_at") or ""
        items.append(item)
    if hot:
        write_json(META_CACHE, new_cache, compact=True)
    return items


def tickets(refresh=False):
    hot = _hotpath_cache_on()
    cached = {}
    for cp in ((CACHE_SLIM, CACHE_JSON) if hot else (CACHE_JSON,)):
        cached = read_json(cp, {})
        if cached.get("items"):
            break
    fresh = False
    ts = parse_ts(cached.get("ts") or "")
    if ts and (now() - ts).total_seconds() < CACHE_TTL_MIN * 60:
        fresh = True
    if cached.get("items") and fresh and not refresh:
        return cached["items"]
    items = scan_tickets()
    if items:
        if hot:
            # 연비2차 슬림본(읽는 7필드만) — 이 파일이 곧 살아있는 캐시가 된다.
            keep = ("id", "col", "title", "owner", "created", "resume_after", "prio")
            out = [{k: (it.get(k) or "") for k in keep} for it in items]
            write_json(CACHE_SLIM, {"ts": now_iso(), "count": len(items), "items": out}, compact=True)
        else:
            write_json(CACHE_JSON, {"ts": now_iso(), "count": len(items), "items": items})
        return items
    return cached.get("items") or []


# 261227-TOOLS-81-100-TOP6-WIRE #95: /api/backlog 대형 JSON(실측 약 635KB) → jq 스트리밍 필터로
#   준비 계산에 쓰는 필드만 남긴다(출력 바이트·파싱 메모리 축소).
#   롤백: JSON_SLIM_WIRE_V1=0 → 예전처럼 통째로 json.load.
_BACKLOG_SLIM_JQ = (
    '{ok, ts, counts, columns: [(.columns // [])[] | {key, title, items: [(.items // [])[] | '
    '{id, title, owner, owner_kr, priority, priority_kr, status, status_kr, where, agent, est, created, '
    'source, kind, verify, blocked_at, resume_after, decision_owner, hold_reason, size, project, '
    'claimed_by, claimed_at, display_id, display_name, retry_count}]}]}'
)


def fetch_backlog():
    try:
        with urllib.request.urlopen(BACKLOG, timeout=12) as r:
            raw = r.read().decode("utf-8", errors="replace")
        if os.environ.get("JSON_SLIM_WIRE_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
            try:
                import json_slim as _json_slim
                _sl = _json_slim.slim_text(raw, jq_filter=_BACKLOG_SLIM_JQ)
                if _sl.get("ok") and (_sl.get("out") or "").strip():
                    _slim = json.loads(_sl["out"])
                    if isinstance(_slim, dict) and _slim.get("ok"):
                        return _slim
            except Exception:
                pass
        d = json.loads(raw)
        if isinstance(d, dict) and d.get("ok"):
            return d
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return read_json(SNAPSHOT, {})


def col_items(backlog, key):
    for c in backlog.get("columns") or []:
        if isinstance(c, dict) and c.get("key") == key:
            return c.get("items") or []
    return []


# ---------------------------------------------------------------- 습관 배우기
def learn(items=None):
    items = items if items is not None else tickets()
    by_hour, by_day, by_date = {}, {}, {}
    tops = {k: 0 for k in TOPICS}
    pains = {name: [] for name, _ in PAIN_PATTERNS}
    for t in items:
        dt = parse_ts(t.get("created") or "")
        if not dt:
            continue
        by_hour[dt.hour] = by_hour.get(dt.hour, 0) + 1
        wd = WEEKDAYS[dt.weekday()]
        by_day[wd] = by_day.get(wd, 0) + 1
        d = dt.strftime("%Y-%m-%d")
        by_date[d] = by_date.get(d, 0) + 1
        title = t.get("title") or ""
        for name, pat in TOPICS.items():
            if re.search(pat, title):
                tops[name] += 1
        for name, pat in PAIN_PATTERNS:
            if re.search(pat, title):
                pains[name].append({"id": t.get("id"), "title": title[:70], "created": t.get("created")})

    total = sum(by_hour.values())
    peak = sorted(by_hour.items(), key=lambda kv: -kv[1])[:4]
    notes = []
    if peak:
        notes.append("티켓이 가장 많이 생긴 시간: " + ", ".join(f"{h}시대 {n}건" for h, n in peak))
    if by_day:
        top_day = max(by_day.items(), key=lambda kv: kv[1])
        notes.append(f"{WEEKDAY_KR.get(top_day[0], top_day[0])}요일이 가장 많아요 ({top_day[1]}건)")
    pattern = {
        "generated_at": now_iso(),
        "tickets_total": total,
        "first_ticket": min([t.get("created") for t in items if t.get("created")] or [""]),
        "by_hour": {str(k): v for k, v in sorted(by_hour.items())},
        "by_weekday": by_day,
        "by_date": dict(sorted(by_date.items())),
        "peak_hours": [{"hour": h, "count": n} for h, n in peak],
        "topics": dict(sorted(tops.items(), key=lambda kv: -kv[1])),
        "pains": {k: {"count": len(v), "samples": v[-5:]} for k, v in pains.items() if v},
        "notes": notes,
    }
    write_json(PATTERN_JSON, pattern)
    write_text(PATTERN_MD, pattern_markdown(pattern))
    return pattern


def pattern_markdown(p):
    lines = ["# 지우님 습관 노트 (미리 준비해요 · #261212-210)", "",
             f"- 마지막으로 배운 때: {p.get('generated_at')}",
             f"- 배운 재료: 티켓 {p.get('tickets_total')}건 (첫 티켓 {str(p.get('first_ticket'))[:10]})",
             "", "## 언제 지시가 몰리나", ""]
    hours = sorted(((int(h), n) for h, n in (p.get("by_hour") or {}).items()))
    mx = max([n for _, n in hours] or [1])
    for h, n in hours:
        bar = "█" * max(1, round(n / mx * 24))
        lines.append(f"- {h:02d}시 {n:3d}건 {bar}")
    lines += ["", "## 요일", ""]
    for wd in WEEKDAYS:
        n = (p.get("by_weekday") or {}).get(wd)
        if n:
            lines.append(f"- {WEEKDAY_KR[wd]} {n}건")
    lines += ["", "## 무슨 얘기를 많이 하나", ""]
    for k, v in (p.get("topics") or {}).items():
        lines.append(f"- {k}: {v}건")
    lines += ["", "## 반복해서 말하는 아픈 곳", ""]
    for k, v in (p.get("pains") or {}).items():
        lines.append(f"- {k}: {v.get('count')}건")
    if p.get("notes"):
        lines += ["", "## 한 줄", ""] + [f"- {n}" for n in p["notes"]]
    lines += ["", "이 노트는 큐 티켓 제목·시각만 보고 만듭니다. 사람에 대한 추측은 적지 않아요.", ""]
    return "\n".join(lines)


def ensure_pattern(force=False):
    p = read_json(PATTERN_JSON, {})
    ts = parse_ts(p.get("generated_at") or "")
    if force or not ts or (now() - ts).total_seconds() > PATTERN_TTL_H * 3600:
        p = learn()
    return p


# ---------------------------------------------------------------- 규칙
def load_rules():
    data = read_json(RULES_JSON, None)
    if not isinstance(data, list) or not data:
        write_json(RULES_JSON, DEFAULT_RULES)
        write_text(RULES_MD, rules_markdown(DEFAULT_RULES))
        return DEFAULT_RULES
    return [r for r in data if isinstance(r, dict) and r.get("key")]


def rules_markdown(rules):
    lines = ["# 미리 준비 규칙 (지우님이 고칠 수 있어요)", "",
             "각 규칙은 `언제 볼지` + `무엇을 준비할지` + `왜 그렇게 배웠는지`로 되어 있어요.",
             "`공유/미리준비_규칙.json`을 고치면 다음 점검부터 그대로 따라요. (규칙을 지워도 큐 티켓은 그대로예요.)",
             "", "| 규칙 | 언제 | 주기 | 무엇을 준비하나 |", "|---|---|---|---|"]
    for r in rules:
        wins = []
        for w in r.get("windows") or [{"days": r.get("days") or [], "from": r.get("from"), "to": r.get("to")}]:
            days = "/".join(WEEKDAY_KR.get(d, d) for d in (w.get("days") or []))
            wins.append(f"{days} {w.get('from')}~{w.get('to')}시")
        every = "매일" if r.get("every") == "day" else "주 1회" if r.get("every") == "week" else r.get("every")
        lines.append(f"| {r.get('title')} (`{r.get('key')}`) | {', '.join(wins)} | {every} | {r.get('what')} |")
    lines += ["", "## 왜 이 규칙인가", ""]
    for r in rules:
        lines.append(f"- **{r.get('title')}** — {r.get('why')}")
    lines += ["", "## 지키는 선", "",
              "- 준비만 합니다. 돈 쓰기·삭제·계정 바꾸기는 이 도구가 하지 않습니다.",
              "- 큐 티켓을 옮기거나 지우지 않습니다. 읽기만 합니다.",
              "- 비밀 파일·금지 경로(`/mnt/nas_10tb/인우/`)는 열지 않습니다.", ""]
    return "\n".join(lines)


def in_window(rule, dt):
    for w in rule.get("windows") or [{"days": rule.get("days") or [], "from": rule.get("from"), "to": rule.get("to")}]:
        days = w.get("days") or []
        if days and WEEKDAYS[dt.weekday()] not in days:
            continue
        lo, hi = w.get("from"), w.get("to")
        if isinstance(lo, int) and isinstance(hi, int) and lo <= dt.hour <= hi:
            return w
    return None


def period_key(rule, dt):
    if rule.get("every") == "week":
        return dt.strftime("%G-W%V")
    if rule.get("every") == "month":
        return dt.strftime("%Y-%m")
    return dt.strftime("%Y-%m-%d")


# ---------------------------------------------------------------- 준비 작업들
def owner_kr(t):
    return OWNER_KR.get(t.get("owner") or "any", t.get("owner") or "any")


def when_txt(t):
    return str(t.get("created") or "")[:16].replace("T", " ")


def tid(t):
    """티켓 번호. 앞머리가 깨진 티켓은 파일명에서 번호를 꺼내요."""
    if t.get("id"):
        return t.get("id")
    m = re.search(r"(\d{6}-\d+)", str(t.get("file") or t.get("title") or ""))
    return m.group(1) if m else "(번호 없음)"


def locked_ids(dt, items):
    """resume_after가 아직 안 지난 티켓 — 지우님이 '건드리지 말라'고 잠근 것."""
    out = set()
    for t in items:
        ra = t.get("resume_after") or ""
        if not ra:
            continue
        when = parse_ts(ra) or parse_ts(str(ra).replace(" ", "T"))
        if when and when > dt:
            out.add(t.get("id"))
    return out


def job_queue_pressure(ctx):
    items = ctx["tickets"]
    locked = locked_ids(ctx["now"], items)
    wait = [t for t in items if t["col"] == "대기" and t.get("id") not in locked]
    doing = [t for t in items if t["col"] == "진행중"]
    hold = [t for t in items if t["col"] == "보류"]
    locked_wait = [t for t in items if t["col"] == "대기" and t.get("id") in locked]
    by_owner = {}
    for t in wait:
        o = owner_kr(t)
        by_owner[o] = by_owner.get(o, 0) + 1
    old = sorted(wait, key=lambda t: str(t.get("created") or ""))[:5]
    slow = []
    for t in wait + doing:
        dt = parse_ts(t.get("created") or "")
        if dt and (ctx["now"] - dt).total_seconds() > 2 * 3600:
            slow.append((int((ctx["now"] - dt).total_seconds() // 3600), t))
    slow.sort(key=lambda x: -x[0])
    owners = ", ".join(f"{k} {v}" for k, v in sorted(by_owner.items(), key=lambda kv: -kv[1])[:6]) or "없음"

    def order(t):
        try:
            pr = int(t.get("prio") or 9)
        except (TypeError, ValueError):
            pr = 9
        return (pr, str(t.get("created") or ""))

    next3 = sorted(wait, key=order)[:3]
    lines = ["## 오늘 큐 상태", "",
             f"- 대기 {len(wait)}건 · 진행중 {len(doing)}건 · 보류 {len(hold)}건"
             + (f" · 잠근 티켓 {len(locked_wait)}건은 따로 뺐어요" if locked_wait else ""),
             f"- 기다리는 사람: {owners}",
             f"- 2시간 넘게 묶인 티켓: {len(slow)}건"]
    if old:
        lines += ["", "## 가장 오래 기다린 5건", ""]
        for t in old:
            lines.append(f"- [{tid(t)}] {str(t.get('title'))[:48]} · {when_txt(t)} · {owner_kr(t)}")
    if next3:
        lines += ["", "## 지시가 오면 이 3건부터", ""]
        for t in next3:
            lines.append(f"- [{tid(t)}] {str(t.get('title'))[:48]} · 급함 {t.get('prio')} · {owner_kr(t)}")
    if locked_wait:
        lines += ["", "## 잠근 것 (지우님이 풀 때까지 안 건드림)", ""]
        for t in locked_wait[:5]:
            lines.append(f"- [{tid(t)}] {str(t.get('title'))[:44]} · {t.get('resume_after')}부터")
    summary = (f"지금 대기 {len(wait)}건·진행중 {len(doing)}건, 2시간 넘게 묶인 것 {len(slow)}건. "
               f"지시가 몰리기 전에 다음 3건을 미리 골라 뒀어요.")
    return {"title": "저녁 지시 대비", "summary": summary, "lines": lines,
            "exec": "지시가 오면 위 3건 중 하나를 `queue_board.py claim --id <ID> --who <이름>`으로 집으면 됩니다. (선점은 지시 후에)"}


def job_repeat_complaints(ctx):
    p = ctx["pattern"]
    pains = sorted(((k, v.get("count", 0), v.get("samples") or []) for k, v in (p.get("pains") or {}).items()),
                   key=lambda x: -x[1])
    repeat = [x for x in pains if x[1] >= 2]
    # 같은 제목이 두 번 올라온 것도 '같은 말 반복'이에요
    norm = {}
    for t in ctx["tickets"]:
        title = (t.get("title") or "").strip()
        key = re.sub(r"[\s\(\)\[\]\{\}\.,·\-_/0-9]+", "", title)
        if len(key) < 6:
            continue
        norm.setdefault(key, []).append(t)
    dup = [(k, v) for k, v in norm.items() if len(v) >= 2]
    dup.sort(key=lambda kv: -len(kv[1]))

    lines = ["## 같은 말을 두 번 이상 하신 것", ""]
    if not repeat and not dup:
        lines.append("- 오늘은 눈에 띄는 반복이 없어요.")
    for name, n, samples in repeat[:5]:
        lines.append(f"- **{name}** {n}건")
        for s in samples[-2:]:
            lines.append(f"    - [{s.get('id')}] {str(s.get('title'))[:52]} ({str(s.get('created'))[:10]})")
    if dup:
        lines += ["", "## 똑같은 제목으로 다시 올라온 일", ""]
        for k, items in dup[:5]:
            lines.append(f"- {items[0].get('title')[:50]} — {len(items)}번 ({', '.join(str(i.get('created'))[:10] for i in items[:4])})")
    first3 = repeat[:3]
    if first3:
        lines += ["", "## 세 번 듣기 전에 고칠 순서 (내 제안)", ""]
        for i, (name, n, samples) in enumerate(first3, 1):
            last = samples[-1] if samples else {}
            lines.append(f"{i}. {name} ({n}건) — 마지막 지적 [{last.get('id')}] {str(last.get('title'))[:40]}")
    summary = ("같은 불평이 반복되는 곳: " + (", ".join(f"{n}({c}건)" for n, c, _ in repeat[:3]) or "특이 반복 없음")
               + (f" · 똑같은 제목 재접수 {len(dup)}묶음" if dup else "") + ".")
    return {"title": "같은 불평 반복 정리", "summary": summary, "lines": lines,
            "exec": "고칠 순서대로 티켓을 새로 파거나, 이미 열린 티켓에 '반복됨' 한 줄만 붙이면 됩니다. (티켓 생성·수정은 지시 후에)"}


def study_md_files():
    """STUDY 아래 .md 파일 (mtime, 경로) 목록.
    NAS CIFS rglob 은 2.3~2.6초 — NVMe TTL 캐시(기본 6시간)로 줄인다.
    롤백: NAS_HOTPATH_CACHE_V1=0 (예전 rglob 그대로)."""
    if not _hotpath_cache_on():
        out = []
        for p in sorted(STUDY.rglob("*.md")):
            try:
                out.append((p.stat().st_mtime, p))
            except OSError:
                continue
        return out
    ttl = _env_int("NAS_HOTPATH_STUDY_TTL_SEC", 21600)
    c = read_json(STUDY_CACHE, {})
    ts = parse_ts(c.get("ts") or "")
    if c.get("root") == str(STUDY) and isinstance(c.get("files"), list) and ts \
            and (now() - ts).total_seconds() < ttl:
        return [(float(mt), Path(p)) for p, mt in c["files"]]
    files = []
    for dp, _dns, fns in os.walk(STUDY):
        for fn in fns:
            if not fn.endswith(".md"):
                continue
            p = os.path.join(dp, fn)
            try:
                files.append([p, os.stat(p).st_mtime])
            except OSError:
                continue
    if files:
        write_json(STUDY_CACHE, {"ts": now_iso(), "root": str(STUDY), "count": len(files), "files": files}, compact=True)
    return [(float(mt), Path(p)) for p, mt in files]


def job_weekend_study(ctx):
    week_ago = ctx["now"].timestamp() - 7 * 86400
    recent = []
    for mtime, p in study_md_files():
        if mtime >= week_ago:
            recent.append((mtime, p))
    recent.sort(key=lambda x: -x[0])
    study_wait = [t for t in ctx["tickets"]
                  if t.get("col") in ("대기", "진행중")
                  and re.search(STUDY_RE, t.get("title") or "")
                  and not re.search(STUDY_EXCLUDE_RE, t.get("title") or "")]
    lines = ["## 이번 주 새로 들어온 학습 자료", "",
             f"- 7일 안에 새로 생기거나 고친 학습 문서: **{len(recent)}개**"]
    for ts, p in recent[:12]:
        lines.append(f"    - {p.name} ({datetime.fromtimestamp(ts, KST).strftime('%m-%d %H:%M')})")
    lines += ["", "## 아직 안 끝난 학습 일", ""]
    if study_wait:
        for t in study_wait[:8]:
            lines.append(f"- [{t.get('id')}] {str(t.get('title'))[:50]} · {t.get('col')} · {owner_kr(t)}")
    else:
        lines.append("- 없음 (학습 티켓은 다 처리됐어요)")
    lines += ["", "## 주말 3블록 (초안 — 유경님 평일 리듬 기준)", "",
              "| 블록 | 시간 | 무엇 | 왜 |",
              "|---|---|---|---|",
              "| 1 | 토 오전 09:00~11:30 | 위 새 자료 중 1개만 골라 처음부터 끝까지 | 새 자료는 그 주에 안 보면 그냥 쌓여요 |",
              "| 2 | 토 오후 12:30~15:00 | 기출·오답 (문제 은행·610제) | 시험은 아는 것보다 틀린 것을 줄이는 싸움 |",
              "| 3 | 일 오전 09:00~11:30 | 암기 카드 30선 회독 + 틀린 카드만 다시 | 짧게 자주 보는 쪽이 오래 남아요 |",
              "", "> 평일 09:00~18:00 학습 리듬을 주말에 그대로 옮긴 초안이에요. 유경님이 하루 6시간으로 줄이거나 늘려도 되게 3블록으로 나눴습니다."]
    summary = (f"이번 주 새 학습 자료 {len(recent)}개, 안 끝난 학습 티켓 {len(study_wait)}건. "
               "주말 3블록(새 자료 1개 → 기출·오답 → 암기 회독)으로 미리 나눠 뒀어요.")
    return {"title": "주말 공부 준비", "summary": summary, "lines": lines,
            "exec": "토요일 아침에 1블록 자료 하나만 열면 됩니다. 어떤 자료를 먼저 볼지는 유경님이 고르세요."}


def job_lyrics_prep(ctx):
    meta = read_json(MUSIC_META, {})
    songs = meta.get("songs") or []
    bulk = read_json(LYRICS_STATE, {})
    status = {}
    for s in songs:
        st = s.get("lyrics_offset_status") or "(없음)"
        status[st] = status.get(st, 0) + 1
    measured_in_book = (status.get("ok", 0) + status.get("zero", 0))
    bulk_done = (bulk.get("ok", 0) or 0) + (bulk.get("zero", 0) or 0)
    fresh = []
    for s in songs:
        if (s.get("lyrics_offset_status") or "") in ("ok", "zero"):
            continue
        fresh.append(s)
    fresh.sort(key=lambda s: str(s.get("added_at") or ""), reverse=True)
    lines = ["## 음악 장부에 적힌 가사 싱크 상태", "",
             f"- 전체 {len(songs)}곡 · 오프셋 적힘 {measured_in_book}곡 · 아직 안 적힘 {len(fresh)}곡"]
    for k, v in sorted(status.items(), key=lambda kv: -kv[1]):
        lines.append(f"    - {k}: {v}곡")
    lines += ["", "## 대량 측정 기록 (lyrics_offset_bulk)", ""]
    if bulk:
        lines.append(f"- 마지막 실행 {bulk.get('finished_at') or bulk.get('updated_at')}: 총 {bulk.get('total')}곡 중 "
                     f"ok {bulk.get('ok')} · zero {bulk.get('zero')} · 못 잼 {bulk.get('unmeasurable')} · 실패 {bulk.get('failed')}")
        if bulk_done > measured_in_book:
            lines += ["", f"> ⚠️ 측정은 {bulk_done}곡 됐는데 장부에는 {measured_in_book}곡만 적혀 있어요 — "
                          f"**{bulk_done - measured_in_book}곡이 앱까지 못 왔습니다.** 측정 결과 저장 경로를 봐야 해요 "
                          "(읽기만 해서는 원인 확정 못 함, 확인 필요)."]
    else:
        lines.append("- 측정 기록 파일이 없어요.")
    lines += ["", "## 우선 잴 20곡 (새로 들어온 순)", ""]
    for s in fresh[:20]:
        lines.append(f"- {s.get('artist')} — {s.get('title')} ({str(s.get('added_at'))[:10]})")
    lines += ["", "## 준비해 둔 명령", "",
              "```", "python3 ~/.hermes/scripts/lyrics_offset_bulk.py", "```",
              "이미 잰 곡은 건너뛰고 이어서 재요. 부하가 10을 넘으면 60초 쉬었다가 계속해요."]
    summary = (f"{len(songs)}곡 중 가사 오프셋이 장부에 적힌 건 {measured_in_book}곡뿐, {len(fresh)}곡이 안 적혀 있어요. "
               f"우선 잴 20곡과 명령 한 줄을 준비했습니다.")
    return {"title": "가사 싱크 준비", "summary": summary, "lines": lines,
            "exec": "위 명령 한 줄이면 됩니다. 실제 측정은 지우님이 시키면 돌려요 (2초 간격·부하 제한)."}


JOBS = {
    "queue_pressure": job_queue_pressure,
    "repeat_complaints": job_repeat_complaints,
    "weekend_study": job_weekend_study,
    "lyrics_prep": job_lyrics_prep,
}


# ---------------------------------------------------------------- 준비물 쓰기
def artifact_text(rule, res, dt):
    lines = [f"# 미리 준비 — {res['title']}", "",
             f"pickle_2 자동 준비 · {dt.strftime('%Y-%m-%d %H:%M')} KST · 규칙 `{rule['key']}`", "",
             "## 결론", "", res["summary"], ""]
    lines += res["lines"]
    lines += ["", "## 실행은 지우님이 시키면", "", f"- {res['exec']}", "",
              "## 하지 않은 것", "",
              "- 돈 쓰기·삭제·계정 변경 없음",
              "- 큐 티켓 옮기거나 지우기 없음 (읽기만 했어요)",
              "- 이 카드는 준비물이라, 실제 작업은 지시가 있을 때만 합니다.", ""]
    return "\n".join(lines)


def post_event(task, summary, files=None):
    ev = {"source": SOURCE, "to": "pickle", "task": task, "status": "notice",
          "summary": summary, "files": files or []}
    # 261227-156 통신정본-1: 직접 POST 대신 정본 post_event (실패 시 Redis 폴백)
    try:
        if "/home/fred9303/.hermes/scripts" not in sys.path:
            sys.path.insert(0, "/home/fred9303/.hermes/scripts")
        import queue_board_notify
        return queue_board_notify.post_event(ev, quiet=True)
    except Exception:
        return None


def log_line(text):
    try:
        if not LOG_MD.exists():
            LOG_MD.write_text("# 미리 준비해요 — 기록\n\n시키기 전에 준비한 것만 한 줄씩 적어요.\n\n", encoding="utf-8")
        with open(LOG_MD, "a", encoding="utf-8") as f:
            f.write(f"- {now_iso()} {text}\n")
    except Exception:
        try:
            FALLBACK.mkdir(parents=True, exist_ok=True)
            with open(FALLBACK / "미리준비_기록.md", "a", encoding="utf-8") as f:
                f.write(f"- {now_iso()} {text}\n")
        except Exception as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)


# ---------------------------------------------------------------- 명령
def cmd_learn(a):
    p = learn(tickets(refresh=True) if a.refresh else tickets())
    print(f"LEARNED: 티켓 {p['tickets_total']}건에서 습관을 다시 배웠어요.")
    for n in p.get("notes") or []:
        print(f"  · {n}")
    print(f"  · 노트: {PATTERN_MD}")
    return 0


def cmd_rules(a):
    rules = load_rules()
    print(f"# 미리 준비 규칙 {len(rules)}개 ({RULES_JSON})")
    for r in rules:
        wins = []
        for w in r.get("windows") or []:
            days = "/".join(WEEKDAY_KR.get(d, d) for d in (w.get("days") or []))
            wins.append(f"{days} {w.get('from')}~{w.get('to')}시")
        print(f"- [{r['key']}] {r.get('title')} · {', '.join(wins)} · {r.get('every')}")
    return 0


def cmd_status(a):
    rules = load_rules()
    state = read_json(STATE_JSON, {})
    p = read_json(PATTERN_JSON, {})
    dt = now()
    print(f"# 미리 준비 상태 ({dt.strftime('%Y-%m-%d %H:%M')} KST)")
    print(f"- 습관 노트: {p.get('generated_at') or '아직 없음'} (티켓 {p.get('tickets_total', 0)}건으로 배움)")
    print(f"- 규칙 {len(rules)}개 · 오늘 준비 {len([x for x in (state.get('history') or []) if str(x.get('at', ''))[:10] == dt.strftime('%Y-%m-%d')])}건")
    for r in rules:
        pk = period_key(r, dt)
        done = (state.get("prepared") or {}).get(r["key"]) or {}
        mark = "✅ 이번 주기 준비됨" if done.get("period") == pk else "⬜ 아직"
        win = in_window(r, dt)
        print(f"- [{r['key']}] {r.get('title')} · {mark} · 지금 {'준비 시간대' if win else '시간대 아님'}"
              + (f" · 마지막 {done.get('at')}" if done.get("at") else ""))
    return 0


def cmd_tick(a):
    dt = now()
    state = read_json(STATE_JSON, {})
    rules = load_rules()
    if a.only:
        rules = [r for r in rules if r["key"] == a.only]
        if not rules:
            print(f"NO_RULE: {a.only}")
            return 1
    pattern = ensure_pattern()
    did = []
    ctx = {}
    for rule in rules:
        pk = period_key(rule, dt)
        done = (state.get("prepared") or {}).get(rule["key"]) or {}
        win = in_window(rule, dt)
        if not a.force and not win:
            continue
        if done.get("period") == pk and not a.force:
            continue
        job = JOBS.get(rule.get("job") or "")
        if not job:
            print(f"NO_JOB: {rule['key']} → {rule.get('job')}")
            continue
        if not ctx:
            ctx = {"now": dt, "backlog": fetch_backlog(), "tickets": tickets(), "pattern": pattern}
        try:
            res = job(ctx)
        except Exception as err:
            print(f"JOB_FAIL: {rule['key']} — {type(err).__name__}: {err}")
            log_line(f"실패 [{rule['key']}] {type(err).__name__}: {err}")
            continue
        text = artifact_text(rule, res, dt)
        path = READY_ROOT / dt.strftime("%Y-%m-%d") / f"{rule['key']}_{dt.strftime('%H%M')}.md"
        if a.dry_run:
            print(f"[미리보기] {rule['key']} → {path}")
            print(text[:800])
            did.append(rule["key"])
            continue
        written = write_text(path, text)
        if not written:
            print(f"WRITE_FAIL: {rule['key']}")
            continue
        state.setdefault("prepared", {})[rule["key"]] = {"at": now_iso(), "period": pk, "file": written}
        state.setdefault("history", []).append({"rule": rule["key"], "at": now_iso(), "period": pk, "file": written})
        state["history"] = state["history"][-200:]
        state["updated_at"] = now_iso()
        write_json(STATE_JSON, state)
        log_line(f"준비 [{rule['key']}] {res['title']} → {written}")
        if not a.no_event:
            post_event(f"[미리준비] {res['title']}",
                       f"{res['summary']} (지시 전에 미리 준비해 둠 · {Path(written).name})", [written])
        print(f"PREPARED: {rule['key']} → {written}")
        print(f"  {res['summary']}")
        did.append(rule["key"])
        if len(did) >= MAX_PER_TICK:
            break
    if not did:
        print("NOTHING_DUE: 지금은 준비할 시간대가 아니거나 이미 준비했어요")
    return 0


def main():
    ap = argparse.ArgumentParser(description="지우님 습관을 배워 시키기 전에 준비해 둡니다 (#261212-210)")
    sp = ap.add_subparsers(dest="cmd", required=True)

    p = sp.add_parser("learn")
    p.add_argument("--refresh", action="store_true")
    p.set_defaults(func=cmd_learn)

    sp.add_parser("rules").set_defaults(func=cmd_rules)
    sp.add_parser("status").set_defaults(func=cmd_status)

    p = sp.add_parser("tick")
    p.add_argument("--dry-run", action="store_true")
    p.add_argument("--force", action="store_true")
    p.add_argument("--only")
    p.add_argument("--no-event", action="store_true")
    p.set_defaults(func=cmd_tick)

    a = ap.parse_args()
    return a.func(a)


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())

