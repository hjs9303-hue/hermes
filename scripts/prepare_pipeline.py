#!/usr/bin/env python3
"""선작업 준비 파이프라인 (261214-24 한 조각).

대기 티켓을 우선순위 높은 것, 오래된 것 순으로 하루 상한까지 골라
  1) 게이트: 지목 파일 존재, 날짜 자리표시자, 같은 제목 중복을 기계로 검사
  2) 사실 카드: scout_fact_card.py 결과를 본문에 붙임(없을 때만)
  3) 준비: 손대는 순서 세 줄, 확인 방법, 실패 모양, 위험을 붙임
  4) 표시: 머리말에 ready 참/거짓, 준비한 때, 게이트 사유를 적음
까지 한 줄기로 한다. 코드는 고치지 않고, 티켓을 대기에서 빼지도 않는다.
게이트에서 떨어진 티켓을 자동으로 빼는 것과 ready 아닌 티켓을 못 집게
막는 것은 큐 전체가 멈출 수 있어 총괄팀 결정 뒤로 남겼다.

사용:
  python3 prepare_pipeline.py            # 하루 상한 안에서 실제 준비
  python3 prepare_pipeline.py --dry-run  # 쓰지 않고 판정만 출력
  python3 prepare_pipeline.py --status   # 측정값 출력
환경변수: PREPARE_DAILY_CAP (기본 10)
"""
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
import argparse
import datetime
import json
import os
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import scout_fact_card  # noqa: E402
import research_db  # noqa: E402

QUEUE = pathlib.Path("/home/fred9303/.hermes/local_queue/백로그_큐")
STATE = pathlib.Path.home() / ".hermes" / "state" / "prepare_pipeline.json"


def parse_meta(text):
    meta = {}
    if text.startswith("---"):
        head = text.split("---", 2)[1] if text.count("---") >= 2 else ""
        for line in head.splitlines():
            m = re.match(r"^([A-Za-z_][\w-]*):\s*\"?([^\"]*)\"?\s*$", line)
            if m:
                meta[m.group(1)] = m.group(2).strip()
    return meta


def norm_title(meta, path):
    t = meta.get("title") or path.stem
    t = re.sub(r"^auto_[\w-]+?_", "", t)
    return re.sub(r"[^0-9A-Za-z가-힣]+", "", t).lower()


def load_state(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"days": {}, "prepared": {}, "gate_fail": {}}


