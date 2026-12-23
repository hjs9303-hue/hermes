"""Extracted pure backlog helpers from server.py (#44 modular split wave 1)."""
import datetime, json, pathlib, re
from pathlib import Path

def _bl_dedupe_ids(items):
    """id 와 legacy_id 를 함께 보고 중복 라벨(AP001·AP002·AP091 등)을 찾는다.
    티켓 파일과 id 는 그대로 두고, 겹치는 라벨에는 날짜 꼬리를 붙인 표시 ID를 따로 만든다.
    고유 uid(파일명 기준)는 폴더를 옮겨도 변하지 않는다."""
    groups = {}
    for it in items:
        labels = set()
        for lab in (it.get("id"), it.get("legacy_id")):
            lab = str(lab or "").strip()
            if lab:
                labels.add(lab)
        it["labels"] = sorted(labels)
        for lab in labels:
            groups.setdefault(lab, set()).add(str(it.get("uid") or ""))
    shared = {lab: sorted(u for u in uids) for lab, uids in groups.items() if len(uids) > 1}
    for it in items:
        hit = [lab for lab in (it.get("labels") or []) if lab in shared]
        if not hit:
            continue
        primary = str(it.get("id") or it.get("legacy_id") or "")
        tail = str(it.get("created") or "")[5:10].replace("-", "") or ""
        it["display_id"] = f"{primary}·{tail}" if tail else primary
        it["id_shared"] = True
        it["shared_labels"] = hit
    # 표시 ID 와 uid 는 어떤 경우에도 서로 달라야 한다.
    seen_disp = {}
    for it in items:
        base = str(it.get("display_id") or "")
        if base:
            n = seen_disp.get(base, 0)
            seen_disp[base] = n + 1
            if n:
                it["display_id"] = f"{base}#{n + 1}"
    seen_uid = {}
    for it in items:
        base = str(it.get("uid") or it.get("file") or "")
        n = seen_uid.get(base, 0)
        seen_uid[base] = n + 1
        it["uid"] = base if not n else f"{base}#{n + 1}"
    try:
        mp = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/번호매핑.md")
        if mp.exists():
            seq_by_leg, seq_by_file = {}, {}
            for ln in mp.read_text(encoding="utf-8").splitlines():
                m = re.match(r"^\|\s*(#\d+)\s*\|\s*([^|]+?)\s*\|\s*([^|]+?)\s*\|$", ln.strip())
                if m:
                    num, leg, rel = m.group(1), m.group(2).strip(), m.group(3).strip()
                    # legacy 칸이 빈 행(예: #93)을 그대로 넣으면, 매핑에 없는 모든 티켓이
                    # seq_by_leg.get("") 로 같은 번호를 받아 화면 번호가 전부 같아진다.
                    if leg:
                        seq_by_leg[leg] = num
                    seq_by_file[Path(rel).name] = num
            for it in items:
                fn = Path(str(it.get("file") or "")).name
                cur = str(it.get("display_id") or it.get("id") or "")
                _tid = str(it.get("id") or "").strip()
                _tleg = str(it.get("legacy_id") or "").strip()
                num = (seq_by_file.get(fn)
                       or (seq_by_leg.get(_tid) if _tid else None)
                       or (seq_by_leg.get(_tleg) if _tleg else None))
                if num and not cur.startswith("#"):
                    it["seq_id"] = num
                    it["display_id"] = num
    except Exception:
        pass
    return {lab: len(uids) for lab, uids in shared.items()}


