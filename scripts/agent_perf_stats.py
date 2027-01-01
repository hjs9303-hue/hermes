#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""agent_perf_stats.py — 담당자(에이전트)별 성과 통계 (261217-ORG02)

완료 티켓의 머리말만 읽어(본문 미사용) 다음을 계산한다.
  - 완료 건수
  - 평균/P50 처리시간 = completed_at - claimed_at
  - 최초 성공률 = (return_count == 0) 비율
  - 재작업률 = (return_count > 0) 비율
  - 검증 통과율 = verify_status 가 '통과' 인 비율
  - 반납 총 횟수

출력: 사람이 읽는 표 + JSON (~/.hermes/state/agent_perf_stats.json)

CLI:
  agent_perf_stats.py            # 표 + JSON 저장
  agent_perf_stats.py --json     # JSON 만
  agent_perf_stats.py --min N    # 최소 N건 이상인 담당자만 표에 표시 (기본 3)
"""
from __future__ import annotations
import glob, json, os, re, sys, statistics
from datetime import datetime

Q = "/home/fred9303/.hermes/local_queue/백로그_큐"
OUT = os.path.expanduser("~/.hermes/state/agent_perf_stats.json")


def _fm(text: str) -> dict:
    """앞머리 --- ... --- 를 키:값 dict 로. 값의 따옴표는 벗긴다."""
    m = re.match(r"(?s)^---\n(.*?)\n---", text)
    head = m.group(1) if m else ""
    out = {}
    for line in head.splitlines():
        mm = re.match(r"^([\w가-힣]+):\s?(.*)$", line)
        if not mm:
            continue
        k = mm.group(1)
        v = mm.group(2).strip().strip('"').strip("'")
        out[k] = v
    return out


def _dt(s: str):
    if not s:
        return None
    s = s.strip().replace(" ", "T", 1)
    for fmt in ("%Y-%m-%dT%H:%M:%S%z", "%Y-%m-%dT%H:%M:%S", "%Y-%m-%d"):
        try:
            d = datetime.fromisoformat(s.replace("Z", "+00:00"))
            return d.timestamp()
        except Exception:
            continue
    try:
        return datetime.fromisoformat(s).timestamp()
    except Exception:
        return None


def _pct(a: int, b: int):
    return round(100.0 * a / b, 1) if b else None



def _kpi_observe(fm, counters):
    """Metadata coverage only, not proof of successful real-world work."""
    def inc(k):
        counters[k] = counters.get(k, 0) + 1
    result = str(fm.get("verify_result") or "").strip()
    legacy = str(fm.get("verify_status") or "").strip()
    if result:
        inc("official_result_present_n")
        if legacy and legacy != result:
            inc("verification_conflict_n")
        elif result == "통과":
            inc("official_result_pass_n")
        else:
            inc("official_result_nonpass_n")
    elif legacy:
        inc("legacy_status_only_n")
    else:
        inc("verification_unknown_n")
    def stamp(k):
        s = str(fm.get(k) or "").strip()
        if not s or "T" not in s: return None
        try:
            x = datetime.fromisoformat(s.replace("Z","+00:00"))
            return x.timestamp() if x.tzinfo is not None else None
        except ValueError:
            return None
    created = stamp("created") or stamp("created_at")
    claimed, started, done = (stamp(k) for k in ("claimed_at","started_at","completed_at"))
    verified=stamp("verified_at")
    if created is not None and claimed is not None and created<=claimed:
        inc("request_claim_ordered_n")
    if claimed is not None and done is not None and claimed<=done:
        inc("claim_completed_ordered_n")
    if done is not None: inc("completed_stamp_n")
    if started is not None and claimed is not None and done is not None:
        if started==claimed: inc("start_equals_claim_n")
        elif claimed<started<=done: inc("distinct_start_stamp_n")
        else: inc("start_clock_invalid_n")
    if verified is not None and done is not None and verified==done:
        inc("verify_equals_completed_n")
    for kind in ("model","handler","verify"):
        a=stamp(kind+"_started_at")
        b=stamp("verified_at" if kind=="verify" else kind+"_completed_at")
        if None not in (a,b,claimed,done) and claimed<=a<b<=done:
            inc(kind+"_ordered_stage_stamps_n")


def collect(q: str = Q) -> dict:
    files = glob.glob(os.path.join(q, "완료", "**", "*.md"), recursive=True)
    ag = {}
    observe = os.environ.get("AGENT_PERF_METADATA_V1", "1") != "0"
    for f in files:
        try:
            with open(f, encoding="utf-8", errors="ignore") as fh:
                text = fh.read(4000)
        except OSError:
            continue
        fm = _fm(text)
        who = (fm.get("claimed_by") or "").strip()
        if not who or who in ("any", "-"):
            continue
        d = ag.setdefault(who, {
            "done": 0, "durs": [], "first_ok": 0, "rework": 0,
            "verified": 0, "verify_pass": 0, "returns": 0,
        })
        d["done"] += 1
        if observe:
            _kpi_observe(fm, d.setdefault("metadata_observation", {}))
        t0, t1 = _dt(fm.get("claimed_at", "")), _dt(fm.get("completed_at", "") or fm.get("verified_at", ""))
        if t0 and t1 and t1 >= t0:
            d["durs"].append(t1 - t0)
        try:
            rc = int(fm.get("return_count") or 0)
        except ValueError:
            rc = 0
        try:
            qr = int(fm.get("quick_rejects") or 0)
        except ValueError:
            qr = 0
        d["returns"] += rc
        if rc == 0 and qr == 0:
            d["first_ok"] += 1
        if rc > 0:
            d["rework"] += 1
        vs = (fm.get("verify_status") or "").strip()
        if vs:
            d["verified"] += 1
            if vs == "통과":
                d["verify_pass"] += 1

    workers = []
    for who, d in ag.items():
        durs = d.pop("durs")
        row = {"who": who, "done": d["done"], "returns": d["returns"]}
        if durs:
            row["avg_min"] = round(statistics.mean(durs) / 60, 1)
            row["p50_min"] = round(statistics.median(durs) / 60, 1)
            arr = sorted(durs)
            p95 = arr[min(len(arr) - 1, int(len(arr) * 0.95))]
            row["p95_min"] = round(p95 / 60, 1)
        else:
            row["avg_min"] = row["p50_min"] = row["p95_min"] = None
        row["first_ok_pct"] = _pct(d["first_ok"], d["done"])
        row["rework_pct"] = _pct(d["rework"], d["done"])
        row["verify_pass_pct"] = _pct(d["verify_pass"], d["verified"]) if d["verified"] else None
        if observe:
            obs=d.get("metadata_observation", {})
            keys=("official_result_present_n","official_result_pass_n","official_result_nonpass_n",
                  "verification_conflict_n","legacy_status_only_n","verification_unknown_n",
                  "request_claim_ordered_n","claim_completed_ordered_n","completed_stamp_n",
                  "start_equals_claim_n","distinct_start_stamp_n","start_clock_invalid_n",
                  "verify_equals_completed_n","model_ordered_stage_stamps_n",
                  "handler_ordered_stage_stamps_n","verify_ordered_stage_stamps_n")
            row["metadata_observation"]={k:int(obs.get(k,0)) for k in keys}
            row["metadata_observation"]["official_result_coverage_pct"]=_pct(obs.get("official_result_present_n",0),d["done"])
            row["metadata_observation"]["nonconflicting_result_pass_pct_all"]=_pct(obs.get("official_result_pass_n",0),d["done"])
        workers.append(row)
    workers.sort(key=lambda r: (-r["done"], r["who"]))
    return {
        "at": datetime.now().astimezone().isoformat(timespec="seconds"),
        "tickets_scanned": len(files),
        "workers": workers,
        **({"metadata_semantics": "official verify_result metadata coverage; conflicts excluded from pass; not independent evidence; legacy ranking fields unchanged; same start/claim or verify/completed stamps are not separate runtime evidence"} if observe else {}),
    }


def main():
    args = sys.argv[1:]
    as_json = "--json" in args
    min_n = 3
    if "--min" in args:
        min_n = int(args[args.index("--min") + 1])
    data = collect()
    try:
        os.makedirs(os.path.dirname(OUT), exist_ok=True)
        tmp = OUT + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1)
        os.replace(tmp, OUT)
    except OSError as _e:
        print(f"[silent-io] agent_perf_stats write failed: {_e}", file=sys.stderr)
    if as_json:
        print(json.dumps(data, ensure_ascii=False))
        return
    if data.get("metadata_semantics"):
        print("검증통과 열=구형 verify_status 기준(배정 호환 유지). 정본 verify_result/충돌/누락·시간 근거는 JSON metadata_observation; 독립 실증이 아닙니다.")
    rows = [r for r in data["workers"] if r["done"] >= min_n]
    print(f"담당자별 성과 통계 · {data['at']} · 완료티켓 {data['tickets_scanned']}건 · {len(data['workers'])}명 중 {len(rows)}명(≥{min_n}건)")
    print(f"{'담당자':<14}{'완료':>5}{'최초성공':>9}{'재작업':>8}{'검증통과':>9}{'평균분':>8}{'P50':>7}{'P95':>7}{'반납':>6}")
    for r in rows:
        print(f"{r['who']:<14}{r['done']:>5}"
              f"{(str(r['first_ok_pct'])+'%') if r['first_ok_pct'] is not None else '-':>9}"
              f"{(str(r['rework_pct'])+'%') if r['rework_pct'] is not None else '-':>8}"
              f"{(str(r['verify_pass_pct'])+'%') if r['verify_pass_pct'] is not None else '-':>9}"
              f"{r['avg_min'] if r['avg_min'] is not None else '-':>8}"
              f"{r['p50_min'] if r['p50_min'] is not None else '-':>7}"
              f"{r['p95_min'] if r['p95_min'] is not None else '-':>7}"
              f"{r['returns']:>6}")
    print(f"저장: {OUT}")


if __name__ == "__main__":
    main()
