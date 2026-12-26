#!/usr/bin/env python3
# 261221 muse_4 갈래A: BOOT 수신확인 등록 절차 (무토큰)
# 사용: boot_ack.py list        # teams.json 대비 미확인 명단
#       boot_ack.py ack <이름>  # 본인 세션 시작 시 등록 (대리 등록 금지)
#       boot_ack.py sync [--dry-run]  # worker_status 활성(working/idle) 기준 일괄 동기화
# 저장: state/boot_ack.json schema v2 {"acks": {이름: ts}} — 옛 list 형식도 읽는다.
# 261221 muse_4 후속: 확인 수는 현역 명단 기준으로 센다. 명단 밖 이름(레인·퇴역 등)의
# 등록은 명단외확인으로 따로 보여 확인 수가 부풀지 않게 한다(실측: 확인 11 중 현역 7).
import datetime, json, pathlib, sys, time
HOME = pathlib.Path.home()
ACK = HOME / ".hermes/state/boot_ack.json"
TEAMS = HOME / ".hermes/registry/teams.json"
STATUS_DIR = HOME / ".hermes/worker_status"
ACTIVE_STATUSES = frozenset({"working", "idle"})

def load():
    try: raw = json.loads(ACK.read_text())
    except Exception: raw = []
    if isinstance(raw, dict):
        return dict(raw, schema_version=raw.get("schema_version", 2), acks=dict(raw.get("acks", {})))
    return {"schema_version": 2, "acks": {n: None for n in raw}}  # legacy: 시각 미상

def members():
    try: d = json.loads(TEAMS.read_text())
    except Exception: return []
    out = []
    for team in ("총괄팀", "실행팀", "지원팀"):
        out += d.get("teams", {}).get(team, [])
    retired = set(d.get("retired", [])) | set(d.get("unavailable", []))
    return sorted({m for m in out if m not in retired})

def dormant_members():
    try: d = json.loads(TEAMS.read_text())
    except Exception: return set()
    return set(d.get("teams", {}).get("휴면", []))

def _is_recent_iso(ts_str, max_hours=24):
    if not ts_str:
        return False
    try:
        dt = datetime.datetime.fromisoformat(str(ts_str))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.datetime.now().astimezone().tzinfo)
        age = (datetime.datetime.now(dt.tzinfo) - dt).total_seconds()
        return 0 <= age <= max_hours * 3600
    except Exception:
        return False

def sync_active(data, dry_run=False):
    mem = members()
    dormant = dormant_members()
    synced = []
    skipped = []
    for m in mem:
        cur_ts = data["acks"].get(m)
        if m in data["acks"] and cur_ts:
            continue
        if m in dormant:
            skipped.append({"worker": m, "why": "휴면"})
            continue
        st_path = STATUS_DIR / f"{m}.json"
        try:
            st = json.loads(st_path.read_text(encoding="utf-8"))
        except Exception:
            skipped.append({"worker": m, "why": "상태파일없음"})
            continue
        status = str(st.get("status") or "").strip().lower()
        seen = st.get("last_seen") or st.get("updated_at")
        if status in ACTIVE_STATUSES and _is_recent_iso(seen, max_hours=24):
            ts = str(seen or time.strftime("%Y-%m-%dT%H:%M:%S%z"))
            if not dry_run:
                data["acks"][m] = ts
            synced.append({"worker": m, "status": status, "ts": ts})
        else:
            skipped.append({"worker": m, "why": f"비활성({status or 'unknown'})"})
    if not dry_run and synced:
        ACK.parent.mkdir(parents=True, exist_ok=True)
        ACK.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    return {"synced": synced, "skipped": skipped, "dry_run": dry_run}