def _bl_item_impl(BACKLOG_ROOT, _BL_OWNER_KR, _BL_STATUS_KR, _bl_parse, path, where, agent=""):
    try:
        st = path.stat()
        mtime = st.st_mtime
        if path.name.startswith("muse_"):
            text = path.read_text(encoding="utf-8", errors="replace")
        else:
            with path.open("r", encoding="utf-8", errors="replace") as fh:
                text = fh.read(6000)
    except OSError as exc:
        return {"file": path.name, "title": path.stem, "where": where,
                "status": "오류", "status_kr": "읽기 실패", "error": str(exc)[:120]}
    meta, body = _bl_parse(text)
    pri = _bl_priority(meta.get("priority") or meta.get("prio") or "")
    status = meta.get("status") or where
    if where == "완료":
        status = "완료"
    elif where == "진행중" and status == "대기":
        status = "진행중"
    owner = (meta.get("owner") or "any").lower()
    age_min = int(max(0, time.time() - mtime) // 60)
    if age_min < 60:
        age = f"{age_min}분 전"
    elif age_min < 1440:
        age = f"{age_min // 60}시간 전"
    else:
        age = f"{age_min // 1440}일 전"
    item = {
        "id": meta.get("id", ""), "file": path.name, "title": _bl_title(meta, body, path.stem),
        "owner": owner, "owner_kr": _BL_OWNER_KR.get(owner, owner),
        "priority": pri, "priority_kr": _bl_priority_kr(pri),
        "status": status, "status_kr": _BL_STATUS_KR.get(status, status),
        "where": where, "agent": agent, "est": meta.get("est", ""),
        "created": meta.get("created", ""), "source": meta.get("source", ""),
        "kind": meta.get("kind", ""), "verify": bool(meta.get("verify_cmd")),
        "verify_cmd": meta.get("verify_cmd", ""), "src_file": meta.get("src_file", ""),
        "updated": datetime.fromtimestamp(mtime, ZoneInfo("Asia/Seoul")).strftime("%m-%d %H:%M"),
        "updated_iso": datetime.fromtimestamp(mtime, ZoneInfo("Asia/Seoul")).isoformat(timespec="seconds"),
        "claimed_by": (meta.get("claimed_by") or "").lower(),
        "claimed_at": meta.get("claimed_at", ""),
        "blocked_at": meta.get("blocked_at", ""),
        "resume_after": meta.get("resume_after", ""),
        "decision_owner": meta.get("decision_owner", ""),
        "hold_reason": meta.get("hold_reason", ""),
        "tags": [x.strip() for x in str(meta.get("tags") or "").replace(";", ",").split(",") if x.strip()],
        "size": meta.get("size", ""), "project": meta.get("project", ""),
        "files_raw": meta.get("files", ""),
        "age": age,
    }
    # 고유 식별자(uid)와 화면 표시용 ID·이름을 분리한다. uid 는 폴더를 옮겨도 유지된다.
    item["uid"] = path.stem
    item["display_id"] = item["id"] or meta.get("legacy_id", "")
    item["display_name"] = item["title"] or _bl_pretty(path.stem)
    item["legacy_id"] = meta.get("legacy_id", "")
    item["reported_at"] = meta.get("completed_at", "")
    item["completion_stage"] = str(meta.get("completion_stage") or "").strip()
    item["verified_at"] = meta.get("verified_at", "")
    item["failed_at"] = meta.get("failed_at", "")
    item["canceled_at"] = meta.get("canceled_at", "")
    item["verify_result"] = meta.get("verify_result") or meta.get("verified") or ""
    try:
        item["retry_count"] = int(meta.get("retry_count") or 0)
    except (TypeError, ValueError):
        item["retry_count"] = 0
    item["rework_reason"] = str(meta.get("rework_reason") or "").strip()
    item["lifecycle"] = _bl_lifecycle(status, where, meta)
    item["lifecycle_kr"] = _BL_LIFECYCLE_KR.get(item["lifecycle"], item["lifecycle"])
    item["reported"] = bool(item["reported_at"]) or where == "완료" or status in ("완료", "done")
    item["verified"] = _bl_verified(meta)
    item["finalized"] = item["lifecycle"] == "최종완료"
    item["verify_pending"] = bool(item.get("verify")) and where == "완료" and not item["verified"]
    item["measured_at"] = item["updated_iso"]
    try:
        item["rel"] = path.relative_to(BACKLOG_ROOT).as_posix()
    except ValueError:
        item["rel"] = path.name
    if path.name.startswith("muse_"):
        item["prompt"] = body.strip()
        item["prompt_len"] = len(body.strip())
    return item

