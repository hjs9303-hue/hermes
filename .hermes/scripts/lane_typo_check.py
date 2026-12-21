#!/usr/bin/env python3
"""활성 오타 레인 점검/정리. 정본은 registry/teams.json 이름.
오타 변형 queueing/queueing_2 (정본 queing/queing_2)를 team_topics 구독자,
worker_status, 진행중 폴더에서 찾는다. --apply: 백업 후 정본 교체, 오타 파일/빈 폴더 아카이브(삭제 없음).
"""
import argparse, json, os, shutil, sys, time
from pathlib import Path
HOME = Path.home()
TYPO = {"queueing": "queing", "queueing_2": "queing_2", "queueing_1": "queing"}
TOPICS = HOME / ".hermes/registry/team_topics.json"
WSTATUS = HOME / ".hermes/worker_status"
QUEUE = HOME / ".hermes/local_queue/백로그_큐"
def scan():
    found = []
    try:
        topics = json.loads(TOPICS.read_text(encoding="utf-8")).get("topics", {})
    except Exception:
        topics = {}
    for topic, members in topics.items():
        for m in members:
            if m in TYPO:
                found.append({"kind": "team_topics", "where": topic, "name": m, "canon": TYPO[m]})
    for name in TYPO:
        if (WSTATUS / f"{name}.json").exists():
            found.append({"kind": "worker_status", "where": str(WSTATUS / f"{name}.json"), "name": name, "canon": TYPO[name]})
        d = QUEUE / "진행중" / name
        if d.is_dir():
            found.append({"kind": "진행중폴더", "where": str(d), "name": name, "canon": TYPO[name],
                          "files": len(list(d.glob("*.md")))})
    return found
def apply(found):
    stamp = time.strftime("%Y%m%d_%H%M%S")
    actions = []
    if any(f["kind"] == "team_topics" for f in found):
        bak = TOPICS.with_name(TOPICS.name + f".bak_muse4_typo_{stamp}")
        shutil.copy2(TOPICS, bak)
        data = json.loads(TOPICS.read_text(encoding="utf-8"))
        for topic, members in data.get("topics", {}).items():
            new = []
            for m in members:
                m2 = TYPO.get(m, m)
                if m2 not in new:
                    new.append(m2)
            data["topics"][topic] = new
        data["updated"] = time.strftime("%Y-%m-%d")
        tmp = TOPICS.with_suffix(".json.tmp_muse4")
        tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        os.replace(tmp, TOPICS)
        actions.append(f"team_topics 정본 교체, 백업 {bak.name}")
    arch = WSTATUS / "_archive" / f"typo_lanes_{stamp}"
    for f in found:
        if f["kind"] == "worker_status":
            arch.mkdir(parents=True, exist_ok=True)
            shutil.move(f["where"], arch / Path(f["where"]).name)
            actions.append(f"worker_status 오타 아카이브 {f['name']}.json -> {arch}")
        if f["kind"] == "진행중폴더" and f.get("files", 0) == 0:
            dest_root = QUEUE / "_아카이브" / f"typo_lanes_{stamp}"
            dest_root.mkdir(parents=True, exist_ok=True)
            shutil.move(f["where"], dest_root / f["name"])
            actions.append(f"진행중 빈 오타 폴더 아카이브 {f['name']} -> {dest_root}")
        elif f["kind"] == "진행중폴더":
            actions.append(f"진행중 오타 폴더에 티켓 {f['files']}건 있어 이동 보류: {f['where']}")
    return actions
def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--check", action="store_true"); ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    found = scan()
    print(f"활성 오타 레인 {len(found)}건")
    for f in found:
        print(f"  {f['kind']} {f['where']}: {f['name']} -> 정본 {f['canon']}")
    if a.apply and found:
        for act in apply(found):
            print(" ", act)
        found2 = scan()
        print(f"재검사 오타 레인 {len(found2)}건")
        return 0 if not found2 else 1
    return 1 if (a.check and found) else 0
if __name__ == "__main__":
    sys.exit(main())
