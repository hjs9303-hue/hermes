#!/usr/bin/env python3
"""dep_unlock — ready/보류 해제 트리거 (무토큰, 2026-12-21 갈래B 수리).

하는 일 (폴더가 정본):
1) 대기 ready=false 중 선행(depends_on·사유 속 번호)이 완료/취소됐고
   재개일이 지난 건 → ready=true, 낡은 차단 칸 정리.
2) 대기 ready=true 인데 실제 차단(결정·사람답·선행 미완·재개일 전·
   부모 총괄 사유)이 남아 있는 건 → ready=false 로 바로잡음(거짓 ready 제거).
   단 대기상한_자동·파일잠금 같은 낡은 표시는 지우고 ready 유지.
3) 보류 중 선행 완료/대기상한 만료이고 사람 결정이 아닌 건 →
   대기 상한(45) 여유만큼 prio 순으로 대기로 승격(ready=true).
JSON 형식 depends_on(["261220-PAIN1"])도 읽는다. 삭제 없음, 백업 후 수정.
사용법: dep_unlock.py [--dry-run]
"""
import datetime, json, pathlib, re, shutil, sys

ROOT = pathlib.Path.home() / ".hermes/local_queue/백로그_큐"
if not ROOT.exists():
    ROOT = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
BAK = ROOT / "_티켓백업" / "dep_unlock"
WAIT_CAP = 45
HUMAN_HINTS = ("지우님 결정", "지우님 승인", "총괄팀 결정", "승인이 필요",
               "결정이 필요", "사람 승인", "부모 총괄", "부모 우산",
               "선점 금지", "실행 금지", "통합됨", "따로 처리하지 말")
TID_RE = re.compile(r"\d{6}-[A-Za-z0-9]+(?:-[A-Za-z0-9]+)?")


def meta(p):
    try:
        t = p.read_text(encoding="utf-8", errors="ignore")[:8000]
    except OSError:
        return {}
    m, pos = {}, 0
    for _ in range(4):
        if not t[pos:].startswith("---"):
            break
        end = t.find("\n---", pos + 3)
        block = t[pos + 3:end] if end > 0 else t[pos + 3:]
        for line in block.splitlines():
            mm = re.match(r'^([A-Za-z_][\w-]*)\s*:\s*"?([^"\n]*)"?\s*$', line)
            if mm and mm.group(1) not in m:
                m[mm.group(1)] = mm.group(2).strip()
        if end < 0:
            break
        pos = end + 4
        while pos < len(t) and t[pos] in "\r\n":
            pos += 1
    return m


def dep_ids(raw):
    return [x for x in TID_RE.findall(str(raw or ""))
            if x.lower() not in ("none", "null")]


def is_ticket(p):
    return p.is_file() and p.suffix == ".md" and ".bak" not in p.name \
        and not p.name.startswith(".")


def folder_files(folder):
    d = ROOT / folder
    if not d.exists():
        return []
    if folder == "진행중":
        return sorted(p for sub in d.iterdir()
                      if sub.is_dir() and not sub.name.startswith("_")
                      for p in sub.glob("*.md") if is_ticket(p))
    if folder == "완료":
        return sorted(p for p in d.rglob("*.md") if is_ticket(p))
    return sorted(p for p in d.glob("*.md") if is_ticket(p))


def build_index():
    index = {}
    for folder in ("대기", "진행중", "보류", "제안함", "완료", "취소"):
        for p in folder_files(folder):
            tid = meta(p).get("id", "")
            if tid:
                index.setdefault(tid.upper(), set()).add(folder)
    return index


def deps_of(m):
    deps = dep_ids(m.get("depends_on")) + dep_ids(m.get("waiting_for"))
    mentioned = dep_ids(m.get("blocked_reason")) + dep_ids(m.get("hold_reason"))
    own = str(m.get("id") or "").upper()
    return [d for d in dict.fromkeys(deps + mentioned) if d.upper() != own]


def deps_done(m, index):
    """(선행 있음, 전부 완료/취소인가, 미완 목록)"""
    deps = deps_of(m)
    unmet = [d for d in deps
             if not (index.get(d.upper(), set()) & {"완료", "취소"})]
    return bool(deps), not unmet, unmet


def resume_passed(m, now):
    raw = str(m.get("resume_after") or "").strip()
    if not raw:
        return True
    s = raw.replace(" ", "T", 1) if re.match(r"^\d{4}-\d{2}-\d{2} \d", raw) else raw
    try:
        dt = datetime.datetime.fromisoformat(s.replace("Z", "+00:00"))
    except ValueError:
        return raw[:10] <= now.date().isoformat()
    if dt.tzinfo is not None:
        dt = dt.astimezone().replace(tzinfo=None)
    if len(raw) <= 10:
        return dt.date() <= now.date()
    return dt <= now


def truthy(v):
    return str(v or "").strip().lower() in ("1", "true", "yes", "y")


def human_blocked(m):
    if truthy(m.get("wait_human")) or str(m.get("decision_owner") or "").strip():
        return True
    reason = " ".join(str(m.get(k) or "") for k in
                      ("blocked_reason", "hold_reason", "gate_reason"))
    return any(h in reason for h in HUMAN_HINTS)


def stale_reason(v):
    v = str(v or "").strip()
    return (not v or v.startswith("대기상한_자동") or v.startswith("자동 격리")
            or v.startswith("동일 파일 충돌") or v.startswith("파일 잠금")
            or v.startswith("부하 비정상") or v.lower().startswith("approved"))


