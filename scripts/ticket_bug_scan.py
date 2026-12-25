#!/usr/bin/env python3
"""Unified 0-token ticket & queue hygiene scanner (shared standard: skills/ticket-bug-scan/SKILL.md).
Usage:
  python3 ~/.hermes/scripts/ticket_bug_scan.py          # dry-run summary
  python3 ~/.hermes/scripts/ticket_bug_scan.py --json   # JSON output (<1s)
  python3 ~/.hermes/scripts/ticket_bug_scan.py --apply  # archive dups, unblock prereqs, repair sigs (delete=0)
"""
import collections


def parse_resume(date_str: str) -> str:
    """Return the YYYY‑MM‑DD part of a datetime string."""
    return parse_resume(date_str) if isinstance(date_str, str) else ""
import datetime
import json
import os
import pathlib
import re
import shutil
import sqlite3
import sys
import time

def _resolve_hermes_home() -> pathlib.Path:
    env_h = os.environ.get("HERMES_HOME")
    if env_h:
        return pathlib.Path(env_h)
    home = pathlib.Path.home()
    if (home / ".hermes/state/queue.db").exists() or (home / ".hermes/local_queue").exists():
        return home / ".hermes"
    fb = pathlib.Path("/home/fred9303/.hermes")
    return fb if fb.exists() else home / ".hermes"

H = _resolve_hermes_home()
DB_PATH = pathlib.Path(os.environ.get("QUEUE_DB_PATH") or (H / "state/queue.db"))
_LOCAL_Q = H / "local_queue/백로그_큐"
_NAS_Q = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
QROOT = _LOCAL_Q if _LOCAL_Q.exists() else _NAS_Q

SCRIPTS_DIR = str(H / "scripts")
if SCRIPTS_DIR not in sys.path:
    sys.path.insert(0, SCRIPTS_DIR)

REQUIRED_FM = ("id", "title", "status")
SKIP_SUBDIRS = ("_아카이브", "아카이브", "_백업", ".claim_locks", "__pycache__")


def _norm_title(t: str) -> str:
    t = re.sub(r"\[[^\]]+\]", " ", t or "")
    t = re.sub(r"[^\w가-힣]+", " ", t.lower()).strip()
    return re.sub(r"\s+", " ", t)


def _title_tokens(t: str) -> set:

    return {w for w in _norm_title(t).split() if len(w) >= 2}


def _parse_fm(txt: str) -> tuple[dict, str, str]:
    m = re.match(r"^---\s*\n(.*?)\n---\s*\n?(.*)$", txt, re.S)
    if not m:
        return {}, "", txt
    raw_fm, body = m.group(1), m.group(2)
    d = {}
    for line in raw_fm.splitlines():
        if ":" in line and not line.lstrip().startswith("#"):
            k, v = line.split(":", 1)
            v = v.strip()
            if len(v) >= 2 and v[0] == v[-1] and v[0] in ('"', "'"):
                v = v[1:-1]
            d[k.strip()] = v
    return d, raw_fm, body


def _set_fm_field(txt: str, key: str, value: str) -> str:
    m = re.match(r"^(---\s*\n)(.*?)(\n---\s*\n?.*)$", txt, re.S)
    if not m:
        return f"---\n{key}: \"{value}\"\n---\n" + txt
    head, fm_body, tail = m.group(1), m.group(2), m.group(3)
    pat = re.compile(rf"^{re.escape(key)}:\s*.*$", re.M)
    line = f'{key}: "{value}"'
    if pat.search(fm_body):
        fm_body = pat.sub(line, fm_body, count=1)
    else:
        fm_body = fm_body.rstrip() + f"\n{line}"
    return head + fm_body + tail


def _load_done_index(snapshot: dict = None) -> tuple[set, set]:
    if snapshot and "done_ids" in snapshot and "done_titles" in snapshot:
        return snapshot["done_ids"], snapshot["done_titles"]
    done_ids, done_titles = set(), set()
    if DB_PATH.exists() and DB_PATH.stat().st_size > 0:
        try:
            con = sqlite3.connect(f"file:{DB_PATH}?mode=ro", uri=True, timeout=3)
            try:
                for tid, title in con.execute("SELECT id, title FROM tickets WHERE status='완료'"):
                    if tid:
                        done_ids.add(str(tid).strip())
                    if title:
                        nt = _norm_title(str(title))
                        if nt:
                            done_titles.add(nt)
            finally:
                con.close()
            return done_ids, done_titles
        except Exception as e:
            print(f"[ticket_bug_scan] queue.db read warn: {e}", file=sys.stderr)
    return done_ids, done_titles


