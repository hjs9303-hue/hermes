#!/usr/bin/env python3
"""N100 정본 0토큰 스크립트 라우터 (zero_script_router) — 2026-12-26 구축.

skill_router.py 패턴을 그대로 따른다:
  SSOT 맵  ~/.hermes/scripts/zero_script_map.json  (common + teams{support,exec,hq})
  스크립트  모두 ~/.hermes/scripts/<이름>.py 실존 파일만 등록(--check-exists 100%).
  점수     문장에 키워드가 들어 있으면 키워드 길이만큼(ASCII는 소문자 대조) 합산,
           id/스크립트 이름이 그대로 나오면 +20. 점수 높은 순 상위 1~3건만 반환.

롤백(1초): ZERO_SCRIPT_ROUTER_V1=0 이면 아무 매칭도 하지 않고 BYPASS로 끝난다(rc 0).
  (맵 파일·기존 파일은 일절 수정하지 않는다. 신규 파일 2개뿐.)

사용법
  zero_script_router.py --match "<문장>" [--team support|exec|hq] [--json]
      -> 상위 1~3건: script · core_pillar · tier · safe_readonly · score · matched_team
         --team 을 주면 common + 그 팀 오버레이만 후보(matched_team=common|support|exec|hq).
  zero_script_router.py --list [--team ...]   전체(또는 팀) 목록 — 통독용이 아니라 검색용
  zero_script_router.py --check-exists        맵의 모든 script 절대경로 실존 전수 검사(100% 기대)
  zero_script_router.py --selftest            합성 시험 + 3팀 실측 매칭 + 상한·차단·바이패스 시험
  zero_script_router.py --consume "<문장>" [--team ...] [--ticket <id>] [--json]
      -> 매칭 상위 결과 중 SAFE_ALLOWLIST(읽기/점검 전용) 1건만 실제 실행(rc·ms 반환, 영수증 기록).
         allowlist 밖(수정/쓰기 가능)은 실행하지 않고 mode="hint_only"로 차단.
         롤백(1초): ZERO_ROUTER_CONSUME_V1=0 → 아무것도 실행하지 않고 mode="flag_off".
         드라이런: ZERO_ROUTER_DRYRUN=1 → mode="dry_run". 영수증 ZERO_ROUTER_CONSUME_RECEIPT 경로 재정의 가능.
  zero_script_router.py --pre-route "<문장>" [--json]
      -> TANGIBLE10 V1 t01_zero_token_pre_router 0토큰 사전 라우팅 결과(route·zero_token·handler·reason).
         기본 ON · 1초 롤백: TANGIBLE10_V1=0(또는 ENV=0) → enabled=false(BYPASS, 매칭 결과에 키 없음).

종료 코드: 0 성공 · 1 오류(맵 없음/팀 오류) · 2 인자 오류 · 3 비공개 경로 차단 · 4 자체시험 실패
"""
import json
import os
import subprocess
import sys
import time

HERE = os.path.dirname(os.path.abspath(__file__))
MAP_PATH = os.environ.get("ZERO_SCRIPT_MAP") or os.path.join(HERE, "zero_script_map.json")
ROUTER_ON = os.environ.get("ZERO_SCRIPT_ROUTER_V1", "1").strip().lower() not in ("0", "false", "off", "no")


def _router_on():
    """매 호출 시점의 ZERO_SCRIPT_ROUTER_V1 로 판정(롤백 1초) — 맵 조회보다 먼저 본다."""
    return os.environ.get("ZERO_SCRIPT_ROUTER_V1", "1").strip().lower() not in ("0", "false", "off", "no")
MAX_MATCH = 3
HIT_LOG = os.environ.get("ZERO_SCRIPT_HIT_LOG") or os.path.join(HERE, "zero_script_hits.jsonl")  # 0이면 기록 끔
DEFAULT_SCRIPTS_ROOT = "/home/fred9303/.hermes/scripts"

# ───────── 261228 ZERO_ROUTER_CONSUME_V1: SAFE_ALLOWLIST 읽기/점검 전용 실소비 ─────────
# 기본 ON · 1초 롤백: ZERO_ROUTER_CONSUME_V1=0 → 어떤 스크립트도 실행하지 않음(mode=flag_off).
# allowlist 밖(수정/쓰기 가능)은 절대 실행하지 않고 mode="hint_only"로 돌려준다. 신규 파일/데몬 0.
CONSUME_FLAG = "ZERO_ROUTER_CONSUME_V1"
# 261228 HW4(유휴 고속도로 #6): 실측 24h 매칭 865건 중 기존 allowlist 3종 해당은 3건(전부 카나리)뿐이고
#   자연 소비 0건이었다. safe_readonly 상위 중 무인자·읽기 전용 실측(0.45~0.52초, rc=0) 통과 2종을 추가한다.
#   load_gate 는 무인자면 persist=True(상태 쓰기)라 --summary(check persist=False) 고정 인자로만 실행한다.
#   1초 롤백: ZERO_ROUTER_ALLOWLIST_WIDE_V1=0 → 기존 3종 allowlist·고정 인자 없음 그대로.
ALLOWLIST_WIDE_FLAG = "ZERO_ROUTER_ALLOWLIST_WIDE_V1"
SAFE_ALLOWLIST_BASE = frozenset({"hq_guard_lint", "skill_bug_scan", "app_boundary_lint"})
SAFE_ALLOWLIST_WIDE = frozenset(set(SAFE_ALLOWLIST_BASE) | {"load_gate", "queue_auto_triage"})


