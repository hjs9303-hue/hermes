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


def search(keywords, rows, status=None, any_mode=False, limit=20):
    kws = [str(k).strip().lower() for k in keywords if str(k).strip()]
    hits = []
    for r in rows:
        if status and r.get("status") != status:
            continue
        hay = "\t".join(r.get(c, "") for c in ("status", "kind", "name", "path", "note")).lower()
        if kws:
            ok = any(k in hay for k in kws) if any_mode else all(k in hay for k in kws)
            if not ok:
                continue
        hits.append(r)
        if limit and len(hits) >= limit:
            break
    return hits


def count_by_status(rows):
    c = {s: 0 for s in STATUS_ORDER}
    for r in rows:
        s = r.get("status", "")
        c[s] = c.get(s, 0) + 1
    return c


def format_row(r):
    return "[%s] %s — %s" % (r.get("status", ""), r.get("name", ""), r.get("note", "") or r.get("path", ""))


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
        if v.get("verified") is not True or v.get("rc") != 0 or not ver or ver == act:
            continue
        tid = str(v.get("ticket") or k).strip()
        if tid:
            out[tid] = ver
    return out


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
        try:
            m3 = g.map3_counterexample_guard(
                0, "PASS",
                "verify.ok rc=0 영수증 + 회귀시험 test_*.py 묶임" if test_bound else "반례지도 근거 없음",
                cur if test_bound else "", cur if test_bound else "",
                str((ev.get("worker") or {}).get(rec_sha) or "map_lookup"),
                reviewer if test_bound else "")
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
    kws = []
    i = 0
    while i < len(argv):
        a = argv[i]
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
        if a.startswith("--"):
            print("알 수 없는 옵션: " + a, file=sys.stderr)
            return 64
        kws.append(a)
        i += 1

    rows = load_rows()
    if rows is None:
        print("색인 없음: %s — 먼저 `python3 ~/.hermes/scripts/map_auto_sync.py` 실행" % tsv_path(), file=sys.stderr)
        return 2

    if stats_only:
        c = count_by_status(rows)
        print("총 %d건 (WIRED %d · PREPARED_UNWIRED %d · SPEC_ONLY %d) · %.1fms" % (
            len(rows), c.get("WIRED", 0), c.get("PREPARED_UNWIRED", 0), c.get("SPEC_ONLY", 0),
            (time.perf_counter() - t0) * 1000))
        return 0

    if not kws:
        print("키워드를 하나 이상 주세요. 예: map_lookup.py <이름조각>", file=sys.stderr)
        return 64

    hits = search(kws, rows, status=status, any_mode=any_mode, limit=limit)
    ms = (time.perf_counter() - t0) * 1000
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
                          "five_maps": five, "five_maps_evidence": evidence}, ensure_ascii=False))
        return 0
    c = count_by_status(hits)
    print("총 %d건 (WIRED %d · PREPARED_UNWIRED %d · SPEC_ONLY %d) · %.1fms" % (
        len(hits), c.get("WIRED", 0), c.get("PREPARED_UNWIRED", 0), c.get("SPEC_ONLY", 0), ms))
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


if __name__ == "__main__":
    sys.exit(main())