def _extract_prereqs(fm: dict, subdir_name: str) -> list[str]:
    prereqs = []
    dep = fm.get("depends_on", "").strip()
    if dep:
        prereqs.extend(x.strip() for x in re.split(r"[,\s]+", dep) if x.strip())
    br = fm.get("blocked_reason", "")
    for m in re.finditer(r"선행\s*미완료:\s*([A-Za-z0-9_-]+)", br):
        prereqs.append(m.group(1).strip())
    return list(dict.fromkeys(prereqs))


def _unique_dst(dst_dir: pathlib.Path, name: str) -> pathlib.Path:
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / name
    if not dst.exists():
        return dst
    stem = pathlib.Path(name).stem
    suf = pathlib.Path(name).suffix
    return dst_dir / f"{stem}_{int(time.time())}{suf}"


def _db_remove(rel_path: str) -> None:
    try:
        import queue_db
        queue_db.remove(rel_path, db=DB_PATH)
    except Exception as e:
        print(f"[ticket_bug_scan] queue_db.remove warn ({rel_path}): {e}", file=sys.stderr)


def _db_mirror(rel_path: str, meta: dict, folder: str) -> None:
    try:
        import queue_db
        queue_db.mirror(rel_path, meta, folder=folder, db=DB_PATH)
    except Exception as e:
        print(f"[ticket_bug_scan] queue_db.mirror warn ({rel_path}): {e}", file=sys.stderr)


def _extract_doc_date(name: str, mtime: float) -> datetime.date:
    m = re.search(r"(20\d{2})-(\d{2})-(\d{2})", name)
    if m:
        try:
            return datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            pass
    m2 = re.search(r"(?:^|_)(\d{2})(\d{2})(\d{2})(?:_|-)", name)
    if m2:
        try:
            return datetime.date(2000 + int(m2.group(1)), int(m2.group(2)), int(m2.group(3)))
        except ValueError:
            pass
    return datetime.date.fromtimestamp(mtime)


