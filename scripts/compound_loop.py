#!/usr/bin/env python3
"""복리 루프 (261215-87 통합분) — 새 타이머 없이 기존 회차에 얹는 부품 모음.

1) 성공 레시피 축적 + claim 자동 주입   (261215-87 ②, 261215-71 claim 주입 길에 얹음)
2) 지적 수정 시 회귀 체크 1줄           (261215-87 ①)
3) 주간 시간초과·반납 유형 세분화        (261215-87 ③, 261215-11 차단게이트·68 성적표와 겹치지 않게)
4) 핫스팟 파일 TOP10                    (261215-68 ①/261215-66)
5) 에이전트 성적표 JSON + md + 증거      (261215-68 ②/261215-67)
6) 반려·취향 필터                       (261215-68 ④/261215-69)

도는 자리: zero_token_ops.py(매일 03:05 zero-token-ops.timer), hermes_support_daily.py,
          queue_board.py claim 안내. 새 타이머·새 서비스는 만들지 않는다.
"""
from __future__ import annotations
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

import collections
import hashlib
import json
import os
import re
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path

QUEUE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
SHARE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
EVID = QUEUE / "증거"
RECIPE_STORE = QUEUE / "성공레시피.json"
LEDGER = EVID / "회귀체크_원장.jsonl"
STATE = Path(os.path.expanduser("~/.hermes/state/compound_loop.json"))
TICKET_DIRS = ("대기", "진행중", "완료", "보류")

TS_RE = re.compile(r"(\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2})")
FILE_RE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./-]*\.(?:py|js|html|json|sh|md)")
FIELDS = ("원인", "과정", "결과", "확인 방법", "다시 쓸 것", "실패 모양", "증거 자리")


def now_iso() -> str:
    return datetime.now().astimezone().isoformat(timespec="seconds")


def _state() -> dict:
    try:
        return json.loads(STATE.read_text(encoding="utf-8"))
    except Exception:
        return {}


def _save_state(d: dict) -> None:
    try:
        STATE.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(STATE, json.dumps(d, ensure_ascii=False, indent=1))
    except Exception:
        pass


def parse(path: Path):
    """티켓 파일 → (머리말 dict, 본문). 머리말이 없으면 ({}, 전체)."""
    try:
        txt = path.read_text(encoding="utf-8", errors="ignore")
    except OSError:
        return {}, ""
    meta, body = {}, txt
    if txt.startswith("---"):
        parts = txt.split("---", 2)
        if len(parts) >= 3:
            for ln in parts[1].splitlines():
                if ":" in ln:
                    k, v = ln.split(":", 1)
                    v = v.strip()
                    if len(v) >= 2 and v[0] == v[-1] and v[0] in "\"'":
                        v = v[1:-1]
                    meta[k.strip()] = v
            body = parts[2]
    return meta, body


def _tickets(dirs=TICKET_DIRS, max_age_days=None):
    cut = time.time() - max_age_days * 86400 if max_age_days else 0
    for d in dirs:
        root = QUEUE / d
        if not root.exists():
            continue
        for p in root.rglob("*.md"):
            if ".bak" in p.name:
                continue
            try:
                if max_age_days and p.stat().st_mtime < cut:
                    continue
            except OSError:
                continue
            yield p


def _field(body: str, name: str) -> str:
    """본문에서 '- 이름: 값' 마지막 값을 꺼낸다(진행 기록이 쌓여도 마지막 것)."""
    pat = re.compile(r"^-\s*" + re.escape(name) + r"\s*:\s*(.+)$", re.M)
    hits = pat.findall(body or "")
    return hits[-1].strip() if hits else ""


def _clip(s: str, n: int = 260) -> str:
    s = " ".join((s or "").split())
    return s if len(s) <= n else s[: n - 1] + "…"


def _file_names(files: str) -> list:
    out = []
    for f in (files or "").split(","):
        f = f.strip()
        if not f:
            continue
        out.append(Path(f).name)
    return out