def _legacy_main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else "list"
    data = load()
    if cmd == "ack":
        if len(sys.argv) < 3:
            print("사용법: boot_ack.py ack <이름>"); return 2
        name = sys.argv[2]
        data["acks"][name] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        ACK.parent.mkdir(parents=True, exist_ok=True)
        ACK.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
        print(f"boot_ack 등록: {name} {data['acks'][name]}")
        if name not in members():
            print(f"주의: {name}은 현역 명단(teams.json)에 없어 명단외확인으로 셉니다. "
                  "정규 이름이 맞는지 확인하세요.")
        return 0
    if cmd == "sync":
        dry = "--dry-run" in sys.argv
        res = sync_active(data, dry_run=dry)
        print(json.dumps(res, ensure_ascii=False))
        return 0
    if cmd == "list":
        acked = set(data["acks"]); mem = members()
        missing = [m for m in mem if m not in acked]
        print(json.dumps({"확인": sorted(acked & set(mem)), "미확인": missing,
                          "명단외확인": sorted(acked - set(mem)),
                          "현역수": len(mem),
                          "절차": "세션 시작 시 본인이 boot_ack.py ack <이름> 실행"},
                         ensure_ascii=False))
        return 1 if missing else 0
    print("사용법: boot_ack.py [list|ack <이름>|sync [--dry-run]]"); return 2


# 261226-ROSTER-BOOT-HQEXEC-WIRE: current contract, with one rollback switch.
import argparse, hashlib, os, re, fcntl
REGISTRY = HOME / ".hermes/state/workers_registry.json"
BOOT_VERSION = "n100.boot.v3.1"
TEAM_ORDER = ("설계감리팀", "총괄팀", "실행팀", "지원팀")
BOOT_RULES = (
    "우선순위: 지우님 최신 지시 → N100_MAP.md → docs/N100_BIBLE.md → 현재 티켓/지령서. 과거 BOOT·대화·교훈은 이력일 뿐 현재 팀/경로를 덮지 않는다.",
    "큐 정본 ~/.hermes/local_queue/백로그_큐/ : queue_board.py list→claim→검증→done. 기존 티켓·파일 점유와 depends_on을 먼저 확인. NAS 대기/는 레거시.",
    "명부 정본 ~/.hermes/state/workers_registry.json ; registry/workers_registry.json은 444 조회 거울, scripts/workers_registry.json의 빈 구파일은 사용 금지.",
    "소통 team_bus.py: 정규 ID 사용, 정보는 info, 결정만 ask. 실제 reply·증거를 확인하고 wake 남발 금지.",
    "보호: 무삭제·수정 전 백업·기존 ENV=0 롤백·core_lock.py 승인/잠금 준수. 444 수동 해제 및 같은 파일 동시 수정 금지.",
    "기존 부품·0토큰 우선. 실제 작동·회귀검증·파일 증거로만 완료. 문법검사/ACK/보고서 존재만으로 완료 금지.",
    "인계: 티켓 ID·정본 경로·마지막 실측·미해결 원인·검증 명령·롤백·다음 담당을 기록. 과거 지식은 core_kit --find로 필요 부분만 조회.",
)


def current_enabled():
    return os.getenv("BOOT_CURRENT_V1", "1") != "0"