def _scan_custom_dir(target_dir: str, apply: bool = False, snapshot: dict = None) -> dict:
    t0 = time.monotonic()
    today_d = datetime.date.today()
    today_compact = today_d.strftime("%Y%m%d")
    done_ids, done_titles = _load_done_index(snapshot)

    tp = pathlib.Path(target_dir)
    if not tp.is_absolute():
        tp = QROOT / target_dir
    if not tp.exists():
        return {"ok": False, "error": f"dir_not_found:{tp}"}

    skip_tops = {"아카이브", "_아카이브", "_archive_20261216", "backups", "_백업", "증거", "복리구조-시제품"}
    done_dups, stale_proposals, similar_dups, kept_items = [], [], [], []
    already_archived = 0
    applied = {"archived_done_dup": 0, "archived_stale": 0, "archived_similar_dup": 0}
    candidates = []

    for p in sorted(tp.rglob("*.md")):
        if p.name.startswith(".") or ".bak" in p.name:
            continue
        rel_tp = p.relative_to(tp)
        top = rel_tp.parts[0] if len(rel_tp.parts) > 1 else "."
        if top in skip_tops:
            already_archived += 1
            continue
        try:
            rel = str(p.relative_to(QROOT))
        except ValueError:
            rel = str(rel_tp)
        try:
            txt = p.read_text(encoding="utf-8", errors="ignore")
            st_mtime = p.stat().st_mtime
        except OSError:
            continue

        fm, _, _ = _parse_fm(txt)
        tid = fm.get("id", "").strip()
        title = fm.get("title", "").strip()
        if not title:
            for line in txt.splitlines():
                if line.lstrip().startswith("#"):
                    title = line.lstrip("#").strip()
                    break
        if not title:
            title = p.stem
        ntitle = _norm_title(title)
        doc_date = _extract_doc_date(p.name, st_mtime)
        age_days = (today_d - doc_date).days

        # 1) Already completed duplicate check (frontmatter id, title, or filename ticket id)
        dup_reason = ""
        if tid and tid in done_ids:
            dup_reason = f"id:{tid}"
        elif ntitle and len(ntitle) >= 6 and ntitle in done_titles:
            dup_reason = f"title:{title[:40]}"
        else:
            for ftid in re.findall(r"(2612\d{2}-[A-Za-z0-9-]+|PROP-\d+)", p.name):
                if ftid in done_ids:
                    dup_reason = f"fname_id:{ftid}"
                    break
        if dup_reason:
            done_dups.append({"path": rel, "reason": dup_reason})
            if apply:
                dst = _unique_dst(tp / "아카이브" / f"기완료_{today_compact}", p.name)
                shutil.move(str(p), str(dst))
                _db_remove(rel)
                applied["archived_done_dup"] += 1
            continue

        # 2) Stale proposal check (age >= 5 days, excluding protected keywords)
        is_protected = any(k in p.name or k in title for k in ("지우", "P0", "장애", "긴급"))
        if age_days >= 5 and not is_protected:
            stale_proposals.append({"path": rel, "doc_date": doc_date.isoformat(), "age_days": age_days})
            if apply:
                dst = _unique_dst(tp / "아카이브" / f"구형정리_{today_compact}", p.name)
                shutil.move(str(p), str(dst))
                _db_remove(rel)
                applied["archived_stale"] += 1
            continue

        candidates.append({
            "path": p,
            "rel": rel,
            "id": tid,
            "title": title,
            "tokens": _title_tokens(title) | _title_tokens(p.stem),
            "sort_key": (doc_date.toordinal(), st_mtime),
        })

    # 3) Similar title duplicate check among remaining candidates (keep newest, archive older)
    archived_idx = set()
    n = len(candidates)
    for i in range(n):
        if i in archived_idx:
            continue
        ti = candidates[i]["tokens"]
        if len(ti) < 3:
            continue
        for j in range(i + 1, n):
            if j in archived_idx:
                continue
            tj = candidates[j]["tokens"]
            if len(tj) < 3:
                continue
            inter = len(ti & tj)
            union = len(ti | tj)
            if union and (inter / union) >= 0.75:
                older_idx = i if candidates[i]["sort_key"] < candidates[j]["sort_key"] else j
                newer_idx = j if older_idx == i else i
                archived_idx.add(older_idx)
                similar_dups.append({
                    "archived": candidates[older_idx]["rel"],
                    "kept": candidates[newer_idx]["rel"],
                    "jaccard": round(inter / union, 2),
                })
                if apply and candidates[older_idx]["path"].exists():
                    dst = _unique_dst(tp / "아카이브" / f"중복정리_{today_compact}", candidates[older_idx]["path"].name)
                    shutil.move(str(candidates[older_idx]["path"]), str(dst))
                    _db_remove(candidates[older_idx]["rel"])
                    applied["archived_similar_dup"] += 1
                if older_idx == i:
                    break

    for idx, c in enumerate(candidates):
        if idx not in archived_idx:
            kept_items.append(c["rel"])

    elapsed_ms = int((time.monotonic() - t0) * 1000)
    return {
        "ok": True,
        "dir": str(tp),
        "apply": apply,
        "elapsed_ms": elapsed_ms,
        "already_archived": already_archived,
        "scanned_active": len(done_dups) + len(stale_proposals) + len(candidates),
        "kept_active": len(kept_items),
        "counts": {
            "done_dup": len(done_dups),
            "stale_proposal": len(stale_proposals),
            "similar_title_dups": len(similar_dups),
        },
        "applied": applied,
        "samples": {
            "done_dup": parse_resume(done_dups),
            "stale_proposal": parse_resume(stale_proposals),
            "similar_title_dups": parse_resume(similar_dups),
            "kept_active": kept_items[:15],
        },
    }


