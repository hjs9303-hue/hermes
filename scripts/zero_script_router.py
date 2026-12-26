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

종료 코드: 0 성공 · 1 오류(맵 없음/팀 오류) · 2 인자 오류 · 3 비공개 경로 차단 · 4 자체시험 실패
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
MAP_PATH = os.environ.get("ZERO_SCRIPT_MAP") or os.path.join(HERE, "zero_script_map.json")
ROUTER_ON = os.environ.get("ZERO_SCRIPT_ROUTER_V1", "1") != "0"
MAX_MATCH = 3
DEFAULT_SCRIPTS_ROOT = "/home/fred9303/.hermes/scripts"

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
        "safe_readonly": bool(e.get("safe_readonly")),
        "score": int(score),
        "matched_team": tname,
        "hits": hit,
        "desc": e.get("desc", ""),
    }


def match(text, team=None):
    """문장 하나 → 상위 1~3건(없으면 0건). team 을 주면 common+그 팀만."""
    text = str(text or "")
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
    base["hits"] = [_hit(t, e, sc, h) for sc, _, t, e, h in hits]
    base["count"] = len(base["hits"])
    base["capped"] = len(scored) > len(hits)
    base["matched"] = len(scored)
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


def cmd_match(text, team=None, as_json=False):
    res = match(text, team)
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
    if not ROUTER_ON:
        return _bypass(args)
    as_json = False
    team = None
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
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main())