def _wide_allowlist_on():
    return os.environ.get(ALLOWLIST_WIDE_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


SAFE_ALLOWLIST = SAFE_ALLOWLIST_WIDE if _wide_allowlist_on() else SAFE_ALLOWLIST_BASE
# allowlist 스크립트 고정 인자 — 무인자 실행이 상태를 쓰는 스크립트만 읽기 전용 모드 인자를 붙인다.
SAFE_ALLOWLIST_ARGS = {"load_gate": ["--summary"]} if _wide_allowlist_on() else {}
CONSUME_TIMEOUT_DEFAULT = 12.0
CONSUME_RECEIPT_DEFAULT = os.path.join(os.path.dirname(HERE), "state", "zero_router_consume.jsonl")

TEAMS = ("support", "exec", "hq")
TIERS = ("fast", "bulk", "smart")
REQUIRED_KEYS = ("id", "script", "keywords", "core_pillar", "tier", "safe_readonly")
CORE_PILLARS = (
    "core-5why-truth", "core-verify-gate", "core-queue-ops", "core-zero-token",
    "core-safety-backup-auth", "core-app-ui-design", "core-invest-engine",
    "core-invest-playbooks", "core-ingest-tg-yt", "core-study-textbook",
    "core-infra-proxy", "core-web-crawl", "core-skill-template",
)
# skill_router 와 같은 입구 차단: 비공개 경로는 매칭 전에 거부한다.
_BLOCK_PATHS = ("인우/", "/인우", "flag")

NOTE = ("# 이 밖의 스크립트는 필요할 때만 다시 묻기: python3 " + os.path.join(HERE, "zero_script_router.py")
        + ' --team support|exec|hq --match "<더 구체적인 낱말>" — --list 전체 통독 금지')


def _load_map():
    try:
        with open(MAP_PATH, encoding="utf-8") as fh:
            d = json.load(fh)
    except Exception:
        return None
    if not isinstance(d, dict):
        return None
    if not isinstance(d.get("common"), list) or not isinstance(d.get("teams"), dict):
        return None
    return d


def _groups(d, team=None):
    """[(team_name, entries)] — common 다음에 요청 팀(없으면 3팀 전부)."""
    out = [("common", d.get("common") or [])]
    tmap = d.get("teams") or {}
    names = [team] if team in TEAMS else list(TEAMS)
    for t in names:
        g = tmap.get(t)
        if isinstance(g, dict):
            g = g.get("entries") or []
        out.append((t, g or []))
    return out


def _blocked_reason(text):
    t = str(text or "")
    for p in _BLOCK_PATHS:
        if p in t:
            return "private_path:" + p
    return ""


def _score_entry(text, low, e):
    score = 0
    hit = []
    for k in (e.get("keywords") or []):
        ks = str(k)
        if not ks:
            continue
        if ks in text or (ks.isascii() and ks.lower() in low):
            score += max(1, len(ks))
            hit.append(ks)
    script = str(e.get("script") or "")
    stem = os.path.splitext(os.path.basename(script))[0]
    if stem and len(stem) >= 4 and stem in text:
        score += 20
        hit.append(stem)
    eid = str(e.get("id") or "")
    if eid and eid in text:
        score += 20
    return score, hit


def _hit(tname, e, score, hit):
    return {
        "id": e.get("id"),
        "script": e.get("script"),
        "core_pillar": e.get("core_pillar"),
        "tier": e.get("tier"),
        "safe_readonly": e.get("safe_readonly") is True,
        "score": int(score),
        "matched_team": tname,
        "hits": hit,
        "desc": e.get("desc", ""),
    }


def match(text, team=None):
    """문장 하나 → 상위 1~3건(없으면 0건). team 을 주면 common+그 팀만."""
    text = str(text or "")
    if not _router_on():
        return {"query": text[:200], "team": team, "blocked": False, "blocked_reason": "",
                "bypass": True, "count": 0, "limit": MAX_MATCH, "hits": []}
    base = {
        "query": text[:200], "team": team, "blocked": False, "blocked_reason": "",
        "count": 0, "limit": MAX_MATCH, "capped": False, "hits": [],
        "map": os.path.basename(MAP_PATH),
    }
    d = _load_map()
    if d is None:
        base["error"] = "zero_script_map_missing"
        return base
    if team is not None and team not in TEAMS:
        base["error"] = "unknown_team:" + str(team)
        return base
    reason = _blocked_reason(text)
    if reason:
        base["blocked"] = True
        base["blocked_reason"] = reason
        return base
    try:
        cap = int(d.get("max_match") or MAX_MATCH)
    except Exception:
        cap = MAX_MATCH
    cap = max(1, min(cap, MAX_MATCH))
    base["limit"] = cap
    low = text.lower()
    scored = []
    idx = 0
    for tname, entries in _groups(d, team):
        for e in entries:
            if not isinstance(e, dict):
                idx += 1
                continue
            sc, hit = _score_entry(text, low, e)
            if sc > 0:
                scored.append((sc, idx, tname, e, hit))
            idx += 1
    scored.sort(key=lambda x: (-x[0], x[1]))
    hits = scored[:cap]
    hits = _route_post_dispatch({"team": team, "query": text[:200], "scored": scored, "cap": cap}, hits)  # [STEP3 261229] zr_route_hook_adapter.dispatch_post_route (OFF=0이면 무동작)
    base["hits"] = [_hit(t, e, sc, h) for sc, _, t, e, h in hits]
    base["count"] = len(base["hits"])
    base["capped"] = len(scored) > len(hits)
    base["matched"] = len(scored)
    pre = _tangible10_pre_route(text)  # [261230 TANGIBLE10_V1] t01 0토큰 사전 라우팅 (OFF=0이면 키 없음)
    if pre is not None:
        base["tangible10"] = pre
    return base


def check_exists(d=None, team=None):
    """맵의 모든 script 가 절대경로·.py·scripts_root 아래·실존인지 전수 검사."""
    d = d if d is not None else _load_map()
    if d is None:
        return {"ok": False, "error": "zero_script_map_missing", "total": 0, "exists": 0,
                "percent": 0.0, "missing": [], "bad": [], "duplicate_ids": [], "groups": {}}
    # 경로 포함 검사는 lexical(문자열) 기준 — scripts_root 안의 심볼릭 링크(예: venv 모듈)도
    # 등록 경로가 scripts_root 안이고 isfile()이 참이면 실존으로 본다.
    root = os.path.normpath(str(d.get("scripts_root") or DEFAULT_SCRIPTS_ROOT))
    groups = {}
    missing = []
    bad = []
    seen = set()
    dup_ids = []
    total = 0
    exists = 0
    for tname, entries in _groups(d, team):
        g_total = 0
        g_ok = 0
        for e in entries:
            total += 1
            g_total += 1
            if not isinstance(e, dict):
                bad.append(("?", "not_dict", str(e)[:60]))
                continue
            eid = e.get("id")
            if eid in seen:
                dup_ids.append(eid)
            seen.add(eid)
            p = str(e.get("script") or "")
            if not p.startswith("/"):
                bad.append((eid, "not_absolute", p))
                continue
            if not p.endswith(".py"):
                bad.append((eid, "not_py", p))
                continue
            if not os.path.normpath(p).startswith(root + os.sep):
                bad.append((eid, "outside_scripts_root", p))
                continue
            if os.path.isfile(p):
                g_ok += 1
                exists += 1
            else:
                missing.append((eid, p))
        groups[tname] = {"total": g_total, "exists": g_ok}
    ok = (total > 0) and not missing and not bad and not dup_ids
    percent = round(100.0 * exists / total, 1) if total else 0.0
    return {"ok": ok, "total": total, "exists": exists, "percent": percent,
            "missing": missing, "bad": bad, "duplicate_ids": dup_ids, "groups": groups}


def cmd_check_exists(team=None):
    d = _load_map()
    if d is None:
        print("ERROR zero_script_map 없음/파싱 실패: %s" % MAP_PATH)
        return 1
    res = check_exists(d, team)
    labels = d.get("team_labels") or {}
    print("zero_script_map.json 실존 검사 (%s)" % MAP_PATH)
    for tname, g in res["groups"].items():
        print("  %-8s(%s): %d/%d" % (tname, labels.get(tname, tname), g["exists"], g["total"]))
    print("  " + "-" * 46)
    print("  합계: %d/%d (%.1f%%) · 없는 파일 %d건 · 형식 위반 %d건 · 중복 id %d건"
          % (res["exists"], res["total"], res["percent"],
             len(res["missing"]), len(res["bad"]), len(res["duplicate_ids"])))
    for eid, p in res["missing"]:
        print("  MISSING %s %s" % (eid, p))
    for eid, why, p in res["bad"]:
        print("  BAD %s %s %s" % (eid, why, p))
    for eid in res["duplicate_ids"]:
        print("  DUP_ID %s" % eid)
    print("RESULT: " + ("PASS (100%)" if res["ok"] else "FAIL"))
    return 0 if res["ok"] else 1


def cmd_list(team=None):
    d = _load_map()
    if d is None:
        print("ERROR zero_script_map 없음/파싱 실패: %s" % MAP_PATH)
        return 1
    groups = _groups(d, team)
    labels = d.get("team_labels") or {}
    total = sum(len(es) for _, es in groups)
    print("# zero_script_map.json %d개 (max_match=%s) — 통독 금지, --match 로 고른 것만 실행"
          % (total, d.get("max_match", MAX_MATCH)))
    for tname, entries in groups:
        print("== %s (%s) %d개" % (tname, labels.get(tname, tname), len(entries)))
        for e in entries:
            if not isinstance(e, dict):
                continue
            ro = "RO" if e.get("safe_readonly") else "RW"
            print("%s\t%s\t%s\t%s\t%s\t%s" % (
                e.get("id", ""), e.get("tier", ""), ro, e.get("core_pillar", ""),
                e.get("script", ""), e.get("desc", "")))
    print(NOTE)
    return 0



def _log_hit(res, team=None):
    # 적중 소비 측정 한 줄. 질의 원문은 남기지 않는다. ZERO_SCRIPT_HIT_LOG=0 이면 끔.
    if HIT_LOG == "0":
        return
    try:
        import time
        rec = {"ts": int(time.time()), "team": team or "", "count": res.get("count", 0),
               "matched": res.get("matched", res.get("count", 0)),
               "ids": [h.get("id", "") for h in res.get("hits", [])]}
        with open(HIT_LOG, "a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def _consume_on():
    """ZERO_ROUTER_CONSUME_V1=0/false/off/no → 1초 롤백(미실행 flag_off)."""
    return os.environ.get(CONSUME_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _consume_dryrun():
    return os.environ.get("ZERO_ROUTER_DRYRUN", "0").strip().lower() in ("1", "true", "on", "yes")


def _consume_receipt_path():
    return os.environ.get("ZERO_ROUTER_CONSUME_RECEIPT") or CONSUME_RECEIPT_DEFAULT


def _consume_script_name(route):
    if not isinstance(route, dict):
        return ""
    base = os.path.basename(str(route.get("script") or ""))
    return base[:-3] if base.endswith(".py") else base


def _consume_allowed(route):
    """읽기/점검 전용 SAFE_ALLOWLIST 인지 검사: 맵 safe_readonly True + scripts 루트 바로 아래 실존 .py."""
    if not isinstance(route, dict):
        return False, "bad_route"
    if route.get("safe_readonly") is not True:
        return False, "not_readonly"
    name = _consume_script_name(route)
    if name not in SAFE_ALLOWLIST:
        return False, "not_in_allowlist"
    root = os.path.normpath(HERE)
    script = str(route.get("script") or "")
    p = os.path.normpath(script) if script else ""
    if (not p or not p.startswith(root + os.sep) or not p.endswith(".py")
            or os.path.dirname(p) != root):
        return False, "outside_scripts_root"
    if not os.path.isfile(p):
        return False, "missing_file"
    return True, ""


def _record_consume_receipt(res):
    """실소비 영수증 1줄(JSONL) append — 질의 원문·출력 원문은 저장하지 않는다."""
    try:
        import fcntl
        rec = dict(res)
        rec.setdefault("ts", int(time.time()))
        rec["model_calls"] = 0
        path = _consume_receipt_path()
        d = os.path.dirname(path)
        if d and not os.path.isdir(d):
            os.makedirs(d, exist_ok=True)
        with open(path, "a", encoding="utf-8") as fh:
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_EX)
            except Exception:
                pass
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
            try:
                fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
            except Exception:
                pass
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


def consume_route(route, ticket_id="", timeout=None):
    """매칭 1건 소비: SAFE_ALLOWLIST 읽기/점검만 실제 실행, 그 밖은 mode="hint_only" 차단.
    반환: {consumed, mode, script_id, ...} — flag_off / hint_only / dry_run / consumed / ran_failed.
    """
    sid = str(route.get("id") or _consume_script_name(route)) if isinstance(route, dict) else ""
    if not _consume_on():
        return {"consumed": False, "mode": "flag_off", "script_id": sid, "reason": "flag_off"}
    ok, why = _consume_allowed(route)
    if not ok:
        return {"consumed": False, "mode": "hint_only", "script_id": sid, "reason": why}
    name = _consume_script_name(route)
    if _consume_dryrun():
        _dr = {"consumed": False, "mode": "dry_run", "script_id": sid, "script": name + ".py"}
        if SAFE_ALLOWLIST_ARGS.get(name):
            _dr["args"] = list(SAFE_ALLOWLIST_ARGS.get(name))
        return _dr
    script = os.path.normpath(str(route.get("script")))
    try:
        to = float(timeout if timeout is not None else os.environ.get(
            "ZERO_ROUTER_CONSUME_TIMEOUT", CONSUME_TIMEOUT_DEFAULT))
    except Exception:
        to = CONSUME_TIMEOUT_DEFAULT
    t0 = time.time()
    rc, err = 125, ""
    argv_extra = list(SAFE_ALLOWLIST_ARGS.get(name, []))
    try:
        pr = subprocess.run([sys.executable, script] + argv_extra, capture_output=True, text=True,
                            timeout=max(0.1, to))
        rc = int(pr.returncode)
    except subprocess.TimeoutExpired:
        rc, err = 124, "timeout"
    except Exception as exc:  # noqa: BLE001 — 실행 실패도 프로세스를 죽이지 않는다
        rc, err = 125, type(exc).__name__
    ms = int((time.time() - t0) * 1000)
    res = {"consumed": rc == 0, "mode": "consumed" if rc == 0 else "ran_failed",
           "script_id": sid, "script": name + ".py", "rc": rc, "ms": ms,
           "ticket_id": str(ticket_id or ""), "model_calls": 0}
    if argv_extra:
        res["args"] = argv_extra
    if err:
        res["error"] = err
    _record_consume_receipt(res)
    try:  # [COMBO-B 261229] 영속 스탯 되쓰기 훅 — ROUTER_V2_STATS_WRITEBACK=1 일 때만 기록(기본 0 = 무동작)
        from router_v2_modules import stats_updater as _su_stat
        _su_stat.record_outcome(res.get("script_id"), ok=(rc == 0), elapsed_ms=ms)
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return res


def consume_zero_route(route, ticket_id=""):
    """호출자용 별칭 — Gemini 설계의 consume_zero_route(route, ticket_id) 이름과 맞춤."""
    return consume_route(route, ticket_id=ticket_id)


def consume_match(text, team=None, ticket_id=""):
    """문장 매칭 결과를 소비한다 — 호출당 allowlist 읽기/점검 최대 1건 실행, 나머지는 hint_only."""
    res = match(text, team)
    _log_hit(res, team)
    out = {"query": str(text or "")[:200], "team": team, "ticket_id": str(ticket_id or ""),
           "blocked": bool(res.get("blocked")), "blocked_reason": res.get("blocked_reason", ""),
           "error": res.get("error", ""), "consume_enabled": _consume_on(),
           "consumed_count": 0, "hint_only_count": 0, "results": []}
    if res.get("blocked") or res.get("error"):
        return out
    ran_one = False
    for h in res.get("hits") or []:
        sid = h.get("id")
        ok, why = _consume_allowed(h)
        if not _consume_on():
            r = {"consumed": False, "mode": "flag_off", "script_id": sid, "reason": "flag_off"}
        elif ok and not ran_one:
            r = consume_route(h, ticket_id)
            ran_one = r.get("mode") in ("consumed", "ran_failed")
        elif ok:
            r = {"consumed": False, "mode": "hint_only", "script_id": sid, "reason": "cap_one_per_call"}
        else:
            r = {"consumed": False, "mode": "hint_only", "script_id": sid, "reason": why}
        r = dict(r)
        r["id"] = sid
        r["script"] = os.path.basename(str(h.get("script") or ""))
        out["results"].append(r)
        if r.get("mode") == "consumed":
            out["consumed_count"] += 1
        elif r.get("mode") == "hint_only":
            out["hint_only_count"] += 1
    return out


def cmd_consume(text, team=None, ticket_id="", as_json=False):
    out = consume_match(text, team, ticket_id)
    if as_json:
        print(json.dumps(out, ensure_ascii=False))
        if out.get("blocked"):
            return 3
        if out.get("error"):
            return 1
        return 0
    if out.get("blocked"):
        print("BLOCKED " + str(out.get("blocked_reason")))
        return 3
    if out.get("error"):
        print("ERROR " + str(out.get("error")))
        return 1
    for r in out["results"]:
        extra = (" rc=%s ms=%s" % (r.get("rc"), r.get("ms"))) if "rc" in r else (" reason=" + str(r.get("reason") or ""))
        print("[%s] id=%s mode=%s script=%s%s" % (
            "OK" if r.get("mode") == "consumed" else "-", r.get("id"), r.get("mode"), r.get("script"), extra))
    print("CONSUME consumed=%d hint_only=%d flag=%s" % (
        out.get("consumed_count", 0), out.get("hint_only_count", 0), "on" if out.get("consume_enabled") else "off"))
    return 0


def cmd_match(text, team=None, as_json=False):
    res = match(text, team)
    _log_hit(res, team)
    if as_json:
        print(json.dumps(res, ensure_ascii=False))
        if res.get("blocked"):
            return 3
        if res.get("error"):
            return 1
        return 0
    if res.get("blocked"):
        print("BLOCKED " + str(res.get("blocked_reason")))
        return 3
    if res.get("error"):
        print("ERROR " + str(res.get("error")))
        return 1
    if not res["hits"]:
        print("매칭 0건 — " + NOTE)
        return 0
    for i, h in enumerate(res["hits"], 1):
        print("[%d] score=%d matched_team=%s tier=%s safe_readonly=%s core_pillar=%s"
              % (i, h["score"], h["matched_team"], h["tier"],
                 str(h["safe_readonly"]).lower(), h["core_pillar"]))
        print("    script: %s" % h["script"])
        print("    id: %s  hit: %s%s" % (h["id"], ", ".join(h["hits"]),
                                         ("  desc: " + h["desc"]) if h.get("desc") else ""))
    if res.get("capped"):
        print("(상위 %d건만 표시 — 전체 매치 %d건)" % (res["count"], res.get("matched", res["count"])))
    print(NOTE)
    return 0


def _bypass(args):
    print("BYPASS zero_script_router: ZERO_SCRIPT_ROUTER_V1=0 (라우터 꺼짐, 1초 롤백)", file=sys.stderr)
    if "--json" in args:
        print(json.dumps({"bypass": True, "count": 0, "limit": MAX_MATCH, "hits": []}, ensure_ascii=False))
    return 0


def selftest():
    """합성 시험 + 3팀 실측 매칭 + 상한·격리·차단·바이패스·실존 전수 자체 시험. 실패 시 rc 4."""
    fails = []
    total = 0

    def check(ok, msg):
        nonlocal total
        total += 1
        if not ok:
            fails.append(msg)

    d = _load_map()
    check(d is not None, "맵 로드 실패: %s" % MAP_PATH)
    if d is None:
        print("자체 시험 실패: 맵 없음 %s" % MAP_PATH)
        return 4
    root = str(d.get("scripts_root") or DEFAULT_SCRIPTS_ROOT)

    # 1) 맵 구조·필수 키·값 검증
    groups = _groups(d)
    check(len(groups) == 4, "그룹이 common+3팀이 아님: %s" % [g[0] for g in groups])
    for tname, entries in groups:
        check(len(entries) > 0, "빈 그룹: %s" % tname)
        for e in entries:
            eid = e.get("id") if isinstance(e, dict) else "?"
            if not isinstance(e, dict):
                check(False, "항목이 dict 아님: %s" % eid)
                continue
            check(all(k in e for k in REQUIRED_KEYS), "필수 키 누락: %s -> %s"
                  % (eid, [k for k in REQUIRED_KEYS if k not in e]))
            check(isinstance(e.get("keywords"), list) and len(e.get("keywords") or []) > 0,
                  "keywords 비었음: %s" % eid)
            check(e.get("tier") in TIERS, "tier 값 이상: %s %s" % (eid, e.get("tier")))
            check(isinstance(e.get("safe_readonly"), bool), "safe_readonly bool 아님: %s" % eid)
            check(e.get("core_pillar") in CORE_PILLARS, "core_pillar 13기둥 밖: %s %s"
                  % (eid, e.get("core_pillar")))
            p = str(e.get("script") or "")
            check(p.startswith("/") and p.endswith(".py"), "script 경로 형식 이상: %s %s" % (eid, p))
            check(os.path.normpath(p).startswith(os.path.normpath(root) + os.sep),
                  "scripts_root 밖 경로: %s %s" % (eid, p))
            check(os.path.isfile(p), "실존 안 함: %s %s" % (eid, p))
    ids = [e.get("id") for _, es in groups for e in es if isinstance(e, dict)]
    check(len(ids) == len(set(ids)), "중복 id 있음")

    # 2) 합성 매칭 (팀 필터 포함)
    synth = [
        ("큐 보드에서 대기 티켓 목록 보여줘", None, "queue_board.py"),
        ("스킬 라우터로 맞는 기둥 스킬 찾아줘", None, "skill_router.py"),
        ("정본 경로 위반 검사해줘", None, "canonical_verify.py"),
        ("부하 가드 상태 알려줘", None, "load_gate.py"),
        ("빈 폴더 정리해줘", None, "queue_board_prune_empty.py"),
        ("티켓 중복 병합해줘", "support", "ticket_dedup_merge.py"),
        ("비밀키 유출 스캔 돌려줘", "support", "secret_scan_daily.py"),
        ("유튜브 3줄 카드 만들어줘", "support", "yt_3line_cards.py"),
        ("플레이라이트 앱 실사 검수", "exec", "app_deep_qa.py"),
        ("허브보드 갱신해줘", "hq", "build_hub_board.py"),
        ("제미나이 동기화 상태 알려줘", "hq", "zero_token_hub_sync.py"),
    ]
    for q, team, want in synth:
        res = match(q, team)
        check(not res.get("error") and not res.get("blocked"), "합성 매칭 오류 %s: %s" % (q, res.get("error")))
        check(1 <= res["count"] <= 3, "합성 상한 위반 %s -> %d건" % (q, res["count"]))
        check(len(res["hits"]) == res["count"], "hits 길이 불일치 %s" % q)
        for k in ("script", "core_pillar", "tier", "safe_readonly", "score", "matched_team"):
            if res["hits"]:
                check(k in res["hits"][0], "결과 키 누락 %s: %s" % (k, q))
        top = os.path.basename(res["hits"][0]["script"]) if res["hits"] else ""
        check(top == want, "합성 기대 불일치 %s -> %s (기대 %s)" % (q, top, want))
        if team and res["hits"]:
            check(res["hits"][0]["matched_team"] in ("common", team),
                  "팀 필터 누수 %s: %s" % (q, res["hits"][0]["matched_team"]))
        for h in res["hits"]:
            check(os.path.isfile(h["script"]), "결과 스크립트 실존 안 함: %s" % h["script"])
            check(h["matched_team"] in ("common", "support", "exec", "hq"), "matched_team 값 이상")

    # 3) 3팀 실측 매칭 (brief 요구: support/exec/hq 각 1건 이상, --team 필터)
    real = [
        ("support", "유튜브 3줄 카드 만들어줘", "yt_3line_cards.py"),
        ("exec", "플레이라이트 앱 실사 검수", "app_deep_qa.py"),
        ("hq", "허브보드 갱신해줘", "build_hub_board.py"),
    ]
    for team, q, want in real:
        res = match(q, team)
        scripts = [os.path.basename(h["script"]) for h in res["hits"]]
        check(bool(res["hits"]) and res["hits"][0]["matched_team"] == team,
              "실측 %s 매칭이 그 팀에서 안 나옴: %s -> %s" % (team, q, res["hits"][:1]))
        check(want in scripts, "실측 %s 기대 불일치: %s -> %s" % (team, q, scripts))

    # 4) 팀 격리 — 다른 팀 전용 키워드는 그 팀 필터에서 0건
    iso = [
        ("플레이라이트 앱 실사 검수", "support"),
        ("허브보드 갱신해줘", "exec"),
        ("유튜브 3줄 카드", "hq"),
    ]
    for q, team in iso:
        res = match(q, team)
        check(res["count"] == 0, "팀 격리 실패 %s(%s) -> %s" % (q, team, [h["id"] for h in res["hits"]]))
    # common 은 어느 팀 필터에서도 후보
    for team in TEAMS:
        res = match("큐 보드", team)
        check(bool(res["hits"]) and res["hits"][0]["matched_team"] == "common"
              and os.path.basename(res["hits"][0]["script"]) == "queue_board.py",
              "common 오버레이 누락 (%s)" % team)

    # 5) 상한 3 강제
    big = ("큐 보드 백업 게이트 부하 가드 스킬 라우터 정본 경로 위반 티켓 중복 병합 "
           "유튜브 3줄 카드 허브보드 제미나이 동기화 플레이라이트 앱 실사 검수")
    res = match(big)
    check(res["limit"] == 3, "상한 limit != 3: %s" % res["limit"])
    check(1 <= res["count"] <= 3, "상한 위반: %d건" % res["count"])
    check(res["capped"] is True, "capped 가 True 여야 함(매치 %d건)" % res.get("matched", 0))
    scores = [h["score"] for h in res["hits"]]
    check(scores == sorted(scores, reverse=True), "점수 내림차순 아님: %s" % scores)

    # 6) 차단·무매치
    res = match("인우/ 폴더 열어줘")
    check(res["blocked"] is True and res["count"] == 0, "비공개 경로 차단 실패: %s" % res.get("blocked"))
    res = match("ㅁㄴㅇㄹ qwerty zzz")
    check(res["count"] == 0 and not res.get("blocked") and not res.get("error"),
          "무매치 처리가 0건 아님: %s" % res["count"])
    res = match("큐 보드", "nope")
    check(bool(res.get("error")), "알 수 없는 팀 오류 처리 없음")

    # 7) 1초 롤백/바이패스 플래그 (ZERO_SCRIPT_ROUTER_V1=0)
    env = dict(os.environ)
    env["ZERO_SCRIPT_ROUTER_V1"] = "0"
    try:
        r = subprocess.run([sys.executable, os.path.abspath(__file__), "--match", "큐 보드", "--json"],
                           capture_output=True, text=True, env=env, timeout=20)
        j = json.loads((r.stdout or "").strip().splitlines()[-1]) if r.stdout.strip() else {}
        check(r.returncode == 0 and j.get("bypass") is True and j.get("count") == 0,
              "바이패스 플래그 실패 rc=%s out=%s" % (r.returncode, r.stdout[:120]))
    except Exception as e:  # noqa: BLE001
        check(False, "바이패스 시험 예외: %s" % e)

    # 8) 실존 전수
    ex = check_exists(d)
    check(ex["ok"] and len(ex["missing"]) == 0 and ex["percent"] == 100.0,
          "실존 전수 실패 %s/%s missing=%s" % (ex.get("exists"), ex.get("total"), ex.get("missing")))

    # 9) 261228 SAFE_ALLOWLIST 실소비 — 허용 읽기 rc=0 · 비허용/쓰기 hint_only · ENV=0 롤백
    route_ok = next((e for _, es in _groups(d) for e in es
                     if isinstance(e, dict) and _consume_script_name(e) in SAFE_ALLOWLIST
                     and e.get("safe_readonly") is True), None)
    check(route_ok is not None, "SAFE_ALLOWLIST 해당 맵 항목 없음")
    if route_ok is not None:
        import tempfile
        _old_env = {k: os.environ.get(k) for k in
                    ("ZERO_ROUTER_CONSUME_V1", "ZERO_ROUTER_DRYRUN", "ZERO_ROUTER_CONSUME_RECEIPT")}
        _tmp_receipt = os.path.join(tempfile.gettempdir(), "zsr_selftest_receipt_%d.jsonl" % os.getpid())
        try:
            os.environ.pop("ZERO_ROUTER_CONSUME_V1", None)
            os.environ.pop("ZERO_ROUTER_DRYRUN", None)
            os.environ["ZERO_ROUTER_CONSUME_RECEIPT"] = _tmp_receipt
            r_ok = consume_route(route_ok, ticket_id="SELFTEST")
            check(r_ok.get("mode") == "consumed" and r_ok.get("rc") == 0 and r_ok.get("consumed") is True,
                  "허용 읽기 소비 실패: %s" % r_ok)
            check(os.path.isfile(_tmp_receipt) and os.path.getsize(_tmp_receipt) > 0, "소비 영수증 미기록")
            fake_write = {"id": "synth.write", "script": os.path.join(HERE, "zero_routines.py"),
                          "safe_readonly": True}
            r_blk = consume_route(fake_write, ticket_id="SELFTEST")
            check(r_blk.get("consumed") is False and r_blk.get("mode") == "hint_only",
                  "비허용 쓰기 라우트 차단 실패: %s" % r_blk)
            os.environ["ZERO_ROUTER_CONSUME_V1"] = "0"
            r_off = consume_route(route_ok, ticket_id="SELFTEST")
            check(r_off.get("consumed") is False and r_off.get("mode") == "flag_off",
                  "ENV=0 롤백 실패: %s" % r_off)
        finally:
            for k, v in _old_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v

    print("자체 시험 %d건 중 실패 %d건 (맵 %d개: common %d · support %d · exec %d · hq %d)"
          % (total, len(fails), ex.get("total", 0),
             len(d.get("common") or []),
             len((d.get("teams") or {}).get("support") or []),
             len((d.get("teams") or {}).get("exec") or []),
             len((d.get("teams") or {}).get("hq") or [])))
    for f in fails:
        print("  FAIL " + f)
    return 0 if not fails else 4


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not _router_on():
        return _bypass(args)
    as_json = False
    team = None
    ticket_id = ""
    cleaned = []
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--json":
            as_json = True
        elif a == "--team":
            if i + 1 >= len(args):
                print("ERROR --team 값이 필요합니다 (support|exec|hq)", file=sys.stderr)
                return 2
            team = args[i + 1]
            i += 1
        elif a.startswith("--team="):
            team = a.split("=", 1)[1]
        elif a == "--ticket":
            if i + 1 >= len(args):
                print("ERROR --ticket 값이 필요합니다", file=sys.stderr)
                return 2
            ticket_id = args[i + 1]
            i += 1
        elif a.startswith("--ticket="):
            ticket_id = a.split("=", 1)[1]
        else:
            cleaned.append(a)
        i += 1
    if team is not None and team not in TEAMS:
        print("ERROR 알 수 없는 팀: %s (support|exec|hq)" % team, file=sys.stderr)
        return 2
    if cleaned and cleaned[0] in ("-h", "--help"):
        print(__doc__)
        return 0
    if cleaned and cleaned[0] == "--check-exists":
        return cmd_check_exists(team)
    if cleaned and cleaned[0] == "--list":
        return cmd_list(team)
    if cleaned and cleaned[0] == "--selftest":
        return selftest()
    if cleaned and cleaned[0] == "--match":
        return cmd_match(" ".join(cleaned[1:]), team, as_json)
    if cleaned and cleaned[0] == "--consume":
        return cmd_consume(" ".join(cleaned[1:]), team, ticket_id, as_json)
    if cleaned and cleaned[0] == "--pre-route":
        res = _tangible10_pre_route(" ".join(cleaned[1:]))
        if res is None:
            res = {"enabled": False, "route": "LLM_FALLBACK", "zero_token": False,
                   "handler": "bypassed", "reason": "rollback_disabled", "llm_calls_saved": 0}
        if as_json:
            print(json.dumps(res, ensure_ascii=False))
        else:
            print("T10 route=%s zero_token=%s handler=%s reason=%s" % (
                res.get("route"), str(res.get("zero_token")).lower(),
                res.get("handler"), res.get("reason")))
        return 0
    print(__doc__)
    return 2


# ── STEP3 261229 단일 어댑터 훅: ROUTER_CORE_V2·COMPOUND_LOOP_V1 둘 다 0이면 import도 하지 않는다 ──
def _route_post_dispatch(ctx, hits):
    """post-route 단일 입구 — zr_modules/zr_route_hook_adapter.dispatch_post_route.
    두 스위치가 모두 꺼져 있으면(기본) hits 를 그대로 돌려준다. 오류도 fail-open."""
    if (os.getenv("ROUTER_CORE_V2", "0").strip() != "1"
            and os.getenv("COMPOUND_LOOP_V1", "0").strip() != "1"):
        return hits
    try:
        if HERE not in sys.path:
            sys.path.insert(0, HERE)
        from zr_modules.zr_route_hook_adapter import dispatch_post_route
        return dispatch_post_route(ctx, hits)
    except Exception:
        return hits


# ── 261230 TANGIBLE10 V1 훅: tangible10/t01_zero_token_pre_router (0토큰 사전 라우팅) ──
# 기본 ON · 1초 롤백: TANGIBLE10_V1=0 또는 ENV=0 → 훅 비활성(match 결과에 'tangible10' 키 자체를 안 붙임).
# 예외는 fail-open(기존 매칭 결과 그대로). 신규 파일·데몬·DB 0 — tangible10/t01_*.py 만 읽는다.
T10_FLAG_ENV = "TANGIBLE10_V1"
T10_DIR = os.path.join(HERE, "tangible10")


def _t10_on():
    return (os.environ.get("ENV", "1") != "0"
            and os.environ.get(T10_FLAG_ENV, "1") != "0")


def _tangible10_pre_route(text):
    """t01_zero_token_pre_router.route_task — 문장을 0토큰 로컬 처리/LLM 필요로 사전 분류.

    반환: route_task 결과 dict. 롤백(TANGIBLE10_V1=0/ENV=0)·오류면 None.
    """
    if not _t10_on():
        return None
    try:
        if T10_DIR not in sys.path:
            sys.path.insert(0, T10_DIR)
        import t01_zero_token_pre_router as _t10_t01
        return _t10_t01.route_task({"title": str(text or "")[:300]})
    except Exception:
        return None


if __name__ == "__main__":
    sys.exit(main())