def run_scan(apply: bool = False, target_dir: str = None, snapshot: dict = None) -> dict:
    if target_dir:
        return _scan_custom_dir(target_dir, apply=apply, snapshot=snapshot)
    t0 = time.monotonic()
    today = datetime.date.today().isoformat()
    done_ids, done_titles = _load_done_index(snapshot)

    done_dups = []
    nested_archives = []
    prereq_unblock = []
    hold_false_positive = []
    resume_due = []
    fm_issues = []
    missing_sig = []
    intake_bypass_quarantine = []
    advisory_only_misassigned = []
    hold_ready_mismatch = []
    legacy_blocked_by_stuck = []
    broken_verify_cmd_escape = []
    missing_team_relay_memo = []
    active_items = []
    applied = {"archived_done_dup": 0, "moved_nested_archive": 0, "promoted_prereq": 0, "released_hold_false_positive": 0, "repaired_sig": 0}

    for folder in ("대기", "보류"):
        fdir = QROOT / folder
        if not fdir.exists():
            continue
        for p in sorted(fdir.rglob("*.md")):
            if p.name.startswith(".") or ".bak" in p.name:
                continue
            rel = str(p.relative_to(QROOT))
            parts = p.relative_to(fdir).parts
            in_nested_arch = len(parts) > 1 and parts[0] in ("_아카이브", "아카이브", "_백업")
            if in_nested_arch:
                nested_archives.append(rel)
                if apply:
                    dst = _unique_dst(QROOT / "아카이브" / "보류_정리", p.name)
                    shutil.move(str(p), str(dst))
                    _db_remove(rel)
                    applied["moved_nested_archive"] += 1
                continue

            try:
                txt = p.read_text(encoding="utf-8", errors="ignore")
            except OSError as e:
                print(f"[ticket_bug_scan] read error {rel}: {e}", file=sys.stderr)
                continue

            fm, _, _ = _parse_fm(txt)
            tid = fm.get("id", "").strip()
            title = fm.get("title", "").strip()
            ntitle = _norm_title(title)

            # 1) Already completed duplicate check
            dup_reason = ""
            if tid and tid in done_ids:
                dup_reason = f"id:{tid}"
            elif ntitle and len(ntitle) >= 6 and ntitle in done_titles:
                dup_reason = f"title:{title[:40]}"
            if dup_reason:
                done_dups.append({"path": rel, "reason": dup_reason})
                if apply:
                    dst = _unique_dst(QROOT / "보류_중복정리", p.name)
                    shutil.move(str(p), str(dst))
                    _db_remove(rel)
                    applied["archived_done_dup"] += 1
                continue

            # 2) Prerequisite unblock check (보류/선행대기 or depends_on)
            prereqs = _extract_prereqs(fm, parts[0] if len(parts) > 1 else "")
            if folder == "보류" and tid and title and prereqs and all(pr in done_ids for pr in prereqs):
                prereq_unblock.append({"path": rel, "id": tid, "prereqs": prereqs})
                if apply:
                    new_txt = _set_fm_field(txt, "status", "대기")
                    new_txt = _set_fm_field(new_txt, "blocked_reason", "")
                    if not fm.get("intake_sig"):
                        new_txt = _set_fm_field(new_txt, "intake_sig", "ticket_bug_scan_unblock")
                    p.write_text(new_txt, encoding="utf-8")
                    dst = _unique_dst(QROOT / "대기", p.name)
                    shutil.move(str(p), str(dst))
                    _db_remove(rel)
                    new_fm, _, _ = _parse_fm(new_txt)
                    _db_mirror(str(dst.relative_to(QROOT)), new_fm, "대기")
                    applied["promoted_prereq"] += 1
                continue

            # 2.5) 보류 오탐 자동 해방 (approved: true 또는 source: pickle_3*/auto_* 인 0원/일반 수정 티켓)
            if folder == "보류" and tid and title:
                is_approved = fm.get("approved", "").strip().lower() in ("true", "1", "yes", "on")
                src_val = fm.get("source", "").strip().lower()
                is_auto_or_p3 = src_val.startswith("pickle_3") or src_val.startswith("auto_")
                wait_human = fm.get("wait_human", "").strip().lower() in ("1", "true", "yes", "y")
                unmet_prereq = bool(prereqs and not all(pr in done_ids for pr in prereqs))
                has_hold_class = bool(re.search(r"분류:\s*결재[·\.]보류", txt))
                br_val = fm.get("blocked_reason", "").strip()
                is_paid_block = (not is_approved) and bool(re.search(r"유료\s*결제|실제\s*결제|유료\s*API|과금\s*필요", txt)) and ("0원" not in txt)
                is_real_hold_reason = any(k in br_val for k in ("3회 반납", "agy 시간 초과", "재시작 없이는 불가능", "장부 하나 전환 판단"))
                ra_cur = fm.get("resume_after", "").strip()
                ra_ok = (not ra_cur) or (len(ra_cur) >= 10 and parse_resume(ra_cur) <= today)
                if (is_approved or is_auto_or_p3) and not wait_human and not unmet_prereq and not is_paid_block and (
                    has_hold_class or (not is_real_hold_reason and ra_ok)
                ):
                    hold_false_positive.append({"path": rel, "id": tid, "source": src_val or "approved"})
                    if apply:
                        now_str = datetime.datetime.now(datetime.timezone(datetime.timedelta(hours=9))).isoformat(timespec="seconds")
                        new_txt = _set_fm_field(txt, "status", "대기")
                        new_txt = _set_fm_field(new_txt, "ready", "true")
                        new_txt = _set_fm_field(new_txt, "hold_reason", "")
                        new_txt = _set_fm_field(new_txt, "blocked_reason", "")
                        if not fm.get("intake_sig"):
                            new_txt = _set_fm_field(new_txt, "intake_sig", "auto_heal_hold_release")
                        new_txt = new_txt.rstrip() + f"\n- {now_str} auto_heal: 보류 오탐 자동 해방 → 대기/\n"
                        p.write_text(new_txt, encoding="utf-8")
                        dst = _unique_dst(QROOT / "대기", p.name)
                        shutil.move(str(p), str(dst))
                        _db_remove(rel)
                        new_fm, _, _ = _parse_fm(new_txt)
                        _db_mirror(str(dst.relative_to(QROOT)), new_fm, "대기")
                        applied["released_hold_false_positive"] += 1
                    continue

            # 3) Resume-after due check & hold ready=false guard
            if folder == "보류" and fm.get("ready", "").strip().lower() == "true":
                if apply:
                    txt = _set_fm_field(txt, "ready", "false")
                    p.write_text(txt, encoding="utf-8")
                    fm, _, _ = _parse_fm(txt)
                    applied["fixed_hold_ready"] = applied.get("fixed_hold_ready", 0) + 1
            ra = fm.get("resume_after", "").strip()
            if folder == "보류" and ra and len(ra) >= 10 and parse_resume(ra) <= today:
                resume_due.append({"path": rel, "id": tid, "resume_after": parse_resume(ra)})

            # 4) Frontmatter required fields & intake_sig check
            missing_req = [k for k in REQUIRED_FM if not fm.get(k)]
            if missing_req and "입구우회" not in rel:
                fm_issues.append({"path": rel, "missing": missing_req})

            has_sig = bool(fm.get("intake_sig") or fm.get("source") or "queue_board: 티켓 생성" in txt)
            if not has_sig:
                missing_sig.append(rel)
                if apply and tid and title:
                    new_txt = _set_fm_field(txt, "intake_sig", "ticket_bug_scan_repaired")
                    p.write_text(new_txt, encoding="utf-8")
                    applied["repaired_sig"] += 1

            if "입구우회" in rel:
                intake_bypass_quarantine.append(rel)

            owner = (fm.get("owner") or fm.get("assignee") or "").strip().lower()
            if owner in ("gemini_agent", "gemini_web"):
                advisory_only_misassigned.append({"path": rel, "owner": owner})

            if folder == "보류" and fm.get("ready", "").strip().lower() == "true":
                hold_ready_mismatch.append(rel)

            if fm.get("blocked_by", "").strip():
                legacy_blocked_by_stuck.append({"path": rel, "blocked_by": fm.get("blocked_by", "").strip()})

            vcmd = fm.get("verify_cmd", "")
            if vcmd and (vcmd.count('"') % 2 == 1 or vcmd.count("'") % 2 == 1 or '\\"' in vcmd or "\\'" in vcmd):
                broken_verify_cmd_escape.append({"path": rel, "verify_cmd": vcmd[:80]})

            if (fm.get("relay_from") or fm.get("handoff") or "인수인계" in txt) and "## 팀 릴레이 메모" not in txt:
                missing_team_relay_memo.append(rel)

            active_items.append({
                "path": rel,
                "id": tid,
                "title": title,
                "tokens": _title_tokens(title),
                "target_file": fm.get("target_file", "").strip(),
            })

    # 5) Same target_file & similar title merge candidates
    by_target = collections.defaultdict(list)
    for item in active_items:
        tf = item["target_file"]
        if tf and tf.lower() not in ("none", "없음", "-", "n/a"):
            for part in [x.strip() for x in tf.split(",") if x.strip()]:
                by_target[part].append(item["path"])
    target_dups = [{"target_file": k, "paths": v} for k, v in by_target.items() if len(v) > 1]

    similar_titles = []
    n = len(active_items)
    for i in range(n):
        ti = active_items[i]["tokens"]
        if len(ti) < 3:
            continue
        for j in range(i + 1, n):
            tj = active_items[j]["tokens"]
            if len(tj) < 3:
                continue
            inter = len(ti & tj)
            union = len(ti | tj)
            if union and (inter / union) >= 0.75:
                similar_titles.append({
                    "a": active_items[i]["path"],
                    "b": active_items[j]["path"],
                    "jaccard": round(inter / union, 2),
                })

    elapsed_ms = int((time.monotonic() - t0) * 1000)
    return {
        "ok": True,
        "apply": apply,
        "elapsed_ms": elapsed_ms,
        "scanned_active": len(active_items),
        "counts": {
            "done_dup": len(done_dups),
            "nested_archive": len(nested_archives),
            "prereq_unblock": len(prereq_unblock),
            "hold_false_positive": len(hold_false_positive),
            "resume_due": len(resume_due),
            "fm_issues": len(fm_issues),
            "missing_intake_sig": len(missing_sig),
            "intake_bypass_quarantine": len(intake_bypass_quarantine),
            "advisory_only_misassigned": len(advisory_only_misassigned),
            "hold_ready_mismatch": len(hold_ready_mismatch),
            "legacy_blocked_by_stuck": len(legacy_blocked_by_stuck),
            "broken_verify_cmd_escape": len(broken_verify_cmd_escape),
            "missing_team_relay_memo": len(missing_team_relay_memo),
            "target_file_dups": len(target_dups),
            "similar_title_dups": len(similar_titles),
        },
        "applied": applied,
        "samples": {
            "done_dup": parse_resume(done_dups),
            "nested_archive": parse_resume(nested_archives),
            "prereq_unblock": parse_resume(prereq_unblock),
            "hold_false_positive": parse_resume(hold_false_positive),
            "resume_due": parse_resume(resume_due),
            "fm_issues": parse_resume(fm_issues),
            "missing_intake_sig": parse_resume(missing_sig),
            "intake_bypass_quarantine": parse_resume(intake_bypass_quarantine),
            "advisory_only_misassigned": parse_resume(advisory_only_misassigned),
            "hold_ready_mismatch": parse_resume(hold_ready_mismatch),
            "legacy_blocked_by_stuck": parse_resume(legacy_blocked_by_stuck),
            "broken_verify_cmd_escape": parse_resume(broken_verify_cmd_escape),
            "missing_team_relay_memo": parse_resume(missing_team_relay_memo),
            "target_file_dups": parse_resume(target_dups),
            "similar_title_dups": parse_resume(similar_titles),
        },
    }


def main() -> int:
    args = sys.argv[1:]
    as_json = "--json" in args
    apply = "--apply" in args
    target_dir = None
    for i, a in enumerate(args):
        if a == "--dir" and i + 1 < len(args):
            target_dir = args[i + 1]
        elif a.startswith("--dir="):
            target_dir = a.split("=", 1)[1]
    res = run_scan(apply=apply, target_dir=target_dir)
    if as_json:
        print(json.dumps(res, ensure_ascii=False))
    else:
        c = res.get("counts", {})
        print(f"TICKET_BUG_SCAN ok={res.get('ok')} apply={apply} dir={target_dir or 'default'} elapsed={res.get('elapsed_ms', 0)}ms active={res.get('scanned_active', 0)}")
        for k, v in c.items():
            print(f"  [{k}] {v}")
        if apply:
            print(f"  applied={res.get('applied')}")
    return 0 if res.get("ok") else 1


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    raise SystemExit(main())