# ───────────────────────────── 1) 성공 레시피 ─────────────────────────────
def harvest_recipes(verbose=True) -> str:
    """완료 티켓에서 '다시 쓸 것'이 적힌 성공 사례만 골라 쌓는다(중복은 합친다)."""
    store = {}
    try:
        old = json.loads(RECIPE_STORE.read_text(encoding="utf-8"))
        for r in old.get("recipes", []):
            store[r["key"]] = r
    except Exception:
        pass
    added = 0
    for p in _tickets(("완료",)):
        meta, body = parse(p)
        다시 = _field(body, "다시 쓸 것")
        if not 다시 or len(다시) < 12:
            continue
        files = _file_names(meta.get("files", ""))[:6]
        key = hashlib.sha1((Path(meta.get("files", "")).name + "|" + 다시[:120]).encode("utf-8")).hexdigest()[:16]
        if key in store:
            continue
        store[key] = {
            "key": key,
            "ticket": meta.get("id") or p.stem[:20],
            "title": _clip(meta.get("title", ""), 90),
            "files": files,
            "결과": _clip(_field(body, "결과")),
            "확인방법": _clip(_field(body, "확인 방법")),
            "다시쓸것": _clip(다시),
            "실패모양": _clip(_field(body, "실패 모양")),
            "증거": _clip(_field(body, "증거 자리"), 160),
            "added": now_iso(),
        }
        added += 1
    items = sorted(store.values(), key=lambda r: r.get("added", ""), reverse=True)[:400]
    RECIPE_STORE.parent.mkdir(parents=True, exist_ok=True)
    tmp = RECIPE_STORE.with_suffix(".json.tmp")
    tmp.write_text(json.dumps({"updated": now_iso(), "count": len(items), "recipes": items},
                              ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(RECIPE_STORE)
    msg = "recipe_harvest(신규 %d · 전체 %d)" % (added, len(items))
    if verbose:
        print(msg)
    return msg


def _tokens(text: str) -> set:
    t = re.sub(r"[^0-9A-Za-z가-힣]+", " ", text or "")
    return {w for w in t.split() if len(w) >= 2}


def recipes_for_text(text: str, limit: int = 3) -> list:
    """티켓 글에서 파일 이름·낱말이 겹치는 성공 레시피를 고른다."""
    try:
        data = json.loads(RECIPE_STORE.read_text(encoding="utf-8"))
    except Exception:
        return []
    want_files = {Path(m).name for m in FILE_RE.findall(text or "")}
    want_tok = _tokens(text)
    scored = []
    for r in data.get("recipes", []):
        score = 0
        for f in r.get("files") or []:
            if f in want_files:
                score += 5
        toks = _tokens(r.get("title", "") + " " + r.get("다시쓸것", ""))
        score += min(3, len(toks & want_tok))
        if score >= 5:
            scored.append((score, r))
    scored.sort(key=lambda x: (-x[0], x[1].get("added", "")))
    return [r for _, r in scored[:limit]]


def print_claim_injection(text: str, path=None, out=None) -> None:
    """claim 안내에 성공 레시피와 회귀 체크 안내를 붙인다(queue_board 가 부른다).

    ⚠ 여기서는 파일을 고치지 않는다: claim 이 티켓 본문을 다시 쓰기 때문에 claim 단계에서
    넣은 줄은 사라진다(2026-12-18 실측). 실제 1줄 기록은 완료 때 after_done 이 한다.
    """
    out = out or print
    try:
        got = recipes_for_text(text or "")
        if got:
            out("🍳 [성공 레시피 %d건] 이 자리에서 이미 통한 방법 — 새로 발명하지 말고 그대로:" % len(got))
            for r in got:
                who = ", ".join(r.get("files") or [])[:40] or "공통"
                out("  · %s — %s (티켓 %s)" % (who, _clip(r.get("다시쓸것", ""), 110), r.get("ticket", "?")))
    except Exception:
        pass
    try:
        line = regression_hint(text or "")
        if line:
            out("🔁 [회귀 체크 1줄] " + line)
    except Exception:
        pass


JIP_JEONG = ("검증 게이트 실패", "가짜 완료 의심", "지적", "다시 배정", "반려", "오탐", "재작업")


def regression_hint(text: str = "") -> str:
    """지적·검증실패 뒤 다시 잡힌 티켓이면 무엇을 남겨야 하는지 한 줄로 알려 준다."""
    if not any(m in (text or "") for m in JIP_JEONG):
        return ""
    return ("이 티켓은 지적·검증 실패 뒤 다시 잡힌 건입니다 — 고친 뒤 `py_compile <고친 파일>` "
            "결과를 진행 기록에 1줄 남기세요(완료할 때 자동으로도 한 줄 붙습니다)")


def regression_line_if_needed(path, text: str = ""):
    """(구) claim 단계 직접 기록 — 지금은 after_done 이 맡고, 이 함수는 안내만 돌려준다."""
    return regression_hint(text)


def _find_ticket(root: Path, tid: str, meta: dict | None = None):
    """완료 폴더에서 방금 끝난 티켓 파일을 id 로 찾는다(최근 2일만 본다)."""
    cut = time.time() - 2 * 86400
    for p in (Path(root) / "완료").rglob("*.md"):
        if ".bak" in p.name:
            continue
        try:
            if p.stat().st_mtime < cut:
                continue
        except OSError:
            continue
        m, _ = parse(p)
        if str(m.get("id") or "").strip() == str(tid).strip():
            return p
    return None


def _resolve_file(f: str):
    """티켓 files: 는 이름만 적힌 경우가 많다 — 스크립트·대시보드 폴더에서 실제 파일을 찾는다."""
    f = (f or "").strip()
    if not f:
        return None
    p = Path(os.path.expanduser(f))
    if p.exists():
        return str(p)
    for base in ("~/.hermes/scripts", "/home/fred9303/.hermes/services/runtime/dashboard"):
        q = Path(os.path.expanduser(base)) / Path(f).name
        if q.exists():
            return str(q)
    return None


def after_done(a, meta=None) -> str:
    """완료 직후(파일이 최종 상태일 때) 지적 수정 건에 회귀 체크 1줄을 남긴다."""
    if os.environ.get("COMPOUND_NO_WRITE") == "1":
        return ""
    try:
        tid = str((meta or {}).get("id") or getattr(a, "id", "") or "")
        root = Path(getattr(a, "root", QUEUE) or QUEUE)
        p = _find_ticket(root, tid, meta)
        if p is None:
            return ""
        m2, body = parse(p)
        if "compound_loop(자동)" in body or not any(x in body for x in JIP_JEONG):
            return ""
        cand = [_resolve_file(f) for f in (m2.get("files") or "").split(",") if f.strip().endswith(".py")]
        cand = [c for c in cand if c][:3]
        if not cand:
            return ""
        why, ok = [], 0
        for f in cand:
            try:
                r = subprocess.run([sys.executable, "-m", "py_compile", f], capture_output=True, text=True, timeout=60)
                ok += r.returncode == 0
                if r.returncode:
                    why.append(Path(f).name)
            except Exception:
                why.append(Path(f).name)
        verdict = "PASS" if not why else "FAIL(%s)" % ",".join(why)
        ts = now_iso()
        p.write_text(p.read_text(encoding="utf-8", errors="ignore").rstrip()
                     + "\n- %s compound_loop(자동): 지적 뒤 수정 — 회귀 체크: py_compile %d개 %s · 대상 %s\n"
                     % (ts, len(cand), verdict, ", ".join(Path(f).name for f in cand)), encoding="utf-8")
        with LEDGER.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps({"ts": ts, "ticket": tid, "files": cand, "verdict": verdict},
                                ensure_ascii=False) + "\n")
        return "회귀 체크 1줄 남김(%s)" % verdict
    except Exception:
        return ""


# ──────────────────── 3) 주간 시간초과·반납 유형 세분화 ────────────────────
SYSTEM_ACTORS = {"queue_board", "queue", "system", "supervisor", "?", "", "any"}

RETURN_TYPES = (
    ("무응답 회수", re.compile(r"일꾼이\s*\d+분\s*조용|조용\(죽은 것으로 판단\)")),
    ("시작 지연", re.compile(r"첫 기록 없음|시작 확인|시작 기한")),
    ("30분 무진행", re.compile(r"진행 기록이 없|진행 기록 30분|무응답 즉시 회수")),
    ("2회 자동격리", re.compile(r"자동격리|2회 연속 실패")),
    ("게이트 반려", re.compile(r"검증 게이트 실패|가짜 완료|완료 거절")),
    ("한도·쿼터", re.compile(r"한도 대기|한도 초기화|quota|limit_waiting|near_limit", re.I)),
    ("사람 결정 대기", re.compile(r"지우님 결정|hq_hold|사람이 정해야")),
    ("선행 막힘", re.compile(r"선행 일이 막힌|blocked_reason")),
    ("중복·격리", re.compile(r"중복|격리")),
    ("자동 반납", re.compile(r"자동 반납|대기로 반납|owner를 any로 풀|공용 풀")),
)


def _classify(line: str) -> str:
    for name, pat in RETURN_TYPES:
        if pat.search(line):
            return name
    return "기타 반납"


def weekly_return_types(days: int = 7, verbose=True) -> str:
    """최근 N일 진행 기록에서 '왜 돌아왔는지'를 유형으로 갈라 센다."""
    since = datetime.now().astimezone() - timedelta(days=days)
    per_type = collections.Counter()
    per_agent = collections.defaultdict(collections.Counter)
    samples = collections.defaultdict(list)
    quiet = []
    total_lines = 0
    seen = set()
    for p in _tickets(TICKET_DIRS, max_age_days=days + 10):
        meta, body = parse(p)
        who_default = meta.get("claimed_by") or ""
        for ln in (body or "").splitlines():
            m = TS_RE.search(ln)
            if not m or not re.search(r"반납|회수|격리|조용|거절|풀었", ln):
                continue
            # 같은 사건이 대기 사본·완료 원본에 함께 있으므로 (시각+문장)으로 한 번만 센다
            dedupe = (m.group(1), re.sub(r"\s+", " ", ln.strip())[:160])
            if dedupe in seen:
                continue
            seen.add(dedupe)
            try:
                ts = datetime.fromisoformat(m.group(1)).astimezone()
            except Exception:
                continue
            if ts < since:
                continue
            total_lines += 1
            kind = _classify(ln)
            per_type[kind] += 1
            agent = who_default
            am = re.search(r"-\s*\S+\s+([A-Za-z0-9_가-힣.-]+)\s*:", ln)
            if am:
                agent = am.group(1)
            if agent in SYSTEM_ACTORS:
                agent = "자동(큐 규칙)"
            per_agent[agent][kind] += 1
            if len(samples[kind]) < 2:
                samples[kind].append(_clip(ln, 120))
            qm = re.search(r"(\d+)분\s*조용", ln)
            if qm:
                quiet.append(int(qm.group(1)))
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        "# 주간 시간초과·반납 유형 (자동 갱신: %s · 최근 %d일)" % (stamp, days),
        "",
        "> `zero_token_ops.py`(매일 03:05) 회차가 다시 씁니다. 새 타이머 없음. 0원(LLM 미사용).",
        "> 인원별 비율은 `공유/에이전트_성적표_최신.json`, 원인 차단은 티켓 261215-11 몫입니다.",
        "> 이 문서는 **왜 돌아왔는지 유형**만 가릅니다(같은 사건을 두 번 세지 않도록 줄 단위 1회).",
        "",
        "## 유형별 (최근 %d일 · 진행 기록 %d줄)" % (days, total_lines),
    ]
    for name in [n for n, _ in RETURN_TYPES] + ["기타 반납"]:
        if not per_type.get(name):
            continue
        lines.append("- **%s** %d회" % (name, per_type[name]))
        for s in samples.get(name, []):
            lines.append("  - 예: %s" % s)
    if not per_type:
        lines.append("- 최근 %d일 반납·회수 기록이 없습니다." % days)
    lines += ["", "## 사람별 (상위 8명)"]
    ranked = sorted(per_agent.items(), key=lambda kv: -sum(kv[1].values()))[:8]
    for agent, cnt in ranked:
        top = ", ".join("%s %d" % (k, v) for k, v in cnt.most_common(3))
        lines.append("- %s — 총 %d회 (%s)" % (agent, sum(cnt.values()), top))
    if not ranked:
        lines.append("- 없음")
    if quiet:
        quiet.sort()
        lines += ["", "## 무응답으로 회수되기까지 걸린 시간",
                  "- 중앙값 %d분 · 최소 %d분 · 최대 %d분 (표본 %d)" % (
                      quiet[len(quiet) // 2], quiet[0], quiet[-1], len(quiet))]
    out_md = SHARE / "주간_반납유형_세분화.md"
    _atomic_write_text(out_md, "\n".join(lines) + "\n")
    ev = EVID / ("weekly_return_types_%s.txt" % datetime.now().strftime("%Y%m%d"))
    with ev.open("a", encoding="utf-8") as fh:
        fh.write("\n=== %s (최근 %d일) ===\n" % (now_iso(), days))
        fh.write("\n".join(lines) + "\n")
    msg = "weekly_return_types(유형 %d종 · 기록 %d줄 -> %s)" % (len([k for k in per_type if per_type[k]]), total_lines, out_md.name)
    if verbose:
        print(msg)
    return msg


# ───────────────────────── 4) 핫스팟 파일 TOP10 ─────────────────────────
def hotspot_top10(days: int = 14, verbose=True) -> str:
    cnt = collections.Counter()
    tickets = collections.defaultdict(list)
    for p in _tickets(("완료",), max_age_days=days):
        meta, _ = parse(p)
        for f in _file_names(meta.get("files", "")):
            if not FILE_RE.fullmatch(f):
                continue
            cnt[f] += 1
            tickets[f].append(meta.get("id") or p.stem[:16])
    top = cnt.most_common(10)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        "# 자주 고치는 파일 TOP10 (자동 갱신: %s · 최근 %d일 완료 기준)" % (stamp, days),
        "",
        "> `zero_token_ops.py`(매일 03:05) 회차가 다시 씁니다. 0원.",
        "> 이 파일이 자주 나오면 그 자리 자체를 먼저 손보는 게 낫다는 신호입니다.",
        "",
        "| 순위 | 파일 | 완료 티켓 수 | 최근 티켓 |",
        "|---|---|---|---|",
    ]
    for i, (name, n) in enumerate(top, 1):
        lines.append("| %d | %s | %d | %s |" % (i, name, n, ", ".join(tickets[name][-3:])))
    if not top:
        lines.append("| - | 해당 없음 | 0 | - |")
    lines += ["", "## 읽는 법", "- 1~3위는 같은 고침이 반복된다는 뜻입니다. 다음 티켓을 쪼갤 때 이 파일부터 봅니다.",
              "- 7일 안에 다시 나온 파일은 회귀 스모크 검사 대상에 자동으로 들어갑니다."]
    out = SHARE / "핫스팟_파일_TOP10.md"
    _atomic_write_text(out, "\n".join(lines) + "\n")
    ev = EVID / "hotspot_top10_261215.txt"
    with ev.open("a", encoding="utf-8") as fh:
        fh.write("\n=== %s (최근 %d일) ===\n" % (now_iso(), days))
        for i, (name, n) in enumerate(top, 1):
            fh.write("%2d. %-40s %d회 · %s\n" % (i, name, n, ", ".join(tickets[name][-3:])))
        if not top:
            fh.write("(집계 0건)\n")
    msg = "hotspot_top10(파일 %d종 -> %s)" % (len(cnt), out.name)
    if verbose:
        print(msg)
    return msg


# ───────────────────────── 5) 에이전트 성적표 ─────────────────────────
def agent_scorecard(days: int = 14, verbose=True) -> str:
    done = collections.Counter()
    returns = collections.Counter()
    strength = collections.defaultdict(collections.Counter)
    last_seen = {}
    for p in _tickets(("완료",), max_age_days=days):
        meta, body = parse(p)
        # 261224-GEMINI-P1-3: 완료 실경로 completed_by 우선(성적표 루프 연결)
        who = meta.get("completed_by") or meta.get("claimed_by") or meta.get("owner") or "?"
        if who in SYSTEM_ACTORS:
            who = "(이름 없음)"
        done[who] += 1
        proj = meta.get("project") or meta.get("프로젝트") or str(p.parent.name)
        strength[who][proj] += 1
        last_seen[who] = max(last_seen.get(who, ""), meta.get("completed_at", "")[:16])
    for p in _tickets(TICKET_DIRS, max_age_days=days):
        meta, body = parse(p)
        for ln in (body or "").splitlines():
            if not re.search(r"자동 반납|회수\(|즉시 회수|대기로 반납", ln):
                continue
            m = TS_RE.search(ln)
            if not m:
                continue
            try:
                if datetime.fromisoformat(m.group(1)).astimezone() < datetime.now().astimezone() - timedelta(days=days):
                    continue
            except Exception:
                continue
            am = re.search(r"-\s*\S+\s+([A-Za-z0-9_가-힣.-]+)\s*:", ln)
            who = am.group(1) if am else (meta.get("claimed_by") or "?")
            if who in SYSTEM_ACTORS:
                continue  # 큐 규칙이 자동으로 돌려보낸 건은 사람 성적에 넣지 않는다
            returns[who] += 1
    agents = sorted(set(done) | set(returns), key=lambda a: -(done[a] + returns[a]))
    rows = []
    for a in agents:
        d, r = done[a], returns[a]
        rate = round(d / (d + r) * 100, 1) if (d + r) else None
        strong = strength[a].most_common(1)
        rows.append({"agent": a, "완료": d, "반납": r,
                     "완료율": rate,
                     "강점": strong[0][0] if strong else "",
                     "최근완료": last_seen.get(a, "")})
    payload = {"updated": now_iso(), "window_days": days,
               "기준": "완료 폴더 mtime + 진행 기록의 반납·회수 줄(최근 %d일)" % days,
               "agents": rows}
    js = SHARE / "에이전트_성적표_최신.json"
    tmp = js.with_suffix(".json.tmp")
    _atomic_write_text(tmp, json.dumps(payload, ensure_ascii=False, indent=1))
    tmp.replace(js)
    top3 = sorted(rows, key=lambda r: -(r["완료"] or 0))[:3]
    md = ["# 에이전트 성적표 3줄 (자동 갱신: %s · 최근 %d일)" % (datetime.now().strftime("%Y-%m-%d %H:%M"), days), ""]
    if top3:
        md.append("1. 완료 많은 순: " + " · ".join("%s %d건" % (r["agent"], r["완료"]) for r in top3))
        worst = [r for r in rows if r["반납"] >= 3][:3]
        md.append("2. 반납 많은 순: " + (" · ".join("%s %d회" % (r["agent"], r["반납"]) for r in worst) if worst else "3회 이상 반납 없음"))
        md.append("3. 강점 분야: " + " · ".join("%s=%s" % (r["agent"], r["강점"] or "-") for r in top3))
    else:
        md.append("1. 최근 %d일 완료 기록이 없습니다." % days)
    md += ["", "> 자세한 표: `공유/에이전트_성적표_최신.json` · 일일 서사: `공유/일일_성적표_최신.md`(daily_scorecard.py)"]
    _atomic_write_text(SHARE / "에이전트_성적표_3줄.md", "\n".join(md) + "\n")
    ev = EVID / "agent_scorecard_261215.txt"
    with ev.open("a", encoding="utf-8") as fh:
        fh.write("\n=== %s (최근 %d일) ===\n" % (now_iso(), days))
        fh.write("%-18s %6s %6s %8s  %s\n" % ("에이전트", "완료", "반납", "완료율", "강점"))
        for r in rows[:15]:
            fh.write("%-18s %6d %6d %8s  %s\n" % (r["agent"], r["완료"], r["반납"],
                                                  ("%s%%" % r["완료율"]) if r["완료율"] is not None else "-", r["강점"]))
    msg = "agent_scorecard(인원 %d -> %s)" % (len(rows), js.name)
    if verbose:
        print(msg)
    return msg


# ───────────────────────── 6) 반려·취향 필터 ─────────────────────────
PREF_PAT = re.compile(r"(지우님|사용자)[^.\n]{0,60}?(금지|하지 마|하지마|싫|빼|원치|승인 없이|취향|선호|좋아|별로)")
BAN_PAT = re.compile(r"(자동 실행 금지|임의 실행 금지|승인 없이|유료 가입은|돈이 드|지우기 전|삭제 전)")


def preference_filter(days: int = 30, verbose=True, force: bool = False) -> dict:
    st0 = _state()
    today = datetime.now().strftime("%Y-%m-%d")
    if not force and (st0.get("preference") or {}).get("updated", "")[:10] == today:
        if verbose:
            print("preference_filter(skip: 오늘 이미 갱신)")
        return st0.get("preference") or {}
    lines_seen = collections.Counter()
    sample = {}
    for p in _tickets(("완료", "보류", "대기"), max_age_days=days):
        meta, body = parse(p)
        for ln in (body or "").splitlines():
            if "지우님" not in ln and "사용자" not in ln:
                continue
            if not (PREF_PAT.search(ln) or BAN_PAT.search(ln)):
                continue
            key = re.sub(r"\s+", " ", ln.strip(" -·"))[:90]
            lines_seen[key] += 1
            sample.setdefault(key, meta.get("id") or p.stem[:16])
    top = lines_seen.most_common(15)
    stamp = datetime.now().strftime("%Y-%m-%d %H:%M")
    md = ["# 반려·취향 필터 (자동 갱신: %s · 최근 %d일)" % (stamp, days), "",
          "> `hermes_support_daily.py` 회차가 이 목록을 읽어 제안함 요약에서 걸리는 항목을 표시합니다.",
          "> 근거: 티켓 본문에 남은 지우님 피드백·반려·보류 사유(추측 없음, 인용만).", "",
          "## 금지선 (지우님 승인 없이 하지 않는 것)"]
    bans = [(k, n) for k, n in top if BAN_PAT.search(k)]
    if bans:
        for k, n in bans:
            md.append("- %s (%d회 · 티켓 %s)" % (k, n, sample.get(k, "")))
    else:
        md.append("- 최근 %d일 새 금지선 기록 없음" % days)
    md += ["", "## 선호 (이렇게 해 달라는 것)"]
    likes = [(k, n) for k, n in top if not BAN_PAT.search(k)]
    if likes:
        for k, n in likes:
            md.append("- %s (%d회 · 티켓 %s)" % (k, n, sample.get(k, "")))
    else:
        md.append("- 최근 %d일 새 선호 기록 없음" % days)
    _atomic_write_text(SHARE / "취향_필터_최신.md", "\n".join(md) + "\n")
    ev = EVID / "preference_filter_261215.txt"
    with ev.open("a", encoding="utf-8") as fh:
        fh.write("\n=== %s (최근 %d일) ===\n" % (now_iso(), days))
        fh.write("\n".join(md[1:]) + "\n")
    words = [k for k, _ in top if BAN_PAT.search(k)][:8]
    data = {"updated": now_iso(), "ban_words": words, "count": len(top)}
    st = _state()
    st["preference"] = data
    _save_state(st)
    if verbose:
        print("preference_filter(금지선 %d · 선호 %d)" % (len(bans), len(likes)))
    return data


def filter_hits(text: str) -> list:
    """제안 텍스트가 금지선에 걸리는지(hermes_support_daily 가 표시용으로 부른다)."""
    words = (_state().get("preference") or {}).get("ban_words") or []
    hit = []
    for k in words:
        for w in re.findall(r"[0-9A-Za-z가-힣]{2,}", k):
            if w in ("지우님", "사용자", "금지", "승인"):
                continue
            if w in (text or ""):
                hit.append(w)
                break
    return hit[:3]


# ───────────────────────── 매일 한 번 (새 타이머 없음) ─────────────────────────
def daily(force: bool = False, verbose=True) -> str:
    st = _state()
    today = datetime.now().strftime("%Y-%m-%d")
    if not force and st.get("daily_date") == today:
        msg = "compound_daily(skip: 오늘 이미 실행 · %s)" % st.get("daily_at", "")
        if verbose:
            print(msg)
        return msg
    msgs = []
    for fn in (harvest_recipes, hotspot_top10, agent_scorecard, weekly_return_types):
        try:
            msgs.append(str(fn(verbose=False)))
        except Exception as e:  # 한 부품이 깨져도 나머지는 돈다
            msgs.append("%s_FAIL(%s)" % (fn.__name__, type(e).__name__))
    try:
        d = preference_filter(verbose=False, force=True)
        msgs.append("preference_filter(금지선 %d)" % len(d.get("ban_words") or []))
    except Exception as e:
        msgs.append("preference_filter_FAIL(%s)" % type(e).__name__)
    st = _state()
    st["daily_date"] = today
    st["daily_at"] = now_iso()
    _save_state(st)
    line = "compound_daily | " + " | ".join(msgs)
    if verbose:
        print(line)
    return line


def main(argv=None) -> int:
    argv = list(sys.argv[1:] if argv is None else argv)
    _usage = "사용법: compound_loop.py [daily [--force]|recipes|hotspot|scorecard|weekly|preference|inject 글자|filterhits 글자]  (무인자=daily)"
    if argv in (["-h"], ["--help"]):
        print(_usage); return 0
    _single = ("recipes", "hotspot", "scorecard", "weekly", "preference")
    if argv and argv not in ([], ["daily"], ["daily", "--force"]) and not (len(argv) == 1 and argv[0] in _single) and argv[0] not in ("inject", "filterhits"):
        print(_usage, file=sys.stderr); return 2
    cmd = argv[0] if argv else "daily"
    if cmd == "daily":
        daily(force=argv == ["daily", "--force"])
    elif cmd == "recipes":
        harvest_recipes()
    elif cmd == "hotspot":
        hotspot_top10()
    elif cmd == "scorecard":
        agent_scorecard()
    elif cmd == "weekly":
        weekly_return_types()
    elif cmd == "preference":
        preference_filter()
    elif cmd == "inject":
        text = " ".join(argv[1:])
        print_claim_injection(text)
    elif cmd == "filterhits":
        print(filter_hits(" ".join(argv[1:])))
    else:
        print(__doc__)
        return 2
    return 0


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