def boot_contract(registry_path=None, today=None):
    # Read exactly the canonical derived registry; never assume an outdated roster.
    path = pathlib.Path(registry_path or REGISTRY)
    raw = path.read_bytes()
    reg = json.loads(raw)
    teams = reg.get("teams")
    workers = reg.get("workers")
    if not isinstance(teams, dict) or not isinstance(workers, dict) or any(t not in teams for t in TEAM_ORDER):
        raise ValueError("current_four_team_registry_missing")
    today = today or datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).date()
    roster, ids, inactive = {}, set(), []
    for team in TEAM_ORDER:
        if not isinstance(teams[team], list):
            raise ValueError("invalid_team_list")
        rows = []
        for name in teams[team]:
            if not isinstance(name, str) or not re.fullmatch(r"[\w.-]{1,80}", name) or name in ids:
                raise ValueError("invalid_or_duplicate_worker")
            ids.add(name)
            w = workers.get(name)
            if not isinstance(w, dict) or w.get("team") != team:
                raise ValueError("worker_team_mismatch:" + name)
            display = str(w.get("display_name") or name)
            if not display or len(display) > 80 or "\n" in display or "\r" in display:
                raise ValueError("invalid_display_name:" + name)
            expires = str(w.get("expires_at") or "")
            expired = bool(expires and datetime.date.fromisoformat(expires) <= today)
            off = ((name == "codex_verifier_01" and os.getenv("CODEX_ENABLED", "1") == "0") or
                   (name == "codex_verifier_02" and os.getenv("CODEX2_ENABLED", "1") == "0") or
                   (name == "codex_verifier_03" and os.getenv("CODEX3_ENABLED", "1") == "0") or
                   (name == "codex_auto_2" and os.getenv("CODEX_AUTO_2_ENABLED", "1") == "0") or
                   (name == "codex_auto_3" and os.getenv("CODEX_AUTO_3_ENABLED", "1") == "0"))
            disabled = bool(w.get("dormant")) or w.get("status") in ("retired", "expired_fallback", "unavailable") or expired or off
            row = {"id": name, "display": display, "expires": expires, "active": not disabled}
            rows.append(row)
            if disabled:
                inactive.append(name)
        roster[team] = rows
    pools = reg.get("pools") or {}
    support_pools = pools.get("지원팀", [])
    if not isinstance(support_pools, list) or any(not isinstance(x, str) or not re.fullmatch(r"[\w.-]{1,80}", x) for x in support_pools):
        raise ValueError("invalid_support_pool")
    active = sorted({r["id"] for rr in roster.values() for r in rr if r["active"]})
    alias_source = reg.get("aliases") or {}
    if not isinstance(alias_source, dict):
        raise ValueError("invalid_aliases")
    aliases = {str(k):v for k,v in alias_source.items() if isinstance(v,str) and v in ids and isinstance(k,str)}
    safe = {"version": BOOT_VERSION, "registry_schema": str(reg.get("schema_version", "")),
            "teams": roster, "pools": support_pools, "aliases": aliases, "rules": BOOT_RULES}
    digest = hashlib.sha256(json.dumps(safe, ensure_ascii=False, sort_keys=True, separators=(",",":")).encode()).hexdigest()
    lines = ["# N100 현재 세션 부팅 계약 (4대 팀 · 과거 BOOT 우선 금지)",
             "BOOT_VERSION=" + BOOT_VERSION, "BOOT_HASH=" + digest,
             "명부 활성=%d · 비활성=%d · 지원 풀 별도=%d" % (len(active), len(inactive), len(support_pools))]
    for team in TEAM_ORDER:
        rr = roster[team]
        names = ["%s(%s)%s%s" % (x["id"], x["display"],
                 " 만료:"+x["expires"] if x["expires"] else "",
                 "" if x["active"] else " [비활성]") for x in rr]
        lines.append("- %s %d명: %s" % (team, sum(x["active"] for x in rr), " · ".join(names)))
    lines += ["- 지원 무료 풀(사람 명부 제외): " + " · ".join(support_pools),
              "", "## 현재 실행 규칙"] + ["- " + rule for rule in BOOT_RULES]
    lines.append("- 본인이 읽은 이 BOOT_HASH와 실제 세션 ID로 수신 확인: "
                 "python3 ~/.hermes/scripts/boot_ack.py ack <정규ID> --boot-hash "
                 + digest + " --session-id <실제세션ID>. 접속/working 상태는 수신 확인이 아니다.")
    return {"boot_version": BOOT_VERSION, "boot_hash": digest, "registry_sha256": hashlib.sha256(raw).hexdigest(),
            "registry_schema": safe["registry_schema"], "members": active, "inactive": inactive,
            "aliases": aliases, "text": "\n".join(lines)+"\n"}


def _write_atomic(path, text):
    path = pathlib.Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp.%d" % os.getpid())
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def write_current_boot(json_path, md_path):
    c = boot_contract()
    payload = {k:c[k] for k in ("boot_version","boot_hash","registry_sha256","registry_schema","text")}
    payload.update(ts=datetime.datetime.now().astimezone().isoformat(timespec="seconds"),
                   boot_lines=len(c["text"].splitlines()), boot_total_lines=len(c["text"].splitlines()),
                   lessons=[], source="state/workers_registry.json")
    _write_atomic(json_path,json.dumps(payload,ensure_ascii=False,indent=1))
    _write_atomic(md_path,c["text"])
    return payload


