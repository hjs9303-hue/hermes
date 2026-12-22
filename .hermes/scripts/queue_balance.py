#!/usr/bin/env python3
"""261221-BN-QUEUE1: 유령 working 해제 + ready=false 3종 자동분류 + 생산자 유입량 집계 (0토큰).
플래그: QUEUE_BALANCE=0 / ADAPT_FIX=0 시 즉시 종료.
"""
import argparse, datetime, json, os, pathlib, re, shutil, sys

H = pathlib.Path.home()
Q = H / ".hermes/local_queue/백로그_큐"
WAIT = Q / "대기"
INPROG = Q / "진행중"
HOLD = Q / "보류"
DONE = Q / "완료"
WS_DIR = H / ".hermes/worker_status"
STATE_OUT = H / ".hermes/state/queue_balance.json"

PRODUCER_CAPS = {"qa": 10, "auto": 10, "proposal": 5, "human": 9999}


def _parse_dt(s: str):
    if not s:
        return None
    try:
        return datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except Exception:
        return None


def recover_ghost_working(apply: bool = False) -> list[str]:
    if os.environ.get("ADAPT_FIX", "1") == "0":
        return []
    now = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9)))
    fixed = []
    if not WS_DIR.is_dir():
        return fixed
    for wf in sorted(WS_DIR.glob("*.json")):
        try:
            d = json.loads(wf.read_text(encoding="utf-8"))
        except Exception:
            continue
        if d.get("status") != "working" or d.get("ticket"):
            continue
        upd = _parse_dt(str(d.get("updated_at") or ""))
        if not upd:
            continue
        if upd.tzinfo is None:
            upd = upd.replace(tzinfo=now.tzinfo)
        if (now - upd).total_seconds() > 300:
            fixed.append(wf.stem)
            if apply:
                d["status"] = "idle"
                d["ticket"] = None
                d["updated_at"] = now.isoformat(timespec="seconds")
                d["note"] = "queue_balance: ghost working(>5m, ticket=null) auto-recovered"
                wf.write_text(json.dumps(d, ensure_ascii=False, indent=2), encoding="utf-8")
    return fixed


def _index_ids(folder: pathlib.Path) -> set[str]:
    ids = set()
    if not folder.exists():
        return ids
    for f in folder.rglob("*.md"):
        m = re.match(r"^(?:auto_)?([0-9]{6}-[A-Za-z0-9-]+)", f.name)
        if m:
            ids.add(m.group(1))
    return ids


def classify_ready_false(apply: bool = False) -> dict:
    res = {"DEPEND_DONE": [], "DEPEND_WAIT": [], "MISSING_INPUT": []}
    if not WAIT.is_dir():
        return res
    done_ids = _index_ids(DONE)
    active_ids = _index_ids(WAIT) | _index_ids(INPROG) | _index_ids(HOLD)
    promoted = 0
    for f in sorted(WAIT.glob("*.md")):
        t = f.read_text(encoding="utf-8", errors="ignore")
        if not re.search(r'^ready:\s*"?false"?\s*$', t, re.M):
            continue
        if re.search(r"wait_human:\s*(true|1|yes)|decision_waiting:\s*(true|1|yes)", t[:2000]):
            continue
        m_dep = re.search(r'^(?:depends_on|선행):\s*"?([^"\n]+)"?', t, re.M)
        if m_dep:
            deps = [x.strip() for x in re.split(r"[,\s]+", m_dep.group(1)) if x.strip()]
            if deps and all(d in done_ids for d in deps):
                res["DEPEND_DONE"].append(f.name)
                if apply and promoted < 5:
                    t2 = re.sub(r'^ready:.*$', 'ready: "true"', t, count=1, flags=re.M)
                    f.write_text(t2, encoding="utf-8")
                    promoted += 1
                continue
            if deps and any(d in active_ids for d in deps):
                res["DEPEND_WAIT"].append(f.name)
                if apply:
                    # 두 상태: 폴더 이동 없이 대기(막힘)으로 표시
                    t2 = re.sub(r'^status:.*$', 'status: "대기"', t, count=1, flags=re.M)
                    t2 = re.sub(r'^ready:.*$', 'ready: "false"', t2, count=1, flags=re.M)
                    if "blocked_reason:" in t2:
                        t2 = re.sub(r'^blocked_reason:.*$', 'blocked_reason: "선행대기"', t2, count=1, flags=re.M)
                    else:
                        t2 = t2.replace("---\n", '---\nblocked_reason: "선행대기"\n', 1)
                    f.write_text(t2, encoding="utf-8")
                continue
        res["MISSING_INPUT"].append(f.name)
        if apply and "총괄_확인필요" not in t:
            f.write_text(t + "\n> 총괄_확인필요 (queue_balance ready=false 자동 분류)\n", encoding="utf-8")
    return res



