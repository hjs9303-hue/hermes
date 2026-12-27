#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""zero_inv_core3.py — 제미나이 회신 261221-INV1 '바로 쓸 3종' (0토큰 · READ_ONLY)

1) pick_inv_skill_slim()       핵심 6종 슬림 라우터(<=2,500자)   OFF: INV_SKILL_CORE=0
2) build_zero_debate_card()    + should_push_ntfy() 0원 찬반 카드  OFF: INVEST_DEBATE_V1=0
3) filter_gh_candidates()      + 주간 GitHub 신상 레이더          OFF: GH_RADAR_V1=0
   - N100 현실 반영: loadavg1 < 12.0 (평시 7~8대, 2.5 아님)
   - 일요일(KST) 주 1회, 제안함/에만 기록, 자동 설치·실행 절대 없음

실행:
  python3 zero_inv_core3.py             # 미리보기(읽기만)
  python3 zero_inv_core3.py --apply     # 안전한 것만 반영(상태 JSON·제안함 카드)
  python3 zero_inv_core3.py --selftest  # 자체 시험
  zero_routines.py 의 r34_invest_core3 가 15분마다 호출
"""
from __future__ import annotations

import json
import os
import pathlib
import re
import time
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

HOME = pathlib.Path("/home/fred9303")
HERMES = HOME / ".hermes"
SCRIPTS = HERMES / "scripts"
SKILL_PACK = HERMES / "skills/invest-skill-pack"
STATE_DIR = HERMES / "state"

RADAR_FILE = HERMES / "runtime/state/chabun_radar_last.json"
DEBATE_CARDS = STATE_DIR / "invest_debate_cards.json"
DEBATE_SENT = STATE_DIR / "invest_debate_sent.json"

GH_SEEN = STATE_DIR / "gh_radar_seen.txt"
GH_STATE = STATE_DIR / "gh_radar_state.json"
GH_PROPOSALS = HERMES / "local_queue/백로그_큐/제안함"

PTP_FILE = (HERMES / "nas_learnings/canonical_text/TEXT_LAYER/"
            "텔레그램 채널 자료_Polaristimes_files_stock-ptp-list.txt")
AWAKE_REPORT = HERMES / "data/zero_reports/tg39/02_AWAKE_신고가_TOP20.md"
JITEN_CHECKLIST = HERMES / "nas_learnings/study/투자자료/지텐퇴근후스쿨/매수_전_체크리스트.md"

KST = timezone(timedelta(hours=9))
LOAD_GATE = 12.0          # N100 평시 loadavg 7~8대 → 서지 브레이크 12.0
GH_CUTOFF_DAYS = 90
GH_MIN_FORKS = 5
GH_RISKY_WORDS = ("api-key-stealer", "keylogger", "stealer", "bypass", "crack",
                  "malware", "ransomware", "phishing", "credential-harvest")

GH_QUERIES = [
    # 261221-INV1: topic:agent-skill 은 GitHub 에 없는 토픽이라 항상 0건이었다(실측 2026-12-21).
    #  → topic:ai-agent + (투자 키워드) 로 바꿔 20건 → 후보 10건이 실제로 잡힌다.
    ('topic:ai-agent (invest OR stock OR finance OR trading) stars:>=30', 30),
    ('scrapling OR crawling skill "claude" OR "agent" stars:>=50', 50),
    ('tradingagents OR "hedge-fund" OR "dividend" python stars:>=100', 100),
]


def _enabled(flag_name: str) -> bool:
    """환경변수 =0 이면 즉시 OFF. 기본 ON."""
    return str(os.getenv(flag_name, "1")).strip() != "0"


# ============================================================================
# 1) 핵심 6종 슬림 라우터 (INV_SKILL_CORE=0 즉시 OFF)
# ============================================================================
INV_CORE_6 = {
    "bear-case": ("약세", "약세론", "반대", "사면 안", "bear"),
    "risk-stress-test": ("리스크", "스트레스", "stress", "하락장", "낙폭", "mdd"),
    "dividend-analysis": ("배당", "dividend"),
    "catalyst-calendar": ("일정", "캘린더", "오버행", "catalyst", "calendar"),
    "earnings-preview": ("실적", "어닝", "earnings", "컨콜"),
    "trade-postmortem": ("복기", "postmortem", "손익비", "승률"),
}
INV_CORE_NAMES = tuple(INV_CORE_6.keys())


def load_inv_skill_text_map(skill_pack: pathlib.Path | None = None) -> dict:
    """핵심 6종 SKILL.md 본문만 읽는다(로컬 NVMe, 6파일)."""
    root = pathlib.Path(skill_pack) if skill_pack else SKILL_PACK
    out = {}
    for name in INV_CORE_NAMES:
        cand = [root / name / "SKILL.md", root / name / "SKILL.md".lower(), root / name / f"{name}.md"]
        fp = next((p for p in cand if p.is_file()), None)
        if fp is None and (root / name).is_dir():
            hits = [p for p in (root / name).rglob("*.md") if p.name.lower() == "skill.md"]
            fp = hits[0] if hits else None
        if fp is not None:
            try:
                out[name] = fp.read_text(encoding="utf-8", errors="replace")
            except OSError:
                pass
    return out


def pick_inv_skill_slim(query: str, skill_text_map: dict, max_chars: int = 2500):
    """1회 호출당 핵심 스킬 딱 1개(<=max_chars)만 골라 태우는 슬림 라우터.

    INV_SKILL_CORE=0 이면 ("off", "") 로 비활성 표시.
    기본값은 안전한 약세론(bear-case).
    """
    if not _enabled("INV_SKILL_CORE"):
        return "off", ""
    q = str(query or "").lower()
    name = "bear-case"
    for sname, kws in INV_CORE_6.items():
        if any(k.lower() in q for k in kws):
            name = sname
            break
    return name, (skill_text_map.get(name, "") or "")[:max_chars]


# ============================================================================
# 2) 0원 찬반 토론 카드 (INVEST_DEBATE_V1=0 즉시 OFF)
# ============================================================================
BULL_SIGNAL_HINTS = ("상승추세 EMA20 리테스트", "저항→지지 플립", "볼린저 하단 터치")
BEAR_SIGNAL_HINTS = ("RSI 과열",)


def build_zero_debate_card(ticker: str, bull_hits: list, bear_hits: list,
                           is_ptp: bool, is_52w: bool) -> dict:
    """찬성 최대 3줄 vs 반대 최대 3줄, -3~+3 점수 (READ_ONLY, 실주문 없음)."""
    bulls = (["AWAKE 52주 신고가 이력 있음"] if is_52w else []) + list(bull_hits or [])[:3]
    bears = (["PTP 과세 대상 종목 경고"] if is_ptp else []) + list(bear_hits or [])[:3]
    bulls, bears = bulls[:3], bears[:3]
    score = len(bulls) - len(bears)
    verdict = "긍정 우세(참고)" if score >= 2 else ("주의(재점검)" if score <= -2 else "중립(관망 권장)")
    return {"ticker": ticker, "score": score, "verdict": verdict, "bull": bulls, "bear": bears}


def should_push_ntfy(key: str, score: int, last_sent: dict, now: float,
                     cooldown_sec: int = 21600) -> bool:
    """같은 key(종목:신호방향) 6시간 내 1회만. |score|<2(중립)는 푸시 생략."""
    if not _enabled("INVEST_DEBATE_V1") or abs(int(score)) < 2:
        return False
    if now - float((last_sent or {}).get(key, 0)) < cooldown_sec:
        return False
    last_sent[key] = now
    return True


def _load_ptp_tickers(path: pathlib.Path | None = None) -> set:
    fp = pathlib.Path(path) if path else PTP_FILE
    out = set()
    try:
        if fp.is_file():
            for ln in fp.read_text(encoding="utf-8", errors="replace").splitlines():
                tok = ln.strip()
                if re.fullmatch(r"[A-Z][A-Z0-9.\-]{0,6}", tok):
                    out.add(tok)
    except OSError:
        pass
    return out


def _awake_hit(name: str, sym: str, path: pathlib.Path | None = None) -> bool:
    fp = pathlib.Path(path) if path else AWAKE_REPORT
    try:
        if not fp.is_file():
            return False
        txt = fp.read_text(encoding="utf-8", errors="replace")
        base = str(sym).split(".")[0]
        return bool((name and name in txt) or (base and base in txt))
    except OSError:
        return False


def _jiten_bear_hit(signals: list, path: pathlib.Path | None = None) -> list:
    """지텐 매수 전 체크리스트에서 '과열/비중' 주의 줄을 실제로 찾아 1줄 반환."""
    if not any("과열" in str(s) for s in signals):
        return []
    fp = pathlib.Path(path) if path else JITEN_CHECKLIST
    try:
        if not fp.is_file():
            return []
        for ln in fp.read_text(encoding="utf-8", errors="replace").splitlines():
            s = ln.strip(" -•*\t")
            if s and ("과열" in s or "비중" in s):
                return ["지텐 체크리스트: " + s[:44]]
    except OSError:
        pass
    return []


def collect_debate_cards(apply: bool = False, notify_cmd: str = "n100-notify",
                         radar_file: pathlib.Path | None = None,
                         cards_path: pathlib.Path | None = None,
                         sent_path: pathlib.Path | None = None,
                         now: float | None = None) -> dict:
    """chabun_live_radar 신호 → 찬반 토론 카드(0토큰) → 상태 JSON · (조건부) ntfy."""
    if not _enabled("INVEST_DEBATE_V1"):
        return {"ok": True, "summary": "찬반 카드 OFF (INVEST_DEBATE_V1=0)", "cards": 0, "pushed": 0}
    rp = pathlib.Path(radar_file) if radar_file else RADAR_FILE
    cp = pathlib.Path(cards_path) if cards_path else DEBATE_CARDS
    sp = pathlib.Path(sent_path) if sent_path else DEBATE_SENT
    try:
        d = json.loads(rp.read_text(encoding="utf-8"))
    except Exception as e:
        return {"ok": True, "summary": "레이더 자료 없음(%s) — 카드 없음" % type(e).__name__,
                "cards": 0, "pushed": 0}
    rows = [r for r in (d.get("results") or []) if isinstance(r, dict) and r.get("sym") and not r.get("err")]
    if not rows:
        return {"ok": True, "summary": "레이더 결과 0종목 — 카드 없음", "cards": 0, "pushed": 0}

    ptp = _load_ptp_tickers()
    try:
        last_sent = json.loads(sp.read_text(encoding="utf-8")).get("sent", {}) if sp.is_file() else {}
    except Exception:
        last_sent = {}
    ts_now = float(now if now is not None else time.time())

    trial_sent = dict(last_sent)   # 발송 성공 시에만 실제 쿨다운 장부에 커밋
    cards, push_lines, pushed = [], [], 0
    for r in rows:
        sym, name = str(r.get("sym")), str(r.get("name") or r.get("sym"))
        sigs = [str(s) for s in (r.get("signals") or [])]
        trend = str(r.get("weekly_trend") or "")
        bull_hits = ["레이더: " + s for s in sigs if any(h in s for h in BULL_SIGNAL_HINTS)]
        bear_hits = ["레이더: " + s for s in sigs if any(h in s for h in BEAR_SIGNAL_HINTS)]
        if trend == "UP":
            bull_hits.append("주간 추세 상승(EMA20 위)")
        elif trend == "DOWN":
            bear_hits.append("주간 추세 하락(EMA20 아래)")
        bear_hits += _jiten_bear_hit(sigs)
        is_ptp = str(sym).upper() in ptp or str(sym).split(".")[0].upper() in ptp
        is_52w = _awake_hit(name, sym)
        card = build_zero_debate_card(sym, bull_hits, bear_hits, is_ptp, is_52w)
        card.update({"name": name, "price": r.get("price"), "weekly_trend": trend,
                     "signals": sigs, "rsi": r.get("rsi")})
        cards.append(card)
        if abs(card["score"]) >= 2:
            direction = "UP" if card["score"] >= 2 else "DOWN"
            key = sym + ":" + direction
            if should_push_ntfy(key, card["score"], trial_sent, ts_now):
                pushed += 1
                push_lines.append("%s(%s) %+d %s — 찬성 %s / 반대 %s" % (
                    name, sym, card["score"], card["verdict"],
                    "; ".join(card["bull"])[:80], "; ".join(card["bear"])[:80]))

    notify_code = 0
    if apply and push_lines and notify_cmd:
        try:
            _is_real_ntfy = "n100-notify" in str(notify_cmd)
            _quiet = False
            if _is_real_ntfy:
                try:
                    import ntfy_core_push
                    _quiet = ntfy_core_push.is_night_quiet()
                except Exception:
                    _quiet = False
            if _quiet:
                pushed = 0
            else:
                import subprocess
                body = "0원 찬반 토론 카드 %d건 (READ_ONLY)\n" % len(push_lines) + "\n".join("- " + x for x in push_lines)
                p = subprocess.run([notify_cmd, "투자 찬반 토론 카드", body],
                                   capture_output=True, text=True, timeout=20)
                notify_code = p.returncode
                if notify_code != 0:
                    pushed = 0
                else:
                    last_sent = trial_sent
        except Exception:
            notify_code = -1
            pushed = 0

    if apply:
        try:
            cp.parent.mkdir(parents=True, exist_ok=True)
            cp.write_text(json.dumps({"ts": datetime.now(KST).isoformat(timespec="seconds"),
                                      "source_ts": d.get("ts"), "count": len(cards),
                                      "cards": cards}, ensure_ascii=False, indent=1), encoding="utf-8")
            pruned = {k: v for k, v in last_sent.items() if ts_now - float(v) < 86400}
            sp.write_text(json.dumps({"ts": datetime.now(KST).isoformat(timespec="seconds"),
                                      "sent": pruned}, ensure_ascii=False, indent=1), encoding="utf-8")
        except OSError:
            pass

    strong = [c for c in cards if abs(c["score"]) >= 2]
    summary = "찬반 카드 %d종목(강한 신호 %d) · 푸시 %d%s" % (
        len(cards), len(strong), pushed, "" if apply else " (미리보기)")
    return {"ok": notify_code in (0,), "summary": summary, "cards": len(cards), "pushed": pushed,
            "items": [{"ticker": c["ticker"], "score": c["score"], "verdict": c["verdict"]} for c in cards]}


# ============================================================================
# 3) 주간 GitHub 신상 레이더 (GH_RADAR_V1=0 즉시 OFF · 제안함/만 · 자동설치 X)
# ============================================================================
def filter_gh_candidates(items: list, seen_repos: set, cutoff_iso: str,
                         min_stars: int = 30, min_forks: int = GH_MIN_FORKS) -> list:
    if not _enabled("GH_RADAR_V1"):
        return []
    out = []
    for r in (items or []):
        if not isinstance(r, dict):
            continue
        full = str(r.get("full_name") or "")
        if not full or full in seen_repos or r.get("archived"):
            continue
        if int(r.get("stargazers_count") or 0) < int(min_stars):
            continue
        if int(r.get("forks_count") or 0) < int(min_forks):
            continue
        if str(r.get("pushed_at") or "") < str(cutoff_iso):
            continue
        blob = " ".join([full, str(r.get("description") or ""), " ".join(r.get("topics") or [])]).lower()
        if any(w in blob for w in GH_RISKY_WORDS):
            continue
        seen_repos.add(full)
        out.append({
            "repo": full,
            "stars": int(r.get("stargazers_count") or 0),
            "forks": int(r.get("forks_count") or 0),
            "url": str(r.get("html_url") or ""),
            "lic": str((r.get("license") or {}).get("spdx_id") or "미확인"),
            "pushed_at": str(r.get("pushed_at") or "")[:10],
            "desc": str(r.get("description") or "")[:160],
        })
    return out[:10]  # 주간 제안 최대 10건


def _read_loadavg1() -> float:
    try:
        import load_gate
        return float(load_gate.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
    except Exception:
        return 0.0


def _github_search(query: str, per_page: int = 20, timeout: int = 12) -> list:
    url = "https://api.github.com/search/repositories?" + urllib.parse.urlencode(
        {"q": query, "sort": "stars", "order": "desc", "per_page": per_page})
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": "n100-weekly-gh-radar/1.0",
    })
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        data = json.loads(resp.read().decode("utf-8", errors="replace"))
    return data.get("items") or []


def _write_gh_proposal(cand: dict, proposals_dir: pathlib.Path, now_dt: datetime) -> pathlib.Path | None:
    owner_repo = cand["repo"].replace("/", "_")
    fp = proposals_dir / ("%s_ghradar_%s.md" % (now_dt.strftime("%Y-%m-%d"), owner_repo))
    if fp.exists():
        return None
    body = "\n".join([
        "---",
        'id: "GH-%s"' % owner_repo,
        'title: "[GH레이더] %s (★%d)"' % (cand["repo"], cand["stars"]),
        'status: "제안함"',
        'owner: "any"',
        "priority: 5",
        "ready: true",
        'source: "주간 GitHub 신상 레이더 (GH_RADAR_V1)"',
        'created_at: "%s"' % now_dt.isoformat(timespec="seconds"),
        'url: "%s"' % cand["url"],
        "---",
        "",
        "# [GH레이더] %s" % cand["repo"],
        "",
        "- 저장소: %s" % cand["repo"],
        "- 스타: %d · 포크: %d" % (cand["stars"], cand["forks"]),
        "- 라이선스: %s · 최근 푸시: %s" % (cand["lic"], cand["pushed_at"]),
        "- URL: %s" % cand["url"],
        "- 설명: %s" % (cand["desc"] or "(설명 없음)"),
        "",
        "검토 제안만 남깁니다. 자동 설치·자동 실행은 하지 않습니다. 필요하면 별도 티켓으로 승격하세요.",
        "",
    ])
    proposals_dir.mkdir(parents=True, exist_ok=True)
    fp.write_text(body, encoding="utf-8")
    return fp


def run_weekly_gh_radar(apply: bool = False, now: float | None = None,
                        _loadavg1: float | None = None, _fetch=None,
                        _state_path: pathlib.Path | None = None,
                        _seen_path: pathlib.Path | None = None,
                        _proposals_dir: pathlib.Path | None = None) -> dict:
    """일요일(KST) 주 1회. loadavg1 >= 12.0 이면 다음 15분에 재시도. 제안함/만 기록."""
    if not _enabled("GH_RADAR_V1"):
        return {"ok": True, "summary": "GitHub 레이더 OFF (GH_RADAR_V1=0)", "written": 0}
    ts = float(now if now is not None else time.time())
    now_dt = datetime.fromtimestamp(ts, KST)
    if now_dt.weekday() != 6:  # 6 = Sunday
        return {"ok": True, "summary": "일요일 아님(%s) — GitHub 레이더 대기" % now_dt.strftime("%a"), "written": 0}
    st_path = pathlib.Path(_state_path) if _state_path else GH_STATE
    seen_path = pathlib.Path(_seen_path) if _seen_path else GH_SEEN
    prop_dir = pathlib.Path(_proposals_dir) if _proposals_dir else GH_PROPOSALS
    week = now_dt.strftime("%G-W%V")
    try:
        st = json.loads(st_path.read_text(encoding="utf-8")) if st_path.is_file() else {}
    except Exception:
        st = {}
    if st.get("week") == week:
        return {"ok": True, "summary": "이번 주(%s) 이미 실행 — 건너뜀" % week, "written": 0}
    load1 = float(_loadavg1 if _loadavg1 is not None else _read_loadavg1())
    if load1 >= LOAD_GATE:
        return {"ok": True, "summary": "부하 게이트(load1=%.2f >= %.1f) — 다음 실행 재시도" % (load1, LOAD_GATE), "written": 0}
    if not apply:
        return {"ok": True, "summary": "일요일 %s 주간 레이더 미리보기(load1=%.2f) — --apply 로 실행" % (week, load1), "written": 0}

    cutoff_iso = (now_dt - timedelta(days=GH_CUTOFF_DAYS)).strftime("%Y-%m-%dT%H:%M:%SZ")
    try:
        seen = set(x.strip() for x in seen_path.read_text(encoding="utf-8").splitlines() if x.strip())
    except OSError:
        seen = set()
    fetch = _fetch or _github_search
    known = set(seen)
    new_seen_all, all_cands, errors = set(seen), [], 0
    for q, min_stars in GH_QUERIES:
        try:
            items = fetch(q)
        except Exception:
            errors += 1
            continue
        cands = filter_gh_candidates(items, new_seen_all, cutoff_iso, min_stars=min_stars)
        all_cands.extend(cands)
    new_seen = new_seen_all - known
    written, files = 0, []
    for c in all_cands[:10]:
        fp = _write_gh_proposal(c, prop_dir, now_dt)
        if fp is not None:
            written += 1
            files.append(fp.name)
            new_seen.add(c["repo"])
    try:
        seen_path.parent.mkdir(parents=True, exist_ok=True)
        with seen_path.open("a", encoding="utf-8") as fh:
            for repo in sorted(new_seen):
                fh.write(repo + "\n")
        st_path.write_text(json.dumps({
            "week": week, "ran_at": now_dt.isoformat(timespec="seconds"),
            "load1": load1, "written": written, "errors": errors, "files": files,
        }, ensure_ascii=False, indent=1), encoding="utf-8")
    except OSError:
        pass
    return {"ok": True, "written": written, "errors": errors, "files": files,
            "summary": "GitHub 신상 레이더 %s: 제안함 카드 %d건(오류 %d쿼리)" % (week, written, errors)}


# ============================================================================
# zero_routines.py r34 훅
# ============================================================================
def run_routine(apply: bool = False, notify_cmd: str = "n100-notify") -> dict:
    detail, parts, ok_all = [], [], True
    # (1) 슬림 라우터: 상태만 점검(로컬 6파일 읽기)
    try:
        if not _enabled("INV_SKILL_CORE"):
            parts.append("스킬라우터 OFF")
        else:
            sm = load_inv_skill_text_map()
            name, slim = pick_inv_skill_slim("NVDA 약세론", sm)
            sizes = {k: len(v) for k, v in sm.items()}
            parts.append("스킬6종 %d/6 로드(<=%d자 라우팅)" % (len(sm), 2500))
            detail.append("pick_inv_skill_slim('NVDA 약세론') -> %s (%d자) · 원본 크기 %s" % (name, len(slim), sizes))
    except Exception as e:
        ok_all = False
        parts.append("스킬라우터 ERR:%s" % type(e).__name__)

    # (2) 찬반 토론 카드
    try:
        r2 = collect_debate_cards(apply=apply, notify_cmd=notify_cmd)
        parts.append(r2.get("summary", ""))
        for it in (r2.get("items") or [])[:6]:
            detail.append("debate %s score=%+d %s" % (it["ticker"], it["score"], it["verdict"]))
        if not r2.get("ok", True):
            ok_all = False
    except Exception as e:
        ok_all = False
        parts.append("찬반카드 ERR:%s" % type(e).__name__)

    # (3) 주간 GitHub 레이더
    try:
        r3 = run_weekly_gh_radar(apply=apply)
        parts.append(r3.get("summary", ""))
        for fn in (r3.get("files") or [])[:10]:
            detail.append("ghradar -> 제안함/" + fn)
    except Exception as e:
        ok_all = False
        parts.append("GH레이더 ERR:%s" % type(e).__name__)

    return {"name": "r34_invest_core3", "field": "생활·돈", "ok": ok_all,
            "summary": " | ".join(p for p in parts if p), "detail": detail}


# ============================================================================
# 자체 시험 + CLI
# ============================================================================
def selftest() -> int:
    import tempfile
    errs = []

    # (1) 슬림 라우터
    sm = load_inv_skill_text_map()
    if len(sm) != 6:
        errs.append("skill_map %d/6" % len(sm))
    for nm in INV_CORE_NAMES:
        n, txt = pick_inv_skill_slim(nm.split("-")[0] + " " + INV_CORE_6[nm][0], sm)
        if len(txt) > 2500:
            errs.append("max_chars 초과 %s %d" % (n, len(txt)))
    cases = [("배당 분석해줘", "dividend-analysis"), ("매매 복기", "trade-postmortem"),
             ("실적 발표 전", "earnings-preview"), ("리스크 스트레스", "risk-stress-test"),
             ("일정 정리", "catalyst-calendar"), ("약세론 써줘", "bear-case"), ("NVDA 어때", "bear-case")]
    for q, want in cases:
        got, _ = pick_inv_skill_slim(q, sm)
        if got != want:
            errs.append("route %r -> %s (want %s)" % (q, got, want))
    os.environ["INV_SKILL_CORE"] = "0"
    if pick_inv_skill_slim("배당", sm) != ("off", ""):
        errs.append("INV_SKILL_CORE=0 미작동")
    os.environ.pop("INV_SKILL_CORE", None)

    # (2) 찬반 카드 + 쿨다운
    c = build_zero_debate_card("NVDA", ["a", "b", "c", "d"], [], False, True)
    if not (c["score"] == 3 and len(c["bull"]) == 3 and c["verdict"] == "긍정 우세(참고)"):
        errs.append("bull cap %s" % c)
    c2 = build_zero_debate_card("X", [], ["r1", "r2"], True, False)
    if not (c2["score"] == -3 and c2["verdict"] == "주의(재점검)"):
        errs.append("bear cap %s" % c2)
    c3 = build_zero_debate_card("X", ["a"], ["b"], False, False)
    if not (c3["score"] == 0 and c3["verdict"] == "중립(관망 권장)"):
        errs.append("neutral %s" % c3)
    ls = {}
    t0 = 1_700_000_000.0
    if should_push_ntfy("NVDA:UP", 1, ls, t0):
        errs.append("|score|<2 푸시됨")
    if not should_push_ntfy("NVDA:UP", 2, ls, t0):
        errs.append("첫 푸시 안 됨")
    if should_push_ntfy("NVDA:UP", 2, ls, t0 + 3600):
        errs.append("6시간 쿨다운 무시")
    if not should_push_ntfy("NVDA:UP", 2, ls, t0 + 21600):
        errs.append("쿨다운 후 푸시 안 됨")
    os.environ["INVEST_DEBATE_V1"] = "0"
    if should_push_ntfy("TSLA:UP", 3, {}, 5000.0):
        errs.append("INVEST_DEBATE_V1=0 미작동")
    os.environ.pop("INVEST_DEBATE_V1", None)

    # (3) GitHub 레이더 필터 + 게이트
    now_iso = (datetime.now(KST) - timedelta(days=1)).strftime("%Y-%m-%dT%H:%M:%SZ")
    old_iso = (datetime.now(KST) - timedelta(days=200)).strftime("%Y-%m-%dT%H:%M:%SZ")
    cutoff = (datetime.now(KST) - timedelta(days=90)).strftime("%Y-%m-%dT%H:%M:%SZ")
    items = [
        {"full_name": "ok/repo", "stargazers_count": 120, "forks_count": 10, "archived": False,
         "pushed_at": now_iso, "html_url": "https://github.com/ok/repo", "license": {"spdx_id": "MIT"},
         "description": "stock skill", "topics": ["invest"]},
        {"full_name": "seen/repo", "stargazers_count": 120, "forks_count": 10, "archived": False,
         "pushed_at": now_iso, "html_url": "u", "license": None, "description": "", "topics": []},
        {"full_name": "arch/repo", "stargazers_count": 120, "forks_count": 10, "archived": True,
         "pushed_at": now_iso, "html_url": "u", "license": None, "description": "", "topics": []},
        {"full_name": "starved/repo", "stargazers_count": 5, "forks_count": 10, "archived": False,
         "pushed_at": now_iso, "html_url": "u", "license": None, "description": "", "topics": []},
        {"full_name": "stale/repo", "stargazers_count": 120, "forks_count": 10, "archived": False,
         "pushed_at": old_iso, "html_url": "u", "license": None, "description": "", "topics": []},
        {"full_name": "risky/repo", "stargazers_count": 120, "forks_count": 10, "archived": False,
         "pushed_at": now_iso, "html_url": "u", "license": None, "description": "API-Key-Stealer tool", "topics": []},
        {"full_name": "nofork/repo", "stargazers_count": 120, "forks_count": 1, "archived": False,
         "pushed_at": now_iso, "html_url": "u", "license": None, "description": "", "topics": []},
    ]
    seen = {"seen/repo"}
    got = filter_gh_candidates(items, seen, cutoff, min_stars=30)
    if [g["repo"] for g in got] != ["ok/repo"] or "ok/repo" not in seen:
        errs.append("filter_gh_candidates %s" % [g["repo"] for g in got])
    os.environ["GH_RADAR_V1"] = "0"
    if filter_gh_candidates(items, set(), cutoff) != []:
        errs.append("GH_RADAR_V1=0 미작동")
    os.environ.pop("GH_RADAR_V1", None)

    with tempfile.TemporaryDirectory() as td:
        tdp = pathlib.Path(td)
        (tdp / "seen.txt").write_text("seen/repo\n", encoding="utf-8")
        # 월요일 → 대기
        mon = datetime(2026, 12, 21, 10, 0, tzinfo=KST).timestamp()  # Monday
        r = run_weekly_gh_radar(apply=True, now=mon, _loadavg1=3.0,
                                _state_path=tdp / "st.json", _seen_path=tdp / "seen.txt",
                                _proposals_dir=tdp / "제안함")
        if "일요일 아님" not in r["summary"]:
            errs.append("monday gate %s" % r)
        # 일요일 + 부하 13 → 게이트
        sun = datetime(2026, 12, 27, 21, 0, tzinfo=KST).timestamp()
        r = run_weekly_gh_radar(apply=True, now=sun, _loadavg1=13.0,
                                _state_path=tdp / "st.json", _seen_path=tdp / "seen.txt",
                                _proposals_dir=tdp / "제안함")
        if "부하 게이트" not in r["summary"]:
            errs.append("load gate %s" % r)
        # 일요일 + 부하 6 → 미리보기(네트워크 없음)
        r = run_weekly_gh_radar(apply=False, now=sun, _loadavg1=6.0,
                                _state_path=tdp / "st.json", _seen_path=tdp / "seen.txt",
                                _proposals_dir=tdp / "제안함")
        if "미리보기" not in r["summary"]:
            errs.append("sunday preview %s" % r)
        # 일요일 + apply=True (가짜 fetch) → 제안함 카드 1건 + 주 1회 잠금
        r = run_weekly_gh_radar(apply=True, now=sun, _loadavg1=6.0,
                                _fetch=lambda q: items if "ai-agent" in q else [],
                                _state_path=tdp / "st.json", _seen_path=tdp / "seen.txt",
                                _proposals_dir=tdp / "제안함")
        if r.get("written") != 1:
            errs.append("sunday apply written=%s" % r.get("written"))
        r2 = run_weekly_gh_radar(apply=True, now=sun + 900, _loadavg1=6.0, _fetch=lambda q: items,
                                 _state_path=tdp / "st.json", _seen_path=tdp / "seen.txt",
                                 _proposals_dir=tdp / "제안함")
        if "이미 실행" not in r2["summary"]:
            errs.append("week lock %s" % r2)

    if errs:
        print("SELFTEST_FAIL:", "; ".join(errs))
        return 1
    print("SELFTEST_OK: skill6 slim<=2500, debate -3..+3 & 6h cooldown, gh filter & Sunday/load12 gate, flags=0 off")
    return 0


def main(argv=None) -> int:
    argv = list(argv if argv is not None else __import__("sys").argv[1:])
    if "--selftest" in argv:
        return selftest()
    apply = "--apply" in argv
    notify_cmd = "n100-notify"
    for a in argv:
        if a.startswith("--notify-cmd="):
            notify_cmd = a.split("=", 1)[1]
    res = run_routine(apply=apply, notify_cmd=notify_cmd)
    print(json.dumps(res, ensure_ascii=False, indent=1))
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_inv_core3', 1, True)
    raise SystemExit(main())
