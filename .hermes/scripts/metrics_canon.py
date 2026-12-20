#!/usr/bin/env python3
# 261221 muse_4 갈래A: 지표 정본 단일화 (무토큰)
# - 모든 지표 기록은 schema_version + ts(KST) + source를 가진다. 생산자는 stamp()를 쓴다.
# - 설계 적용률 정본 정의는 여기 한 곳: queue.db 설계 티켓 완료/(완료+대기+진행중+보류).
#   문서 수(artifact_registry design_count)·분류표 비율은 별도 지표로 이름 분리한다.
# - 낡음 감지: check가 각 지표 마지막 기록 나이·버전·시각 유무를 보고,
#   임계 초과/경고 시 #총괄 알림(같은 경고 6시간 중복 방지).
# 사용: metrics_canon.py check [--alert] | metrics_canon.py summary
import json, pathlib, subprocess, sys, time
from datetime import datetime, timezone, timedelta
KST = timezone(timedelta(hours=9))
HOME = pathlib.Path.home()
STATE = HOME / ".hermes/state"
SCHEMA_VERSION = 2
DESIGN_RATE_BASIS = "정본: queue.db 설계 티켓 완료/(완료+대기+진행중+보류) (decision_design_metrics)"
# (이름, 파일, 종류, 낡음 임계초)
SOURCES = [
    ("구조지표", "structure_metrics.jsonl", "jsonl", 2 * 3600),
    ("조율지표", "coord_metrics.jsonl", "jsonl", 3600),
    ("설계적용률", "design_adoption.json", "json", 2 * 3600),
    ("증거연계", "evidence_link_index.json", "json", 2 * 3600),
    ("산출물등록부", "artifact_registry.json", "json", 2 * 3600),
    ("스킬사용기록", "../runtime/state/skill_usage.json", "json", 7 * 86400),
]

def now_iso():
    return datetime.now(KST).isoformat(timespec="seconds")

def stamp(record, source):
    record.setdefault("schema_version", SCHEMA_VERSION)
    record.setdefault("ts", now_iso())
    record.setdefault("source", source)
    return record

def parse_ts(v):
    if not v:
        return None
    try:
        dt = datetime.fromisoformat(str(v).replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=KST)
        return dt
    except Exception:
        return None

def last_record(path, kind):
    if not path.exists():
        return None
    try:
        if kind == "jsonl":
            lines = [l for l in path.read_text(encoding="utf-8", errors="ignore").splitlines() if l.strip()]
            return json.loads(lines[-1]) if lines else None
        return json.loads(path.read_text(encoding="utf-8", errors="ignore"))
    except Exception:
        return None

def collect():
    now = datetime.now(KST)
    sections, warnings = {}, []
    for name, fname, kind, limit in SOURCES:
        rec = last_record(STATE / fname, kind)
        if rec is None:
            sections[name] = {"파일": fname, "상태": "없음"}
            warnings.append(f"{name} 기록 없음({fname})")
            continue
        ts_raw = rec.get("ts") or rec.get("updated") or rec.get("last_updated") or ""
        dt = parse_ts(ts_raw)
        age = int((now - dt).total_seconds()) if dt else None
        stale = age is None or age > limit
        sec = {"파일": fname, "ts": ts_raw or None, "나이초": age,
               "schema_version": rec.get("schema_version"), "낡음": stale,
               "임계초": limit}
        if name == "구조지표":
            for k in ("대기", "진행중", "완료24h", "증거없는비율", "증거연계율", "지표경고", "BOOT미확인담당"):
                sec[k] = rec.get(k)
            if rec.get("지표경고"):
                warnings.append(f"구조지표 경고: {rec['지표경고']}")
        if name == "설계적용률":
            sec["설계적용률_실측"] = rec.get("설계적용률_실측")
            sec["설계분모"] = rec.get("설계분모")
            sec["기준"] = DESIGN_RATE_BASIS
        if name == "산출물등록부":
            sec["design_count"] = rec.get("design_count")
            sec["apply_rate_pct"] = rec.get("apply_rate_pct")
            sec["apply_basis"] = rec.get("apply_basis")
        if name == "증거연계":
            sec["연계율"] = rec.get("연계율")
        sections[name] = sec
        if dt is None:
            warnings.append(f"{name} 시각 필드 없음/파싱불가({fname})")
        elif stale:
            warnings.append(f"{name} 낡음 {age // 60}분(임계 {limit // 60}분, {fname})")
        if rec.get("schema_version") != SCHEMA_VERSION and name != "스킬사용기록":
            warnings.append(f"{name} schema_version={rec.get('schema_version')} (정본 {SCHEMA_VERSION} 아님)")
    return {"schema_version": SCHEMA_VERSION, "ts": now_iso(), "source": "metrics_canon",
            "설계적용률기준": DESIGN_RATE_BASIS, "지표": sections, "경고": warnings}

def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "check"
    data = collect()
    out = STATE / "metrics_canon.json"
    out.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    print(json.dumps({"ts": data["ts"], "경고": data["경고"],
                      "지표": {k: {"ts": v.get("ts"), "낡음": v.get("낡음")} for k, v in data["지표"].items()}},
                     ensure_ascii=False))
    if cmd == "summary":
        return 0
    if data["경고"] and "--alert" in sys.argv:
        alert_state = STATE / "metrics_canon_alert.json"
        try:
            st = json.loads(alert_state.read_text())
        except Exception:
            st = {}
        key = "|".join(sorted(data["경고"]))
        now = int(time.time())
        if st.get("key") != key or now - int(st.get("last_alert", 0)) >= 6 * 3600:
            msg = "[지표 정본 경고] " + " / ".join(data["경고"])[:600]
            subprocess.run([sys.executable, str(HOME / ".hermes/scripts/team_bus.py"),
                            "send", "#총괄", msg, "--from", "muse_4"],
                           capture_output=True, text=True, timeout=60)
            alert_state.write_text(json.dumps({"key": key, "last_alert": now}, ensure_ascii=False),
                                   encoding="utf-8")
            print("지표 경고 알림 발송 #총괄")
        else:
            print("지표 경고 동일 — 6시간 중복 알림 생략")
    return 1 if data["경고"] else 0

if __name__ == "__main__":
    sys.exit(main())