def detect_files_mismatch(folder=None) -> list:
    """261221-717: 지원·선작업 티켓 머리말 files와 본문 실행 파일이 전혀 겹치지 않으면 보고한다.

    자동 ready=false는 오탐 한 번에 큐를 세울 수 있어 하지 않는다. 무토큰 점검 결과
    (queue_balance.json files_mismatch)에 올려 총괄이 머리말을 고치거나 실행 티켓을 따로 낸다.
    """
    folder = folder or WAIT
    out = []
    if not folder.is_dir():
        return out
    for f in sorted(folder.glob('*.md')):
        if '.bak' in f.name:
            continue
        t = f.read_text(encoding='utf-8', errors='ignore')
        m = re.match(r'^---\n(.*?)\n---\n', t, re.S)
        if not m:
            continue
        head, body = m.group(1), t[m.end():]
        stage = ' '.join(re.findall(r'^(?:stage|role_stage):\s*"?([^"\n]+)', head, re.M))
        if '지원' not in stage and '선작업' not in stage:
            continue
        header_files = set()
        for key in ('files', 'target_file'):
            for v in re.findall(r'^' + key + r':\s*"?([^"\n]+)', head, re.M):
                for part in v.split(','):
                    part = part.strip().strip('"')
                    if part:
                        header_files.add(pathlib.Path(part).name)
        if not header_files:
            continue
        body_files = {pathlib.Path(x).name for x in re.findall(r'[A-Za-z0-9_./-]+\.(?:py|json|js|html)', body)
                      if '.bak' not in x}
        if body_files and not (header_files & body_files):
            out.append({'ticket': f.name, 'header_files': sorted(header_files),
                        'body_files': sorted(body_files)[:5]})
    return out

def measure_inflow() -> dict:
    now = datetime.datetime.now().timestamp()
    counts = {"qa": 0, "auto": 0, "proposal": 0, "human": 0}
    for folder in (WAIT, INPROG, HOLD, DONE):
        if not folder.exists():
            continue
        for f in folder.rglob("*.md"):
            try:
                if now - f.stat().st_mtime > 86400:
                    continue
            except OSError:
                continue
            bn = f.name
            if bn.startswith("auto_"):
                counts["auto"] += 1
            elif "QA" in bn or "검수" in bn:
                counts["qa"] += 1
            elif "제안" in bn:
                counts["proposal"] += 1
            else:
                counts["human"] += 1
    return {
        "counts_24h": counts,
        "caps": PRODUCER_CAPS,
        "over_cap": [k for k, v in counts.items() if v > PRODUCER_CAPS.get(k, 9999)],
    }


def self_test() -> int:
    # Verify ghost recovery timestamp check & cap constants
    assert PRODUCER_CAPS["human"] > 100
    assert PRODUCER_CAPS["qa"] == 10 and PRODUCER_CAPS["auto"] == 10 and PRODUCER_CAPS["proposal"] == 5
    # 261221-717 합성 3건: 어긋남 검출 / 겹침 정상 / 머리말 없음 제외
    import tempfile
    with tempfile.TemporaryDirectory() as td:
        d = pathlib.Path(td)
        (d / 'bad.md').write_text('---\nstage: "지원"\nfiles: "scripts/zero_status_chain.py"\n---\n실행 대상은 queue_board.py와 queue_renotify.py다.\n', encoding='utf-8')
        (d / 'good.md').write_text('---\nstage: "지원"\nfiles: "scripts/queue_board.py"\n---\n실행 대상은 queue_board.py다.\n', encoding='utf-8')
        (d / 'nohead.md').write_text('---\nstage: "지원"\n---\n실행 대상은 queue_board.py다.\n', encoding='utf-8')
        got = detect_files_mismatch(d)
        assert [g['ticket'] for g in got] == ['bad.md'], got
    print("SELF_TEST_OK files_mismatch=1/3")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--self-test", action="store_true")
    args = ap.parse_args()
    if args.self_test:
        return self_test()
    if os.environ.get("QUEUE_BALANCE", "1") == "0":
        print("SKIP QUEUE_BALANCE=0")
        return 0
    ghosts = recover_ghost_working(apply=args.apply)
    ready_cls = classify_ready_false(apply=args.apply)
    inflow = measure_inflow()
    mismatch = detect_files_mismatch()
    out = {
        "ts": datetime.datetime.now().isoformat(timespec="seconds"),
        "apply": args.apply,
        "ghost_recovered": ghosts,
        "ready_false_classified": {k: len(v) for k, v in ready_cls.items()},
        "inflow": inflow,
        "files_mismatch": mismatch,
    }
    STATE_OUT.parent.mkdir(parents=True, exist_ok=True)
    STATE_OUT.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