def save_state(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(state, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)


def gate(root, path, meta, text):
    """(통과 여부, 사유, 사실 카드 결과)"""
    card = scout_fact_card.build(str(path))
    if not card.get("ok"):
        return False, "사실 카드를 만들지 못했습니다", card
    # 261215-188 4단계: 선작업에서 새로 확인한 것도 저장소에 기록한다.
    # 그래야 다음 티켓이 같은 대상을 다시 조사하지 않고 인용만 한다.
    try:
        research_db.record_from_card(card, agent="scout")
    except Exception:
        pass
    # 261215-194: 선작업 길의 조회 숫자(대상마다 조회 먼저)
    try:
        _con = research_db.connect()
        research_db.lookup_for_text(_con, "prework", (card.get("card") or ""),
                                    ticket_id=meta.get("id"))
        _con.close()
    except Exception:
        pass
    want = norm_title(meta, path)
    for sub in ("대기", "진행중"):
        d = root / sub
        if not d.is_dir():
            continue
        for other in d.rglob("*.md"):
            if other == path or ".bak" in other.name:
                continue
            om = parse_meta(other.read_text(encoding="utf-8", errors="ignore")[:2000])
            if want and norm_title(om, other) == want:
                # 먼저 생긴 쪽이 원본이다. 뒤에 생긴 중복만 떨어뜨린다.
                mine = (meta.get("created") or "9999", path.name)
                theirs = (om.get("created") or "9999", other.name)
                if sub == "진행중" or theirs < mine:
                    return False, f"같은 제목 티켓이 이미 있습니다: {sub}/{other.name}", card
    card_text = card.get("card", "")
    exists = card_text.count(" 있음 ·")
    if card.get("unresolved"):
        return False, "날짜 자리표시자가 있어 실제 파일을 정할 수 없습니다: " + ", ".join(card["unresolved"][:3]), card
    if "특정 파일을 지목하지 않았습니다" in card_text:
        return False, "지목한 파일이 없어 고칠 대상을 사람이 정해야 합니다", card
    if card.get("missing") and exists == 0:
        return False, "지목한 파일이 모두 없습니다: " + ", ".join(card["missing"][:3]), card
    if card.get("missing"):
        return True, "일부 지목 파일 없음(있는 파일로 착수 가능): " + ", ".join(card["missing"][:3]), card
    return True, "지목 파일 모두 있음", card


def prepare_section(meta, card):
    files = re.findall(r"- `([^`]+)` 있음", card.get("card", ""))
    first = files[0] if files else "사실 카드에 적힌 파일"
    lines = [
        "## 선작업 준비 (기계 정리 · 코드 안 고침)",
        "손대는 순서:",
        f"1. `{first}` 와 사실 카드의 확인한 것을 먼저 연다.",
        "2. 본문 할 일을 적힌 순서대로 하되, 같은 파일을 다른 사람이 고치고 있으면 겹침부터 확인한다.",
        "3. 고치기 전 백업을 만들고, 바꾼 뒤 확인 방법을 실제로 돌려 증거를 남긴다.",
        "- 확인 방법: 본문에 적힌 확인을 그대로 실행하고, 없으면 문법 검사와 대상 화면·명령 응답을 확인한다.",
        "- 실패 모양: 사실 카드에 없는 파일을 지목하거나, 증거 없이 완료로 닫거나, 겹치는 파일을 동시에 고치는 것.",
        "- 위험: 머리말 표시와 본문이 어긋날 수 있으니, 집은 뒤 대상 파일이 지금도 있는지 다시 본다.",
        "",
    ]
    lines.extend(store_hints(card))
    return "\n".join(lines)


def store_hints(card):
    """261215-188 4단계: 선작업 본문에 조사 기록 저장소 상태를 붙인다.

    - 이미 확인 기록이 있는 대상은 그 기록을 그대로 인용해 다시 조사하지 않게 한다.
    - 기록이 없으면 '조사 요청'으로 남긴다.
    - 없는 파일을 지목한 티켓이면 그 경고를 맨 앞에 적어, 없는 대상을 다시
      조사하는 일을 막는다.
    """
    out = []
    card_text = card.get("card", "")
    files = card.get("files") or []
    missing = card.get("missing") or []
    cited = [f for f in files if f.get("cited")]
    if missing:
        out.append("- ⚠ 저장소 경고: 아래 경로는 저장소에 없습니다 — 다시 조사하지 말고 대상을 다시 정하세요: "
                   + ", ".join(f"`{m}`" for m in missing[:3]))
    if cited:
        out.append("- 저장소에 이미 있는 확인 기록(다시 조사 안 함):")
        for f in cited:
            out.append(f"  - `{f['target']}` · {f.get('cited_claim')} · {f.get('cited_ts')} · 티켓 {f.get('cited_ticket')}")
    fresh = [f for f in files if f.get("exists") and not f.get("cited")]
    if fresh:
        out.append("- 저장소에 기록 없음 → 이번에 새로 확인해 기록한 대상: "
                   + ", ".join(f"`{f['target']}`" for f in fresh[:5]))
    return out


def apply_ready(text, ready, reason, stamp, card, meta):
    out = text
    if out.startswith("---") and out.count("---") >= 2:
        head, rest = out.split("---", 2)[1], out.split("---", 2)[2]
        head = re.sub(r"(?m)^(ready|prepared_at|gate_reason):.*\n", "", head)
        head = head.rstrip("\n") + (
            f"\nready: {'true' if ready else 'false'}"
            f"\nprepared_at: \"{stamp}\""
            # 261217-06: ready 가 참이면 gate_reason 을 비운다. 통과 문구를 남기면
            # queue_board 쪽이 '게이트 미해제'로 읽어 대기 티켓이 영영 안 잡힌다.
            f"\ngate_reason: \"{'' if ready else reason}\"\n"
        )
        out = "---" + head + "---" + rest
    if "지원팀 사실 카드" not in out and card.get("card"):
        out = out.rstrip() + "\n\n" + card["card"].rstrip() + "\n"
    if ready and "## 선작업 준비" not in out:
        out = out.rstrip() + "\n\n" + prepare_section(meta, card)
    if not ready and "## 선작업 게이트" not in out:
        out = out.rstrip() + (
            "\n\n## 선작업 게이트 (기계 판정)\n"
            f"- 판정: 준비 안 됨 — {reason}\n"
            "- 대기에서 자동으로 빼지 않았습니다. 근거가 채워지면 ready 표시를 지워 다시 준비받으세요.\n"
        )
    return out


RETRY_AFTER_HOURS = 2.0  # 261220: 게이트 탈락 티켓을 다시 심사하기까지의 쿨다운


def _recently_failed(state, tid):
    """방금 게이트에서 떨어진 티켓은 쿨다운 동안 다시 심사하지 않는다."""
    rec = ((state or {}).get("gate_fail") or {}).get(tid) or {}
    at = str(rec.get("at") or "")
    try:
        t = datetime.datetime.fromisoformat(at)
    except Exception:
        return False
    if t.tzinfo is None:
        t = t.astimezone()
    age = (datetime.datetime.now().astimezone() - t).total_seconds()
    return age < RETRY_AFTER_HOURS * 3600


def candidates(root, state=None):
    rows = []
    for p in qdb_query.list_paths(root, "대기"):
        if ".bak" in p.name:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        meta = parse_meta(text)
        _rv = str(meta.get("ready") or "").strip().lower()
        if _rv in ("true", "1", "yes", "y"):
            continue
        if _rv in ("false", "0", "no", "n"):
            # 261220 keyring_3: ready:false 로 잠긴 티켓도 쿨다운이 지나면 다시 심사한다.
            # (예전에는 "ready" 키가 있으면 무조건 건너뛰어 한 번 떨어지면 영영 못 풀렸다)
            if _recently_failed(state, meta.get("id") or p.stem):
                continue
        if meta.get("decision_owner"):
            continue
        if meta.get("blocked_reason") or str(meta.get("wait_human", "")).lower() in ("1", "true", "yes"):
            continue
        try:
            pri = int(meta.get("priority") or 50)
        except ValueError:
            pri = 50
        rows.append((pri, meta.get("created") or "9999", p, meta, text))
    rows.sort(key=lambda r: (r[0], r[1], r[2].name))
    return rows


def run(root, state_path, daily_cap, dry_run, limit):
    today = datetime.datetime.now().astimezone().date().isoformat()
    state = load_state(state_path)
    done_today = len(state.get("days", {}).get(today, []))
    room = max(0, daily_cap - done_today)
    if limit is not None:
        room = min(room, limit)
    _cands = candidates(root, state)
    print(f"대기 준비 후보 {len(_cands)}건 · 오늘 이미 준비 {done_today}건 · 하루 상한 {daily_cap}건 · 이번에 할 수 있는 것 {room}건")
    acted = 0
    for pri, created, path, meta, text in _cands:
        if acted >= room:
            break
        mtime = path.stat().st_mtime
        ok, reason, card = gate(root, path, meta, text)
        tid = meta.get("id") or path.stem
        print(f"{'준비됨' if ok else '게이트 탈락'} [{tid}] 우선순위 {pri} · {reason} · {path.name}")
        acted += 1
        if dry_run:
            continue
        if path.stat().st_mtime != mtime or path.read_text(encoding="utf-8", errors="ignore") != text:
            print(f"  건너뜀: 그 사이 티켓이 바뀌었습니다 {path.name}")
            continue
        stamp = datetime.datetime.now().astimezone().isoformat(timespec="seconds")
        new = apply_ready(text, ok, reason, stamp, card, meta)
        tmp = path.with_name(path.name + ".tmp_prepare")
        tmp.write_text(new, encoding="utf-8")
        tmp.replace(path)
        state.setdefault("days", {}).setdefault(today, []).append(tid)
        bucket = "prepared" if ok else "gate_fail"
        state.setdefault(bucket, {})[tid] = {"at": stamp, "reason": reason, "file": path.name}
        save_state(state_path, state)
    print(f"이번 실행 처리 {acted}건{' (미리보기라 쓰지 않음)' if dry_run else ''}")
    return 0


def _hours(meta):
    try:
        a = datetime.datetime.fromisoformat(meta["claimed_at"])
        b = datetime.datetime.fromisoformat(meta["completed_at"])
        return (b - a).total_seconds() / 3600
    except Exception:
        return None


def status(root, state_path):
    state = load_state(state_path)
    wait = qdb_query.list_paths(root, "대기")
    ready_t = ready_f = 0
    for p in wait:
        m = parse_meta(p.read_text(encoding="utf-8", errors="ignore")[:2000])
        if m.get("ready") == "true":
            ready_t += 1
        elif m.get("ready") == "false":
            ready_f += 1
    prepared = state.get("prepared", {})
    done_dir = root / "완료"
    done_ids = set()
    prep_hours, other_hours = [], []
    for p in done_dir.glob("*.md"):
        if ".bak" in p.name:
            continue
        text = p.read_text(encoding="utf-8", errors="ignore")
        m = parse_meta(text[:3000])
        if m.get("id"):
            done_ids.add(m["id"])
        h = _hours(m)
        if h is None or h < 0:
            continue
        if m.get("ready") == "true" or "scout_ready: true" in text:
            prep_hours.append(h)
        else:
            other_hours.append(h)
    done_prepared = [t for t in prepared if t in done_ids]
    print(f"대기 총량 {len(wait)}건 · ready 참 {ready_t}건 · ready 거짓 {ready_f}건 · 표시 없음 {len(wait) - ready_t - ready_f}건")
    print(f"준비 기록 {len(prepared)}건 중 완료 {len(done_prepared)}건"
          + (f" (완료율 {len(done_prepared) / len(prepared):.0%})" if prepared else ""))
    print(f"게이트 탈락 기록 {len(state.get('gate_fail', {}))}건")
    for label, hs in (("준비된 티켓", prep_hours), ("준비 표시 없는 티켓", other_hours)):
        if hs:
            print(f"{label} 집은 뒤 완료까지 평균 {sum(hs) / len(hs):.1f}시간 (표본 {len(hs)}건)")
        else:
            print(f"{label} 완료 시간 표본 없음")
    return 0


def main():
    ap = argparse.ArgumentParser(description="선작업 준비 파이프라인 (261214-24)")
    ap.add_argument("--root", default=str(QUEUE))
    ap.add_argument("--state", default=str(STATE))
    ap.add_argument("--daily-cap", type=int, default=int(os.environ.get("PREPARE_DAILY_CAP", "30")))
    # 261220 keyring_3: 한 번 부를 때 처리할 건수 기본 2 (게이트 1건 ~45초, state_wake timeout 120초 안에 끝나게)
    ap.add_argument("--limit", type=int, default=int(os.environ.get("PREPARE_RUN_LIMIT", "2")))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--status", action="store_true")
    a = ap.parse_args()
    root, state_path = pathlib.Path(a.root), pathlib.Path(a.state)
    if a.status:
        return status(root, state_path)
    return run(root, state_path, a.daily_cap, a.dry_run, a.limit)


if __name__ == "__main__":
    raise SystemExit(main())