def set_fm(t, key, val):
    line = f'{key}: "{val}"'
    if re.search(rf"(?m)^{key}:.*$", t):
        return re.sub(rf"(?m)^{key}:.*$", line, t, count=1)
    if t.startswith("---\n"):
        return t.replace("---\n", "---\n" + line + "\n", 1)
    return line + "\n" + t


def backup(p, stamp):
    d = BAK / stamp
    d.mkdir(parents=True, exist_ok=True)
    dst = d / p.name
    if dst.exists():
        dst = d / (p.stem + "." + datetime.datetime.now().strftime("%H%M%S") + p.suffix)
    shutil.copy2(p, dst)


def clear_blockers(t, m):
    for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold",
              "blocked_by", "claimed_by", "claimed_at", "resume_after"):
        if str(m.get(k) or "").strip():
            t = set_fm(t, k, "")
    return t


def main():
    dry = "--dry-run" in sys.argv[1:]
    now = datetime.datetime.now()
    stamp = now.strftime("%Y%m%d")
    index = build_index()
    unlocked, demoted, promoted, kept = [], [], [], []

    # 1·2) 대기 ready 정합
    for p in folder_files("대기"):
        m = meta(p)
        if not m.get("id"):
            continue
        ready = str(m.get("ready") or "").strip().lower()
        has_deps, done, unmet = deps_done(m, index)
        passed = resume_passed(m, now)
        blockers = [k for k in ("blocked_reason", "hold_reason", "gate_reason",
                                "hq_hold", "blocked_by")
                    if str(m.get(k) or "").strip() and not stale_reason(m.get(k))]
        stale = [k for k in ("blocked_reason", "hold_reason", "gate_reason",
                             "hq_hold")
                 if str(m.get(k) or "").strip() and stale_reason(m.get(k))]
        if ready == "false":
            auto = stale and not blockers
            if (passed and not human_blocked(m) and not blockers
                    and ((has_deps and done) or auto)):
                unlocked.append(m["id"])
                if not dry:
                    backup(p, stamp)
                    t = clear_blockers(p.read_text(encoding="utf-8", errors="ignore"), m)
                    t = set_fm(t, "ready", "true")
                    t = set_fm(t, "status", "대기")
                    t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 선행 완료/낡은 차단 "
                          f"확인해 ready 해제 (deps={deps_of(m)})\n")
                    p.write_text(t, encoding="utf-8")
            continue
        if ready == "true":
            real_block = bool(blockers) or human_blocked(m) or not passed \
                or (has_deps and not done)
            if real_block:
                demoted.append(m["id"])
                if not dry:
                    backup(p, stamp)
                    t = p.read_text(encoding="utf-8", errors="ignore")
                    t = set_fm(t, "ready", "false")
                    t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 차단 사유 잔존이라 "
                          f"ready=false 로 바로잡음 (blockers={blockers} "
                          f"unmet={unmet} resume_passed={passed})\n")
                    p.write_text(t, encoding="utf-8")
            elif stale:
                if not dry:
                    backup(p, stamp)
                    t = clear_blockers(p.read_text(encoding="utf-8", errors="ignore"), m)
                    t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 낡은 차단 표시 "
                          f"정리 {stale} (ready 유지)\n")
                    p.write_text(t, encoding="utf-8")
                unlocked.append(m["id"] + "(표시정리)")

    # 3) 보류 승격 (대기 상한 여유만큼)
    wait_n = len(folder_files("대기"))
    cands = []
    for p in folder_files("보류"):
        m = meta(p)
        if not m.get("id") or human_blocked(m) or not resume_passed(m, now):
            continue
        has_deps, done, _ = deps_done(m, index)
        reasons = " ".join(str(m.get(k) or "") for k in
                           ("blocked_reason", "hold_reason"))
        auto = "대기상한_자동" in reasons or "자동 격리" in reasons
        if (has_deps and done) or auto:
            try:
                prio = int(float(str(m.get("priority") or m.get("prio") or 9)))
            except ValueError:
                prio = 9
            cands.append((prio, p.stat().st_mtime, p, m))
    cands.sort(key=lambda x: (x[0], x[1]))
    for prio, _mt, p, m in cands:
        if wait_n >= WAIT_CAP:
            kept.append(m["id"])
            continue
        dst = ROOT / "대기" / p.name
        if dst.exists():
            kept.append(m["id"])
            continue
        promoted.append(m["id"])
        wait_n += 1
        if dry:
            continue
        backup(p, stamp)
        t = clear_blockers(p.read_text(encoding="utf-8", errors="ignore"), m)
        t = set_fm(t, "status", "대기")
        t = set_fm(t, "ready", "true")
        t += (f"\n- {now:%Y-%m-%d %H:%M} dep_unlock: 선행 완료/기한 경과로 "
              f"보류→대기 승격 (deps={deps_of(m)})\n")
        tmp = ROOT / "대기" / (".dep_unlock_" + p.name)
        tmp.write_text(t, encoding="utf-8")
        tmp.rename(dst)
        p.unlink()

    print(json.dumps({"unlocked": unlocked, "demoted_ready_false": demoted,
                      "promoted_from_hold": promoted,
                      "promotable_kept_cap": kept,
                      "count": len(unlocked) + len(promoted), "dry_run": dry},
                     ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