def _receipt_data():
    try:
        raw=json.loads(ACK.read_text())
    except FileNotFoundError:
        raw={}
    if isinstance(raw,list):
        raw={"acks":{n:None for n in raw}}
    if not isinstance(raw,dict) or not isinstance(raw.get("acks",{}),dict) or not isinstance(raw.get("receipts",{}),dict):
        raise ValueError("invalid_boot_receipt_data")
    raw.setdefault("acks",{})
    raw.setdefault("receipts",{})
    raw["schema_version"]=3
    return raw


def receipt_status(contract=None,data=None):
    c=contract or boot_contract()
    d=data if data is not None else _receipt_data()
    accepted=[]
    for n in c["members"]:
        r=d.get("receipts",{}).get(n)
        if (isinstance(r,dict) and r.get("source")=="explicit_self_ack"
            and r.get("boot_hash")==c["boot_hash"] and r.get("session_id")
            and _is_recent_iso(r.get("ts"),max_hours=24)):
            accepted.append(n)
    legacy=[n for n in c["members"] if n in d.get("acks",{}) and n not in accepted]
    return {"확인":accepted,"미확인":[n for n in c["members"] if n not in accepted],
            "legacy_unverified":legacy,"현역수":len(c["members"]),"boot_hash":c["boot_hash"],
            "inactive": c["inactive"], "receipt_scope":"explicit current-version receipt; runtime session matching not independently verified"}


def record_current_receipt(name, boot_hash, session_id):
    # Serialize read-modify-write; no auto-ACK from worker status.
    lock=ACK.with_suffix(ACK.suffix+".lock")
    lock.parent.mkdir(parents=True,exist_ok=True)
    with lock.open("a+") as f:
        fcntl.flock(f,fcntl.LOCK_EX)
        c=boot_contract()
        name=c["aliases"].get(name,name)
        if name not in c["members"]:
            raise ValueError("unknown_or_inactive_worker")
        if boot_hash!=c["boot_hash"]:
            raise ValueError("stale_or_wrong_boot_hash")
        if (not re.fullmatch(r"[\w.:-]{3,128}",session_id or "") or
            session_id.lower() in {"unknown","none","test","session","actual","실제세션id"}):
            raise ValueError("actual_session_id_required")
        d=_receipt_data()
        d["receipts"][name]={"source":"explicit_self_ack","boot_hash":boot_hash,"session_id":session_id,
                             "ts":datetime.datetime.now().astimezone().isoformat(timespec="seconds")}
        _write_atomic(ACK,json.dumps(d,ensure_ascii=False,indent=1))
        return {"ok":True,"worker":name,"boot_hash":boot_hash,"session_id":session_id}


def main():
    if not current_enabled():
        return _legacy_main()
    ap=argparse.ArgumentParser()
    ap.add_argument("cmd",choices=("ack","list","sync"),nargs="?",default="list")
    ap.add_argument("name",nargs="?")
    ap.add_argument("--boot-hash",default="")
    ap.add_argument("--session-id",default="")
    ap.add_argument("--dry-run",action="store_true")
    args=ap.parse_args()
    try:
        if args.cmd=="ack":
            if not args.name:
                raise ValueError("worker_required")
            out=record_current_receipt(args.name,args.boot_hash,args.session_id)
            print(json.dumps(out,ensure_ascii=False));return 0
        out=receipt_status()
        if args.cmd=="sync":
            # Compatibility entry point; report only. Old timestamp receipts are preserved.
            out.update(synced=[],dry_run=args.dry_run,manual_receipt_required=True)
            print(json.dumps(out,ensure_ascii=False));return 0
        print(json.dumps(out,ensure_ascii=False))
        return 1 if out["미확인"] else 0
    except (OSError,ValueError,TypeError,KeyError) as e:
        print(json.dumps({"ok":False,"error":type(e).__name__,"detail":str(e)[:160]},ensure_ascii=False))
        return 2

if __name__ == "__main__":
    sys.exit(main())
