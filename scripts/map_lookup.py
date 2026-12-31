#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""map_lookup.py — 조사지도 자동 자산 색인 초고속 조회 (읽기 전용 · 0원 · 표준 라이브러리만)

auto_asset_index.tsv (map_auto_sync.py 가 30분마다 갱신) 를 한 줄씩 훑어 1~5ms 안에
자산 이름·경로·상태(WIRED / PREPARED_UNWIRED / SPEC_ONLY)를 돌려준다.

사용
  python3 ~/.hermes/scripts/map_lookup.py <키워드> [<키워드2> ...]   # 모든 키워드 포함(AND)
  python3 ~/.hermes/scripts/map_lookup.py --any <키워드> ...        # 하나라도 포함(OR)
  python3 ~/.hermes/scripts/map_lookup.py --status WIRED <키워드>    # 상태 필터
  python3 ~/.hermes/scripts/map_lookup.py --json <키워드>            # JSON 출력
  python3 ~/.hermes/scripts/map_lookup.py --stats                   # 총계만
  python3 ~/.hermes/scripts/map_lookup.py --limit 50 <키워드>

종료코드: 0 정상(찾음/0건 모두) · 2 색인 파일 없음 · 64 사용법 오류
"""
from __future__ import annotations

import json
import os
import sys
import time
from pathlib import Path

TSV_ENV = "MAP_AUTO_INDEX_TSV"
DEFAULT_TSV = Path("/home/fred9303/.hermes/data/auto_asset_index.tsv")
COLUMNS = ("status", "kind", "name", "path", "refs", "bytes", "note")
STATUS_ORDER = ("WIRED", "PREPARED_UNWIRED", "SPEC_ONLY")


def tsv_path() -> Path:
    env = os.environ.get(TSV_ENV)
    if env:
        return Path(env)
    return Path(os.path.expanduser("~/.hermes/data/auto_asset_index.tsv"))


def load_rows(path: str | os.PathLike | None = None):
    """TSV → list[dict]. 헤더가 없거나 깨져 있으면 빈 목록."""
    p = Path(path) if path else tsv_path()
    if not p.is_file():
        return None
    rows = []
    try:
        with open(p, "r", encoding="utf-8", errors="ignore") as fh:
            first = fh.readline()
            if not first:
                return []
            header = first.rstrip("\n").split("\t")
            if header[:len(COLUMNS)] != list(COLUMNS):
                # 헤더가 아니면 첫 줄부터 데이터로 본다
                fh.seek(0)
            for line in fh:
                line = line.rstrip("\n")
                if not line:
                    continue
                parts = line.split("\t")
                if len(parts) < len(COLUMNS):
                    parts += [""] * (len(COLUMNS) - len(parts))
                rows.append(dict(zip(COLUMNS, parts[:len(COLUMNS)])))
    except OSError:
        return None
    return rows


def search(keywords, rows, status=None, any_mode=False, limit=20, include_past=False, now=None):
    # 261230 #5434 NOW 기본 필터: 만료·과거·대체된 행은 기본 조회에서만 뺀다(삭제 금지).
    #   --all / include_past=True 로 포함 · AXIS3_NOW_FILTER_V1=0 롤백
    kws = [str(k).strip().lower() for k in keywords if str(k).strip()]
    use_filter = (not include_past) and _now_filter_on()
    hits = []
    skipped = 0
    for r in rows:
        if status and r.get("status") != status:
            continue
        hay = "\t".join(str(r.get(c, "") or "") for c in ("status", "kind", "name", "path", "note")).lower()
        if kws:
            ok = any(k in hay for k in kws) if any_mode else all(k in hay for k in kws)
            if not ok:
                continue
        if use_filter and _row_not_now(r, now):
            skipped += 1
            continue
        hits.append(r)
        if limit and len(hits) >= limit:
            break
    _LAST_NOW_SKIPPED["n"] = skipped
    return hits


def count_by_status(rows):
    c = {s: 0 for s in STATUS_ORDER}
    for r in rows:
        s = r.get("status", "")
        c[s] = c.get(s, 0) + 1
    return c


def format_row(r):
    _tail = ""
    if r.get("stale"):
        _tail = " · " + (r.get("stale_label") or "STALE(재확인 필요)")
    return "[%s] %s — %s%s" % (r.get("status", ""), r.get("name", ""), r.get("note", "") or r.get("path", ""), _tail)


# ── 261230 ZT shadow: 조회 영수증 + 색인 해시(정본 해시 기록 누락 보완 · 옵션 시에만 기록) ──
RECEIPT_ENV = "MAP_LOOKUP_RECEIPT_V1"
RECEIPT_PATH = "~/.hermes/state/map_lookup_receipts.jsonl"


def _lookup_receipt_on():
    return os.environ.get(RECEIPT_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _index_sha256():
    import hashlib
    try:
        return hashlib.sha256(Path(tsv_path()).read_bytes()).hexdigest()
    except OSError:
        return ""


def _write_lookup_receipt(ticket, kws, hits, idx_sha):
    if not _lookup_receipt_on() or not ticket:
        return None
    import datetime as _dt
    p = Path(os.environ.get("MAP_LOOKUP_RECEIPT_PATH") or RECEIPT_PATH).expanduser()
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        top = hits[0] if hits else {}
        rec = {"ts": _dt.datetime.now().astimezone().isoformat(timespec="seconds"),
               "ticket": str(ticket)[:60], "keywords": list(kws)[:8], "hits": len(hits),
               "top_path": str(top.get("path") or ""), "top_name": str(top.get("name") or ""),
               "index_sha8": idx_sha[:8]}
        with p.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False) + "\n")
        return rec
    except OSError:
        return None


# ── 261229 HERMES355-3RED: 5지도 02 코드·03 반례·05 성과 조회 브리지 (읽기 전용) ─────────────
#  map_lookup 결과에서 첫 '.py 실물' 자산 1건을 골라, 이미 쌓여 있는 work_core 검증 영수증
#  (state/work_core_runs/run_*.json) 만으로 3개 지도를 1회씩 읽는다(새 DB·새 색인 0).
#    02 코드지도 : map2_code_verify_lineage  — 영수증 대상 SHA ↔ 지금 파일 SHA (SHA_MATCH/SHA_DRIFT/HOLD)
#    03 반례지도 : map3_counterexample_guard — 그 영수증이 회귀시험(test_*.py)을 함께 묶었나
#    05 성과지도 : map5_outcome_gate         — 그 영수증에 perf.measured 실측(시간·CPU·토큰)이 있나
#  · 결과는 five_maps_guard 가 five_maps_usage.jsonl 에 자동 기록한다(map 02/03/05).
#  · 롤백(1초): MAP_LOOKUP_5MAPS_EVIDENCE_V1=0 → 이 블록 전체 no-op (JSON 키도 안 붙음)
#  · 영수증 위치 바꾸기(시험용): MAP_LOOKUP_RUNS_DIR
EVIDENCE_ENV = "MAP_LOOKUP_5MAPS_EVIDENCE_V1"
_EVIDENCE_CACHE = {}


def _evidence_on():
    return os.environ.get(EVIDENCE_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _runs_dir():
    return Path(os.environ.get("MAP_LOOKUP_RUNS_DIR") or "~/.hermes/state/work_core_runs").expanduser()


def _file_sha256(p):
    import hashlib
    h = hashlib.sha256()
    try:
        with open(p, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 20), b""):
                h.update(chunk)
        return h.hexdigest()
    except OSError:
        return ""


VERIFIER_ENV = "MAP_LOOKUP_VERIFIER_V1"
RUNTIME_RECEIPTS_PATH = "~/.hermes/state/skill_to_gate_state.json"


def _verifier_on():
    return os.environ.get(VERIFIER_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _runtime_verifier_by_ticket():
    """261229-5414/5415: 실데이터 독립 검토자(verifier) — policy_gate strict 런타임 영수증의
    verifier·verified=True·rc=0·actor!=verifier 를 티켓별로 모은다(읽기 전용).
    롤백(1초): MAP_LOOKUP_VERIFIER_V1=0 → 빈 사전(종전 missing_or_self_review 유지)."""
    out = {}
    if not _verifier_on():
        return out
    p = Path(os.environ.get("MAP_LOOKUP_RUNTIME_RECEIPTS") or RUNTIME_RECEIPTS_PATH).expanduser()
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return out
    rr = d.get("runtime_receipts") if isinstance(d, dict) else None
    if not isinstance(rr, dict):
        return out
    for k, v in rr.items():
        if not isinstance(v, dict):
            continue
        ver = str(v.get("verifier") or "").strip()
        act = str(v.get("actor") or "").strip()
        if _strict_map3() and (type(v.get("rc")) is not int or not act):
            continue
        if v.get("verified") is not True or v.get("rc") != 0 or not ver or ver == act:
            continue
        tid = str(v.get("ticket") or k).strip()
        if tid:
            out[tid] = ver
    return out


def _strict_map3():
    return os.getenv("ENV") != "0" and os.getenv("ASTRA_MAP3_SHA_V1", "1") != "0"


def _bound_test(ev, target, digest):
    # Keep test, actor and reviewer from one receipt even across repeated runs.
    for path, expected, actor, reviewer in ev.get("test_proofs", {}).get(digest, []):
        test = Path(path)
        if (not test.is_absolute() or test.suffix != ".py" or not test.name.startswith("test_")
                or test.is_symlink() or test.resolve() == Path(target).resolve()):
            continue
        if len(expected) == 64 and _file_sha256(test) == expected:
            return actor, reviewer
    return None


def _receipt_evidence():
    """verify.ok·rc=0 영수증만 모아 경로별 증거(대상 SHA·회귀시험 묶임·실측·검토자)를 1회 색인한다(읽기 전용)."""
    if "idx" in _EVIDENCE_CACHE:
        return _EVIDENCE_CACHE["idx"]
    idx = {}
    _verifiers = _runtime_verifier_by_ticket()
    try:
        files = sorted(_runs_dir().glob("run_*.json"))
    except OSError:
        files = []
    for f in files:
        try:
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        v = d.get("verify") or {}
        if not (v.get("ok") is True and d.get("rc") == 0):
            continue
        th = v.get("target_hashes") or {}
        if not isinstance(th, dict):
            continue
        perf = d.get("perf") or {}
        meas = perf.get("measured") or {}
        measured = bool(meas.get("time") or meas.get("cpu") or meas.get("tokens"))
        has_test = any(os.path.basename(str(p)).startswith("test_") for p in th)
        seal = str(d.get("verify_result_digest") or v.get("input_rev") or "")
        if not seal:  # 옛·특수 영수증은 봉인 필드가 없다 → 영수증 파일 자체 sha256 을 봉인으로 쓴다
            import hashlib as _hl
            try:
                seal = _hl.sha256(f.read_bytes()).hexdigest()
            except OSError:
                seal = ""
        worker = str(d.get("worker") or "work_core")
        ticket = str(d.get("ticket") or "")
        reviewer = _verifiers.get(ticket, "")
        for p, sha in th.items():
            e = idx.setdefault(str(p), {"shas": [], "seal": {}, "worker": {}, "verifier": {},
                                        "test": set(), "measured": set()})
            sha = str(sha or "")
            if sha not in e["shas"]:
                e["shas"].append(sha)
            e["seal"][sha] = seal
            e["worker"][sha] = worker
            if reviewer:
                e["verifier"][sha] = reviewer
            if has_test:
                e["test"].add(sha)
                if (_strict_map3() and reviewer and reviewer != worker and type(d.get("rc")) is int
                        and type(v.get("rc")) is int and v["rc"] == 0 and not v.get("skipped")):
                    proofs = e.setdefault("test_proofs", {}).setdefault(sha, [])
                    for test, expected in th.items():
                        if Path(test).name.startswith("test_") and isinstance(expected, str):
                            proofs.append((test, expected, worker, reviewer))
            if measured:
                e["measured"].add(sha)
    _EVIDENCE_CACHE["idx"] = idx
    return idx


def _evidence_target(hits):
    """조회 결과에서 첫 '.py 실물' 1건을 고른다."""
    for h in hits or []:
        if not isinstance(h, dict):
            continue
        rel = str(h.get("path") or "")
        if not rel.endswith(".py"):
            continue
        p = Path(rel) if os.path.isabs(rel) else (Path.home() / rel)
        try:
            if p.is_file():
                return h, str(p)
        except OSError:
            continue
    return None, None


def five_maps_evidence(hits):
    """map_lookup 조회 결과 1건을 5지도(02 코드·03 반례·05 성과)로 읽는다. 실패·롤백 → None."""
    if not _evidence_on() or not hits:
        return None
    try:
        h, abs_p = _evidence_target(hits)
        if not abs_p:
            return None
        sd = os.path.dirname(os.path.abspath(__file__))
        if sd not in sys.path:
            sys.path.insert(0, sd)
        from zr_modules import five_maps_guard as g
        cur = _file_sha256(abs_p)
        if not cur:
            return None
        ev = _receipt_evidence().get(abs_p) or {}
        shas = ev.get("shas") or []
        matched = cur in shas
        rec_sha = cur if matched else (shas[-1] if shas else "")
        name = str(h.get("name") or abs_p)
        # 02 코드지도 — 영수증 대상 SHA ↔ 지금 파일 SHA (영수증 없으면 HOLD: 근거 없음)
        seal = str((ev.get("seal") or {}).get(rec_sha) or "").split("sha256:")[-1].strip()
        try:
            m2 = g.map2_code_verify_lineage(name, seal, rec_sha, cur,
                                            "VERIFIED" if matched else ("STALE" if shas else "CANDIDATE"))
        except Exception:
            m2 = {}
        # 03 반례지도 — 같은 영수증이 회귀시험을 함께 묶고 그 SHA가 지금 파일과 같을 때만 근거로 넘긴다
        #   261229-5415: 독립 검토자(verifier)는 실데이터(policy_gate strict 런타임 영수증 verifier)에서 읽는다.
        test_bound = bool(matched and cur in (ev.get("test") or set()))
        reviewer = str((ev.get("verifier") or {}).get(rec_sha) or "")
        actor = str((ev.get("worker") or {}).get(rec_sha) or "map_lookup")
        if _strict_map3():
            proof = _bound_test(ev, abs_p, cur) if matched else None
            test_bound = bool(proof)
            if proof:
                actor, reviewer = proof
        try:
            m3 = g.map3_counterexample_guard(
                0, "PASS",
                "verify.ok rc=0 영수증 + 회귀시험 test_*.py 묶임" if test_bound else "반례지도 근거 없음",
                cur if test_bound else "", cur if test_bound else "",
                actor, reviewer if test_bound else "")
        except Exception:
            m3 = {}
        # 05 성과지도 — 이 SHA의 실측(perf.measured time/cpu/tokens) 영수증이 있나
        measured = bool(matched and cur in (ev.get("measured") or set()))
        try:
            m5 = g.map5_outcome_gate("VERIFIED" if matched else "CANDIDATE", "LIVE", "zero_token", 0,
                                     True, 2, matched, measured)
        except Exception:
            m5 = {}
        return {
            "target": name,
            "sha12": cur[:12],
            "receipt": bool(shas),
            "sha_match": bool(matched),
            "test_bound": test_bound,
            "measured": measured,
            "verifier": reviewer,
            "map2": {"status": m2.get("status"), "reason": m2.get("reason")},
            "map3": {"ok": bool(m3.get("ok")), "reason": m3.get("reason")},
            "map5": {"allow": bool(m5.get("allow")), "reason": m5.get("reason")},
        }
    except Exception:
        return None


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    t0 = time.perf_counter()
    if not argv or argv[0] in ("-h", "--help"):
        print(__doc__)
        return 0 if argv else 64
    status = None
    any_mode = False
    as_json = False
    stats_only = False
    limit = 20
    receipt_ticket = None
    asset_q = None
    include_past = False
    kws = []
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--asset" and i + 1 < len(argv):
            asset_q = argv[i + 1]
            i += 2
            continue
        if a == "--all":
            include_past = True
            i += 1
            continue
        if a == "--status" and i + 1 < len(argv):
            status = argv[i + 1]
            i += 2
            continue
        if a == "--any":
            any_mode = True
            i += 1
            continue
        if a == "--json":
            as_json = True
            i += 1
            continue
        if a == "--stats":
            stats_only = True
            i += 1
            continue
        if a == "--limit" and i + 1 < len(argv):
            try:
                limit = int(argv[i + 1])
            except ValueError:
                limit = 20
            i += 2
            continue
        if a == "--receipt" and i + 1 < len(argv):
            receipt_ticket = argv[i + 1]
            i += 2
            continue
        if a.startswith("--"):
            print("알 수 없는 옵션: " + a, file=sys.stderr)
            return 64
        kws.append(a)
        i += 1

    rows = load_rows()
    if rows is None:
        print("색인 없음: %s — 먼저 `python3 ~/.hermes/scripts/map_auto_sync.py` 실행" % tsv_path(), file=sys.stderr)
        return 2

    # 261230 #5434 공간축 — 자산 ID 1개 → 위치·소유권·의존성·연결 앱/티켓·저장소 역할 (1초 조회)
    if asset_q:
        if not _space_on():
            print("AXIS3_SPACE_ASSET_V1=0 → skip (rollback)")
            return 0
        card = asset_card(asset_q)
        if as_json:
            print(json.dumps(card, ensure_ascii=False))
        else:
            print(render_asset_card(card))
        return 0

    _enrich_rows_lifecycle(rows)

    if stats_only:
        c = count_by_status(rows)
        print("총 %d건 (WIRED %d · PREPARED_UNWIRED %d · SPEC_ONLY %d) · %.1fms" % (
            len(rows), c.get("WIRED", 0), c.get("PREPARED_UNWIRED", 0), c.get("SPEC_ONLY", 0),
            (time.perf_counter() - t0) * 1000))
        return 0

    if not kws:
        print("키워드를 하나 이상 주세요. 예: map_lookup.py <이름조각>", file=sys.stderr)
        return 64

    hits = search(kws, rows, status=status, any_mode=any_mode, limit=limit, include_past=include_past)
    _skipped_now = _LAST_NOW_SKIPPED.get("n", 0) if (not include_past) and _now_filter_on() else 0
    ms = (time.perf_counter() - t0) * 1000
    idx_sha = _index_sha256()
    receipt = _write_lookup_receipt(receipt_ticket, kws, hits, idx_sha) if receipt_ticket else None
    five = None
    if os.environ.get("RESEARCH_CORE_MAPS_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
        try:  # 261229 RESEARCH_CORE_MAPS_V1: 5지도(map1 조사조회·map4 의존성) + 색인 신선도·만료 D-Day 브리지
            _sd = os.path.dirname(os.path.abspath(__file__))
            if _sd not in sys.path:
                sys.path.insert(0, _sd)
            from zr_modules import research_core_maps_v1 as _rcm
            five = _rcm.brief(" ".join(kws), hits)
        except Exception:
            five = None
    evidence = five_maps_evidence(hits) if hits else None
    if as_json:
        print(json.dumps({"keywords": kws, "count": len(hits), "elapsed_ms": round(ms, 2), "hits": hits,
                          "now_filter": {"on": bool((not include_past) and _now_filter_on()),
                                        "excluded_expired_past": _skipped_now},
                          "five_maps": five, "five_maps_evidence": evidence,
                          "index_sha256": idx_sha, "receipt": receipt}, ensure_ascii=False))
        return 0
    c = count_by_status(hits)
    print("총 %d건 (WIRED %d · PREPARED_UNWIRED %d · SPEC_ONLY %d) · %.1fms" % (
        len(hits), c.get("WIRED", 0), c.get("PREPARED_UNWIRED", 0), c.get("SPEC_ONLY", 0), ms))
    if _skipped_now:
        print("NOW 기본 필터: 만료·과거·재확인필요 %d건 기본 조회에서 제외 (삭제 아님 · --all 포함 · AXIS3_NOW_FILTER_V1=0 · AXIS3_STALE_NOW_V1=0 롤백)" % _skipped_now)
    for r in hits:
        print(format_row(r))
    if five:
        _ne = five.get("next_expiry") or {}
        print("5지도 브리지: MAP1 %s(%d건) · MAP4 KEEP %d/HOLD %d · 색인 %s · 만료 %s D-%s"
              % (five.get("map1_status"), five.get("map1_items", 0), five.get("map4_keep", 0),
                 five.get("map4_hold", 0), five.get("freshness"), _ne.get("service"), _ne.get("d_day")))
    if evidence:
        _m2 = evidence.get("map2") or {}
        _m3 = evidence.get("map3") or {}
        _m5 = evidence.get("map5") or {}
        print("5지도 증거(%s): 02 코드 %s · 03 반례 %s · 05 성과 %s%s" % (
            evidence.get("target"), _m2.get("status"),
            "통과" if _m3.get("ok") else "미충족(%s)" % _m3.get("reason"),
            "허용" if _m5.get("allow") else "미충족(%s)" % _m5.get("reason"),
            "" if evidence.get("receipt") else " · 영수증 없음"))
    if not hits:
        print("(0건) — 다른 키워드로 다시 찾거나 `python3 ~/.hermes/scripts/map_auto_sync.py --status` 로 색인 상태를 보세요.")
    return 0


# ══════════════════════════════════════════════════════════════════════════════
# 261230 #5434 공간축 — 자산 ID 1개로 위치·소유권·의존성·연결 앱/티켓 1초 조회 + NOW 기본 필터
#   · 새 DB 0: data/auto_asset_index.json · config/hotspot_owners.json · state/work_core_runs/
#     · local_queue/백로그_큐/{대기,진행중}/*.md 만 읽는다(읽기 전용).
#   · 저장소 역할: N100=NOW 정본 / NAS=PAST 이력·복구 / Drive=최신 복제본
#   · NOW 기본 필터: valid_until 지난 행·superseded_by 행은 기본 조회에서만 빠지고 삭제되지 않는다
#   · 1초 롤백: AXIS3_SPACE_ASSET_V1=0 (자산 카드) · AXIS3_NOW_FILTER_V1=0 (NOW 필터)
# ══════════════════════════════════════════════════════════════════════════════
SPACE_ENV = "AXIS3_SPACE_ASSET_V1"
NOW_FILTER_ENV = "AXIS3_NOW_FILTER_V1"
_LAST_NOW_SKIPPED = {"n": 0}
_LC_BY_PATH = {"loaded": False, "map": {}}


def _axis_tc():
    try:
        from temporal_core_modules import temporal_common as tc
        return tc
    except Exception:
        return None


def _space_on():
    return os.environ.get(SPACE_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _now_filter_on():
    return os.environ.get(NOW_FILTER_ENV, "1").strip().lower() not in ("0", "false", "off", "no")


def _hermes_root():
    return Path(os.environ.get("HERMES_HOME") or os.path.expanduser("~/.hermes"))


def _asset_json_items():
    try:
        d = json.loads((_hermes_root() / "data" / "auto_asset_index.json").read_text(encoding="utf-8"))
        items = d.get("items")
        return items if isinstance(items, list) else []
    except Exception:
        return []


def _enrich_rows_lifecycle(rows):
    """TSV 행에 JSON 색인의 수명주기 필드(valid_until·verified_at·superseded_by·revision·source_sha)를 붙인다."""
    if _LC_BY_PATH["loaded"]:
        m = _LC_BY_PATH["map"]
    else:
        m = {}
        for it in _asset_json_items():
            p = str(it.get("path") or "").lower()
            if not p:
                continue
            rec = {k: it.get(k) for k in ("valid_until", "expires_at", "valid_from", "verified_at",
                                          "superseded_by", "next_action", "revision", "source_sha", "observed_at",
                                          "stale", "stale_status", "stale_label", "stale_sources", "stale_event_at")}
            m[p] = rec
            nm = str(it.get("name") or "").lower()
            if nm:
                m.setdefault("name:" + nm, rec)
        _LC_BY_PATH["map"] = m
        _LC_BY_PATH["loaded"] = True
    for r in rows:
        p = str(r.get("path") or "").lower()
        rec = m.get(p) or m.get("name:" + str(r.get("name") or "").lower())
        if rec:
            for k, v in rec.items():
                if v not in (None, ""):
                    r[k] = v
    return rows


def _row_not_now(r, now=None):
    """기본 조회에서 뺄 행인가(만료·과거·대체됨). 행은 지우지 않는다."""
    tc = _axis_tc()
    if tc is not None:
        try:
            return tc.now_state(r, now) != "current"
        except Exception:
            pass
    vu = r.get("valid_until")
    if vu:
        try:
            import datetime as _dt
            d = _dt.datetime.fromisoformat(str(vu))
            n = _dt.datetime.now(d.tzinfo) if d.tzinfo else _dt.datetime.now()
            if d < n:
                return True
        except Exception:
            pass
    return bool(r.get("superseded_by"))


def _abs_asset_path(it):
    p = str(it.get("path") or "")
    if not p or p == "gdrive":
        return ""
    if p.startswith(".hermes/"):
        return str(_hermes_root() / p[len(".hermes/"):])
    if os.path.isabs(p):
        return p
    return str(_hermes_root() / p)


def _match_asset(query, items):
    q = str(query or "").strip()
    ql = q.lower()
    exact, by_name, by_path, by_sub = [], [], [], []
    for it in items:
        iid = str(it.get("id") or "").lower()
        nm = str(it.get("name") or "").lower()
        pth = str(it.get("path") or "").lower()
        if iid == ql:
            exact.append(it)
        elif nm == ql or nm == os.path.basename(ql).lower():
            by_name.append(it)
        elif pth.endswith(ql) or (ql in pth):
            by_path.append(it)
        elif ql in nm or ql in iid:
            by_sub.append(it)
    for grp in (exact, by_name, by_path, by_sub):
        if grp:
            return grp
    return []


def _local_imports(py_path):
    """이 .py 가 직접 쓰는 로컬 모듈(의존성) — ast 만 사용(실행 0)."""
    import ast
    out = []
    try:
        src = Path(py_path).read_text(encoding="utf-8", errors="ignore")
        tree = ast.parse(src)
    except Exception:
        return out
    base = Path(py_path).parent
    scripts = _hermes_root() / "scripts"
    self_rp = os.path.realpath(str(py_path))
    cands = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for a in node.names:
                top = a.name.split(".")[0]
                cands += [base / (top + ".py"), scripts / (top + ".py"),
                          scripts / "zr_modules" / (top + ".py")]
        elif isinstance(node, ast.ImportFrom):
            mod = (node.module or "").replace(".", "/")
            if node.level:
                for a in node.names:
                    cands.append(base / (a.name + ".py"))
                if mod:
                    cands.append(base / (mod + ".py"))
            elif mod:
                cands.append(scripts / (mod + ".py"))
                cands.append(scripts / "zr_modules" / (mod + ".py"))
                for a in node.names:
                    cands.append(scripts / (mod + "/" + a.name + ".py"))
                    cands.append(scripts / "zr_modules" / (a.name + ".py"))
    for c in cands:
        try:
            if c.is_file():
                rp = os.path.realpath(str(c))
                if rp != self_rp and rp not in out and (str(scripts) in rp or str(base) in rp):
                    out.append(rp)
        except OSError:
            continue
    return out


def _recent_receipts(hermes, max_age_h=72, cap=80, now=None):
    """state/work_core_runs/run_*.json 최근 영수증만 읽어 대상 경로·티켓·검증결과를 모은다(읽기 전용)."""
    import time as _t
    now = _t.time() if now is None else float(now)
    rd = hermes / "state" / "work_core_runs"
    out = []
    try:
        files = sorted(rd.glob("run_*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:cap]
    except OSError:
        return out
    for f in files:
        try:
            mt = f.stat().st_mtime
            if now - mt > max_age_h * 3600:
                break
            d = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        v = d.get("verify") or {}
        paths = set()
        for src in (v.get("target_hashes") or {}, d.get("files_sha256") or {}):
            if isinstance(src, dict):
                paths.update(str(k) for k in src)
        for p in (d.get("input_paths") or []):
            paths.add(str(p))
        out.append({"file": f.name, "mtime": mt, "ticket": str(d.get("ticket") or ""),
                    "run_id": str(d.get("run_id") or f.stem), "rc": d.get("rc"),
                    "verify_ok": bool(v.get("ok")), "paths": paths,
                    "worker": str(d.get("worker") or "")})
    return out


def asset_card(query, hermes=None, now=None, include_past=False):
    """자산 ID 1개 → 위치·소유권·의존성·연결 앱/티켓·저장소 역할·수명주기 (읽기 전용 · 1초)."""
    import time as _t
    t0 = _t.perf_counter()
    now = _t.time() if now is None else float(now)
    hermes = Path(hermes) if hermes else _hermes_root()
    items = _asset_json_items()
    matched = _match_asset(query, items)
    if not matched:
        return {"ok": False, "query": query, "reason": "자산 없음",
                "elapsed_ms": round((_t.perf_counter() - t0) * 1000, 1)}
    it = matched[0]
    name = str(it.get("name") or "")
    abs_p = _abs_asset_path(it)
    lp = os.path.realpath(abs_p) if abs_p and os.path.exists(abs_p) else abs_p
    tc = _axis_tc()
    if tc is not None:
        role = tc.storage_role(it)
        if role.get("store") == "unknown" and abs_p:
            role = tc.storage_role(lp or abs_p)
    else:
        role = {"store": "?", "role": "?", "label": "역할 미확인"}
    # 소유권: hotspot_owners.json → 최근 영수증/열린 티켓 순
    ownership = {"owner_ticket": "", "basis": "근거 없음"}
    try:
        ho = json.loads((hermes / "config" / "hotspot_owners.json").read_text(encoding="utf-8"))
        rel = str(it.get("path") or "")
        rel2 = rel[len(".hermes/"):] if rel.startswith(".hermes/") else rel
        for k, v in (ho.get("hotspots") or {}).items():
            ks = k.rstrip("/")
            if rel2 == ks or rel2.startswith(ks + "/") or rel2 == k:
                ownership = {"owner_ticket": str((v or {}).get("owner_ticket") or ""),
                             "basis": "config/hotspot_owners.json"}
                break
    except Exception:
        pass
    # 연결 티켓: 최근 work_core_runs 영수증(대상 경로 일치) + 열린 대기·진행중 티켓 front-matter
    linked_tickets = []
    try:
        recs = _recent_receipts(hermes, max_age_h=72, cap=80, now=now)
    except Exception:
        recs = []
    for r in recs:
        if lp and lp in r["paths"]:
            linked_tickets.append({"ticket": r["ticket"], "run_id": r["run_id"], "rc": r["rc"],
                                   "verify_ok": r["verify_ok"], "worker": r["worker"], "seen": r["file"]})
    qroot = hermes / "local_queue" / "백로그_큐"
    for folder in ("대기", "진행중"):
        try:
            flist = list((qroot / folder).glob("*.md"))
        except OSError:
            flist = []
        for f in flist[:200]:
            try:
                txt = f.read_text(encoding="utf-8", errors="ignore")[:4000]
            except OSError:
                continue
            if not name or name not in txt:
                continue
            for line in txt.splitlines()[:70]:
                if (line.startswith("target_file:") or line.startswith("files:")) and name in line:
                    import re as _re
                    mt = _re.search(r'^id:\s*"?([^"\n]+)"?', txt, _re.M)
                    tt = _re.search(r'^title:\s*"?([^"\n]+)"?', txt, _re.M)
                    linked_tickets.append({"ticket": mt.group(1).strip() if mt else f.stem,
                                           "title": (tt.group(1).strip() if tt else "")[:80],
                                           "status": folder, "run_id": "", "rc": "", "verify_ok": None,
                                           "worker": "", "seen": f.name})
                    break
    seen_t, lt2 = set(), []
    for x in linked_tickets:
        if x["ticket"] and x["ticket"] not in seen_t:
            seen_t.add(x["ticket"])
            lt2.append(x)
    linked_tickets = lt2[:10]
    if not ownership["owner_ticket"] and linked_tickets:
        ownership = {"owner_ticket": linked_tickets[0]["ticket"], "basis": "work_core_runs/열린 티켓"}
    # 의존성
    uses = _local_imports(lp) if (lp and lp.endswith(".py") and os.path.isfile(lp)) else []
    used_by = []
    rel_path = str(it.get("path") or "")
    for x in items:
        if x is it:
            continue
        rf = x.get("ref_files") or []
        if rf and (name in rf or (rel_path and rel_path in rf)):
            used_by.append({"name": x.get("name"), "kind": x.get("kind"), "status": x.get("status")})
    linked_apps = [u["name"] for u in used_by if str(u.get("kind") or "").endswith("html")]
    lc = tc.lifecycle_fields(it, now) if tc is not None else {}
    stale_info = {"stale": bool(it.get("stale")), "label": it.get("stale_label") or "",
                  "sources": it.get("stale_sources") or [], "event_at": it.get("stale_event_at") or ""}
    return {
        "ok": True, "query": query,
        "asset": {"id": it.get("id"), "name": name, "kind": it.get("kind"), "status": it.get("status"),
                  "trust_state": it.get("trust_state"), "source_grade": it.get("source_grade")},
        "location": {"path": lp or abs_p, "rel": rel_path,
                     "exists": bool(abs_p and os.path.exists(abs_p)),
                     "bytes": it.get("bytes"), "mtime": it.get("mtime"), "storage": role},
        "storage_roles": {"N100": "NOW 정본", "NAS": "PAST 이력·복구", "Drive": "최신 복제본",
                          "this": role.get("label")},
        "ownership": ownership,
        "dependencies": {"uses": uses, "used_by": used_by, "ref_files": it.get("ref_files") or []},
        "linked": {"tickets": linked_tickets, "apps": linked_apps},
        "lifecycle": lc,
        "stale": stale_info,
        "matches": len(matched),
        "elapsed_ms": round((_t.perf_counter() - t0) * 1000, 1),
    }


def render_asset_card(c):
    if not c.get("ok"):
        return "자산 카드: %s — %s" % (c.get("query"), c.get("reason"))
    a, loc, own = c["asset"], c["location"], c["ownership"]
    dep, lk, lc = c["dependencies"], c["linked"], c.get("lifecycle") or {}
    out = []
    out.append("🧭 자산 카드 — %s (%s) · %s · %.1fms" % (a["id"], a["kind"], a["status"], c["elapsed_ms"]))
    out.append(" 위치: %s (exists=%s · %sB · mtime %s)" % (loc["path"], loc["exists"], loc["bytes"], loc["mtime"]))
    out.append(" 저장소 역할: %s  |  N100=NOW 정본 · NAS=PAST 이력·복구 · Drive=최신 복제본" % c["storage_roles"]["this"])
    out.append(" 소유권: %s (%s)" % (own["owner_ticket"] or "-", own["basis"]))
    out.append(" 의존성(쓰는 로컬 모듈) %d개: %s" % (
        len(dep["uses"]), ", ".join(os.path.basename(x) for x in dep["uses"][:8]) or "-"))
    out.append(" 이 자산을 쓰는 곳 %d곳: %s" % (
        len(dep["used_by"]), ", ".join(str(u["name"]) for u in dep["used_by"][:8]) or "-"))
    tk = lk["tickets"]
    out.append(" 연결 티켓 %d건: %s" % (len(tk), ", ".join(
        "%s%s" % (t["ticket"], "(%s)" % t["status"] if t.get("status") else "")
        for t in tk[:6]) or "-"))
    out.append(" 연결 앱: %s" % (", ".join(lk["apps"][:6]) or "-"))
    out.append(" 수명주기: valid_from=%s · valid_until=%s · verified_at=%s · revision=%s · superseded_by=%s · next_action=%s · NOW=%s"
               % (lc.get("valid_from") or "-", lc.get("valid_until") or "-", lc.get("verified_at") or "-",
                  lc.get("revision") or "-", lc.get("superseded_by") or "-",
                  lc.get("next_action") or "-", lc.get("now_state") or "-"))
    _st = c.get("stale") or {}
    if _st.get("stale"):
        out.append(" 공간축 전파: %s — 원본 변경 %s · %s"
                   % (_st.get("label") or "STALE", ", ".join(str(x) for x in (_st.get("sources") or []))[:120] or "-",
                      _st.get("event_at") or "-"))
    return "\n".join(out)


if __name__ == "__main__":
    sys.exit(main())

