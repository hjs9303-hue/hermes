#!/usr/bin/env python3
"""zombie_claim_reclaimer — 재선점·touch만 반복하고 진척 없는 점유 자동 회수 (무토큰).

기존 reap_stale(queue_gate_helpers)은 '조용한' 티켓만 회수한다. touch/재선점으로
임대(lease_until)와 파일 시각만 계속 연장하면 조용하지 않아서 영영 안 걸린다.
이 장치는 진척 지문(progress signature)이 그대로인지를 본다.

진척 지문 = 본문의 실질 줄 집합(자동 기록 줄·시각·담당 접두 제거, 중복 줄 1회만)
          + 선언 산출물(files:)의 크기·수정시각 + 증거 폴더 파일 목록.
같은 touch 문구를 반복 적거나 선점 기록만 쌓여도 지문은 안 바뀐다.
새 실질 기록·체크박스 변경·산출물/증거 변경이 있으면 지문이 바뀐다 = 진척.

판정(오회수 방지 가드):
  - 면제: long_task/no_reap/heavy/큼, blocked_reason, work_done_at, 보류 상태
  - 선점 60분 미만, 진척 120분 미만이면 건드리지 않는다(첫 관측도 그때부터 센다)
  - 완전히 조용한 티켓은 기존 reap_stale 몫이라 여기서 회수하지 않는다(이중 회수 방지)
  - 1단계: '진척 기록을 남겨 달라'고 묻고(티켓 기록 + #총괄 info) 30분 유예
  - 2단계: 유예 뒤에도 지문 동일하면 대기(반납 3회째면 보류)로 회수,
           owner=any 로 풀고 zombie_ban=<이전 담당> 을 박아 같은 담당 재선점을
           queue_board 선점 게이트에서 막는다(다른 사람은 바로 가져갈 수 있다)
  - 같은 담당이 24시간 안에 같은 지문으로 3회 이상 선점한 고리도 같은 절차로 회수

사용:
  zombie_claim_reclaimer.py            # 추적·보고만 (상태 파일 갱신, 티켓 무변경)
  zombie_claim_reclaimer.py --apply    # 묻기·회수 실행 (hq_check_all 5분 묶음에서 호출)
  zombie_claim_reclaimer.py --dry-run  # 상태 파일도 안 씀
  zombie_claim_reclaimer.py --selftest # 합성 티켓으로 전 판정 검증
환경변수: ZOMBIE_STAGNANT_MIN(120) ZOMBIE_ASK_GRACE_MIN(30) ZOMBIE_MIN_CLAIM_MIN(60)
"""
import argparse
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time
from datetime import datetime, timedelta

HOME = pathlib.Path.home()
DEFAULT_ROOT = HOME / ".hermes/local_queue/백로그_큐"
DEFAULT_STATE = HOME / ".hermes/state/zombie_claim_state.json"
LOG = HOME / ".hermes/logs/zombie_claim.log"
ARTIFACT_BASES = (HOME / ".hermes/scripts",
                  HOME / ".hermes/services/runtime/dashboard")

STAGNANT_MIN = int(os.environ.get("ZOMBIE_STAGNANT_MIN", "120"))
ASK_GRACE_MIN = int(os.environ.get("ZOMBIE_ASK_GRACE_MIN", "30"))
MIN_CLAIM_MIN = int(os.environ.get("ZOMBIE_MIN_CLAIM_MIN", "60"))
LOOP_CLAIMS = int(os.environ.get("ZOMBIE_LOOP_CLAIMS", "3"))
LOOP_STAGNANT_MIN = int(os.environ.get("ZOMBIE_LOOP_STAGNANT_MIN", "60"))
ACTIVE_WINDOW_MIN = 45

AUTO_LINE = re.compile(
    r"(선점, 조사 시작|대기 → 진행중 선점|아직 하고 있어요|진행 중 표시를 남겼습니다"
    r"|^queue_board:|^zombie_claim:|확인 발송|임대 만료|lease_until)")
LOG_PREFIX = re.compile(
    r"^-\s*\d{4}-\d{2}-\d{2}[T ]\d{2}:\d{2}(:\d{2})?([+-]\d{2}:?\d{2})?\s*"
    r"([A-Za-z0-9_\-가-힣]+:\s*)?")


def parse_ticket(path):
    text = path.read_text(encoding="utf-8", errors="ignore")
    meta, body = {}, text
    if text.startswith("---"):
        end = text.find("\n---", 3)
        if end > 0:
            for line in text[3:end].splitlines():
                if ":" in line:
                    k, v = line.split(":", 1)
                    meta[k.strip()] = v.strip().strip("\"'")
            body = text[end + 4:].lstrip("\n")
    return meta, body


def write_ticket(path, meta, body):
    lines = "".join(
        f'{k}: {v}\n' if str(v).isdigit() else f'{k}: "{v}"\n'
        for k, v in meta.items())
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".z_", suffix=".md")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        f.write(f"---\n{lines}---\n{body}")
    os.replace(tmp, path)


def iso_ts(raw):
    try:
        s = str(raw or "").strip()
        if not s:
            return 0.0
        dt = datetime.fromisoformat(s.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
        return dt.timestamp()
    except Exception:
        return 0.0


def now_iso(now):
    return datetime.fromtimestamp(now).astimezone().replace(
        microsecond=0).isoformat()


def progress_signature(root, meta, body):
    lines = set()
    for raw in (body or "").splitlines():
        line = LOG_PREFIX.sub("", raw.strip()).strip()
        if not line or AUTO_LINE.search(line):
            continue
        lines.add(line)
    artifacts = []
    names = [x.strip().strip("\"'")
             for x in str(meta.get("files") or "").replace(";", ",").split(",")
             if x.strip()]
    for name in names[:8]:
        p = pathlib.Path(name)
        cands = [p] if p.is_absolute() else [b / name for b in ARTIFACT_BASES] + [root / name]
        for c in cands:
            try:
                if c.is_file():
                    st = c.stat()
                    artifacts.append([name, st.st_size, int(st.st_mtime)])
                    break
            except OSError:
                continue
    tid = str(meta.get("id") or "")
    if tid:
        ev = root / "증거" / tid
        if ev.is_dir():
            n = 0
            for q in sorted(ev.rglob("*")):
                n += 1
                if n > 60:
                    break
                try:
                    if q.is_file():
                        st = q.stat()
                        artifacts.append([f"증거/{q.relative_to(ev)}",
                                          st.st_size, int(st.st_mtime)])
                except OSError:
                    continue
    payload = json.dumps([sorted(lines), artifacts], ensure_ascii=False)
    return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


def exempt_reason(meta):
    for k in ("long_task", "no_reap"):
        if str(meta.get(k) or "").strip().lower() in ("1", "true", "yes", "y", "긴일"):
            return k
    if str(meta.get("size") or "").strip().lower() in ("큼", "대형", "large", "xl"):
        return "size=큼"
    if str(meta.get("tier") or "").strip().lower() == "heavy":
        return "tier=heavy"
    if str(meta.get("blocked_reason") or "").strip():
        return "blocked_reason"
    if str(meta.get("work_done_at") or "").strip():
        return "work_done_at"
    if str(meta.get("status") or "").strip() in ("보류", "완료", "취소"):
        return "status=" + str(meta.get("status"))
    return ""


def load_state(path):
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def save_state(path, state):
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(dir=str(path.parent), prefix=".z_", suffix=".json")
    with os.fdopen(fd, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def notify(msg):
    try:
        subprocess.run(
            [sys.executable, str(HOME / ".hermes/scripts/team_bus.py"),
             "send", "#총괄", msg, "--from", "muse_4", "--kind", "info"],
            capture_output=True, text=True, timeout=60)
    except Exception:
        pass


def log_line(entry):
    try:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    except Exception:
        pass


def reclaim(root, path, meta, body, who, now, reason):
    """회수 직전 재확인(지문·담당 동일) 뒤 대기/보류로 옮긴다. 성공 시 목적지 이름."""
    meta2, body2 = parse_ticket(path)
    if (meta2.get("claimed_by") or path.parent.name) != who:
        return ""
    if exempt_reason(meta2):
        return ""
    try:
        nth = int(meta2.get("return_count") or 0) + 1
    except Exception:
        nth = 1
    try:
        zc = int(meta2.get("zombie_reclaim_count") or 0) + 1
    except Exception:
        zc = 1
    ban = [x.strip() for x in str(meta2.get("zombie_ban") or "").split(",")
           if x.strip()]
    if who not in ban:
        ban.append(who)
    upd = {"claimed_by": "", "claimed_at": "", "lease_until": "",
           "reclaim_asked_at": "", "reaped_from": who,
           "return_count": str(nth), "returned_at": now_iso(now),
           "zombie_ban": ",".join(ban), "zombie_reclaim_count": str(zc),
           "zombie_reclaimed_at": now_iso(now)}
    if nth >= 3:
        dst_dir = root / "대기"  # 2026-12-22 보류 폐지: 대기+blocked_reason 격리
        # 261225-ADVICE5: 자동 격리에서 decision_owner="총괄팀"(독약 딱지)을 붙이지 않는다.
        upd.update({"status": "대기", "ready": "false", "owner": "any", "escalated_to": "총괄팀",
                    "blocked_reason": "좀비 점유 회수 누적 — 반납 3회째라 대기(막힘) 격리",
                    "resume_after": (datetime.fromtimestamp(now).astimezone()
                                     + timedelta(days=3)).date().isoformat()})
    else:
        dst_dir = root / "대기"
        upd.update({"status": "대기", "owner": "any"})
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / path.name
    if dst.exists():
        return ""
    meta2.update(upd)
    body2 = body2.rstrip() + (
        f"\n- {now_iso(now)} zombie_claim: {who} 점유 회수({reason}) → "
        f"{dst_dir.name}/ · owner=any · 같은 담당 재선점 금지(zombie_ban)\n")
    write_ticket(path, meta2, body2)
    __import__('queue_transition').move_and_mirror(path, dst)
    return dst_dir.name


def run(root, state_path, apply=False, dry_run=False, now=None, do_notify=True):
    now = time.time() if now is None else now
    state = load_state(state_path)
    result = {"ok": True, "apply": apply, "scanned": 0, "watch": [],
              "asked": [], "reclaimed": [], "exempt": 0,
              "thresholds_min": {"stagnant": STAGNANT_MIN,
                                 "ask_grace": ASK_GRACE_MIN,
                                 "min_claim": MIN_CLAIM_MIN}}
    seen_ids = set()
    doing = root / "진행중"
    files = sorted(doing.rglob("*.md")) if doing.is_dir() else []
    for path in files:
        if "_티켓백업" in path.parts or path.name.startswith("."):
            continue
        try:
            meta, body = parse_ticket(path)
        except Exception:
            continue
        tid = str(meta.get("id") or path.stem)
        who = str(meta.get("claimed_by") or path.parent.name).strip()
        claimed_at = str(meta.get("claimed_at") or "")
        claimed_ts = iso_ts(claimed_at)
        sig = progress_signature(root, meta, body)
        seen_ids.add(tid)
        result["scanned"] += 1
        rec = state.get(tid)
        if not isinstance(rec, dict):
            rec = {"sig": sig, "last_progress_ts": now, "holder": who,
                   "claimed_at": claimed_at,
                   "claims": [{"who": who, "ts": claimed_ts or now, "sig": sig}],
                   "ask": None, "first_seen_ts": now}
            state[tid] = rec
        # 진척: 지문이 바뀌면 시계를 되돌린다
        if sig != rec.get("sig"):
            rec["sig"] = sig
            rec["last_progress_ts"] = now
            rec["ask"] = None
        # 선점 사건: 담당/선점시각 변화
        if who != rec.get("holder") or claimed_at != rec.get("claimed_at"):
            rec.setdefault("claims", []).append(
                {"who": who, "ts": claimed_ts or now, "sig": sig})
            if who != rec.get("holder"):
                # 새 담당에게는 진척 창을 새로 준다
                rec["last_progress_ts"] = max(rec.get("last_progress_ts", now),
                                              claimed_ts or now)
                rec["ask"] = None
            # 같은 담당 재선점은 last_progress를 되돌리지 않는다(고리 탐지 핵심)
            rec["holder"] = who
            rec["claimed_at"] = claimed_at
        rec["claims"] = [c for c in rec.get("claims", [])
                         if now - float(c.get("ts") or 0) <= 7 * 86400][-20:]
        rec["last_seen_ts"] = now

        why_exempt = exempt_reason(meta)
        if why_exempt:
            result["exempt"] += 1
            continue
        stagnant_min = (now - float(rec.get("last_progress_ts") or now)) / 60
        claim_age_min = (now - claimed_ts) / 60 if claimed_ts else 0
        try:
            mtime = path.stat().st_mtime
        except OSError:
            mtime = 0
        lease_ts = iso_ts(meta.get("lease_until"))
        active = (now - mtime <= ACTIVE_WINDOW_MIN * 60) or lease_ts > now
        loop_claims = sum(
            1 for c in rec.get("claims", [])
            if c.get("who") == who and c.get("sig") == sig
            and now - float(c.get("ts") or 0) <= 86400)
        zombie = active and (
            (stagnant_min >= STAGNANT_MIN and claim_age_min >= MIN_CLAIM_MIN)
            or (loop_claims >= LOOP_CLAIMS
                and stagnant_min >= LOOP_STAGNANT_MIN
                and claim_age_min >= 30))
        info = {"id": tid, "who": who,
                "stagnant_min": round(stagnant_min),
                "claim_age_min": round(claim_age_min),
                "loop_claims_24h": loop_claims, "active": bool(active)}
        if not zombie:
            if stagnant_min >= LOOP_STAGNANT_MIN and active:
                result["watch"].append(info)
            continue
        reason = (f"진척 지문 {round(stagnant_min)}분 무변화·"
                  f"같은 담당 선점 {loop_claims}회/24h")
        ask = rec.get("ask") if isinstance(rec.get("ask"), dict) else None
        if not ask or ask.get("who") != who or ask.get("sig") != sig:
            info["action"] = "ask" if apply else "would_ask"
            result["asked"].append(info)
            if apply:
                rec["ask"] = {"who": who, "sig": sig, "ts": now}
                try:
                    m2, b2 = parse_ticket(path)
                    b2 = b2.rstrip() + (
                        f"\n- {now_iso(now)} zombie_claim: {who} 에게 진척 확인 요청"
                        f" — {reason}. {ASK_GRACE_MIN}분 안에 실질 진척 기록·산출물"
                        f" 변경이 없으면 대기로 회수한다(touch 반복은 진척으로 안 센다)\n")
                    write_ticket(path, m2, b2)
                except Exception:
                    pass
                log_line({"ts": now_iso(now), "action": "ask", **info})
                if do_notify:
                    notify(f"[좀비 점유 확인] {tid} {who}: {reason}. "
                           f"{ASK_GRACE_MIN}분 안에 진척 기록이 없으면 자동 회수·재배정합니다.")
            continue
        if now - float(ask.get("ts") or now) < ASK_GRACE_MIN * 60:
            info["action"] = "wait_grace"
            result["watch"].append(info)
            continue
        info["action"] = "reclaim" if apply else "would_reclaim"
        if apply:
            dst = reclaim(root, path, meta, body, who, now, reason)
            if not dst:
                info["action"] = "reclaim_skipped_guard"
                result["watch"].append(info)
                continue
            info["dst"] = dst
            rec["ask"] = None
            rec["holder"] = ""
            rec["claimed_at"] = ""
            log_line({"ts": now_iso(now), "action": "reclaim", **info})
            if do_notify:
                notify(f"[좀비 점유 회수] {tid}: {who} 점유를 {dst}로 회수했습니다"
                       f"({reason}). owner=any로 풀었고 같은 담당 재선점은 막았습니다.")
        result["reclaimed"].append(info)
    # 대기/보류에 있는 티켓의 고리 기록은 유지, 오래 안 보인 기록은 정리
    for folder in ("대기", "보류"):
        d = root / folder
        if d.is_dir():
            for p in d.glob("*.md"):
                try:
                    m, _ = parse_ticket(p)
                    seen_ids.add(str(m.get("id") or p.stem))
                except Exception:
                    continue
    for tid in list(state):
        rec = state[tid]
        if tid not in seen_ids and now - float(rec.get("last_seen_ts") or 0) > 14 * 86400:
            del state[tid]
    if not dry_run:
        save_state(state_path, state)
    return result


def _mk(root, folder, who, tid, extra_meta=None, body_lines=None,
        claimed_min_ago=180, mtime_min_ago=0, now=None):
    now = time.time() if now is None else now
    d = root / folder / who if folder == "진행중" else root / folder
    d.mkdir(parents=True, exist_ok=True)
    meta = {"id": tid, "title": f"합성 {tid}", "status": folder,
            "owner": "any", "claimed_by": who if folder == "진행중" else "",
            "claimed_at": now_iso(now - claimed_min_ago * 60),
            "lease_until": now_iso(now + 1800), "return_count": "0"}
    if extra_meta:
        meta.update(extra_meta)
    body = "\n".join(body_lines or ["# 합성", "- [ ] 할 일", "본문 내용"]) + "\n"
    p = d / f"{tid}.md"
    write_ticket(p, meta, body)
    t = now - mtime_min_ago * 60
    os.utime(p, (t, t))
    return p


def selftest():
    now = time.time()
    fails = []

    def check(name, cond):
        print(("PASS " if cond else "FAIL ") + name)
        if not cond:
            fails.append(name)

    with tempfile.TemporaryDirectory() as td:
        root = pathlib.Path(td) / "큐"
        state_path = pathlib.Path(td) / "state.json"
        # 지문: 자동 줄·같은 touch 반복은 진척이 아니다
        m = {"id": "S0", "files": ""}
        s1 = progress_signature(root, m, "# t\n- [ ] a\n")
        s2 = progress_signature(
            root, m, "# t\n- [ ] a\n- 2026-12-21T10:00:00+09:00 w: 선점, 조사 시작\n"
                     "- 2026-12-21T10:10:00+09:00 w: 진행 중\n"
                     "- 2026-12-21T10:20:00+09:00 w: 진행 중\n")
        # '진행 중' 실질 줄 1개가 새로 생긴 것은 진척으로 세되, 반복은 안 센다
        s3 = progress_signature(
            root, m, "# t\n- [ ] a\n- 2026-12-21T10:10:00+09:00 w: 진행 중\n")
        s_auto = progress_signature(
            root, m, "# t\n- [ ] a\n"
                     "- 2026-12-21T10:00:00+09:00 w: 선점, 조사 시작\n"
                     "- 2026-12-21T10:05:00+09:00 w: 대기 → 진행중 선점\n")
        check("자동 선점 줄만으로는 지문 무변화", s_auto == s1)
        check("같은 touch 반복은 지문 무변화", s2 == s3 and s3 != s1)
        check("체크박스 변경은 진척",
              progress_signature(root, m, "# t\n- [x] a\n") != s1)

        def seed(tid, who, stagnant_min, ask_min_ago=None, claims=None, sig=None):
            st = load_state(state_path)
            p = next((root / "진행중").rglob(f"{tid}.md"))
            meta, body = parse_ticket(p)
            real_sig = progress_signature(root, meta, body)
            st[tid] = {
                "sig": sig if sig is not None else real_sig,
                "last_progress_ts": now - stagnant_min * 60,
                "holder": who, "claimed_at": meta.get("claimed_at"),
                "claims": claims or [{"who": who, "ts": now - 180 * 60,
                                       "sig": real_sig}],
                "ask": ({"who": who, "sig": real_sig,
                         "ts": now - ask_min_ago * 60}
                        if ask_min_ago is not None else None),
                "first_seen_ts": now - 86400, "last_seen_ts": now}
            save_state(state_path, st)
            return real_sig

        # 1) 좀비: touch로 mtime·임대만 연장, 지문 3시간 무변화, 묻고 40분 지남 → 회수
        _mk(root, "진행중", "zombie_w", "T1", now=now)
        seed("T1", "zombie_w", 180, ask_min_ago=40)
        # 2) 진척 있는 일꾼: 지문이 달라짐 → 회수 금지
        _mk(root, "진행중", "good_w", "T2",
            body_lines=["# 합성", "- [x] 끝낸 일", "새 결과 기록"], now=now)
        seed("T2", "good_w", 180, ask_min_ago=40, sig="old-signature")
        # 3) 긴 일 면제 / 4) 막힘 면제 / 5) 방금 선점
        _mk(root, "진행중", "long_w", "T3", {"long_task": "1"}, now=now)
        seed("T3", "long_w", 600, ask_min_ago=40)
        _mk(root, "진행중", "block_w", "T4",
            {"blocked_reason": "선행 대기"}, now=now)
        seed("T4", "block_w", 600, ask_min_ago=40)
        _mk(root, "진행중", "new_w", "T5", claimed_min_ago=10, now=now)
        seed("T5", "new_w", 180, ask_min_ago=40)
        # 6) 묻기 단계 / 7) 유예 중
        _mk(root, "진행중", "ask_w", "T6", now=now)
        seed("T6", "ask_w", 180)
        _mk(root, "진행중", "grace_w", "T7", now=now)
        seed("T7", "grace_w", 180, ask_min_ago=10)
        # 8) 재선점 고리 3회 (정체 70분)
        p8 = _mk(root, "진행중", "loop_w", "T8", claimed_min_ago=40, now=now)
        meta8, body8 = parse_ticket(p8)
        sig8 = progress_signature(root, meta8, body8)
        seed("T8", "loop_w", 70, ask_min_ago=40,
             claims=[{"who": "loop_w", "ts": now - m * 60, "sig": sig8}
                     for m in (300, 200, 40)])
        # 9) 조용한 티켓: 기존 reap 몫, 여기서 회수 금지
        _mk(root, "진행중", "quiet_w", "T9",
            {"lease_until": now_iso(now - 3600)}, mtime_min_ago=180, now=now)
        seed("T9", "quiet_w", 180, ask_min_ago=40)
        # 10) 반납 2회째 좀비 → 보류 격리
        _mk(root, "진행중", "zombie2_w", "T10", {"return_count": "2"}, now=now)
        seed("T10", "zombie2_w", 180, ask_min_ago=40)

        # 보고 모드: 아무것도 안 옮긴다
        r = run(root, state_path, apply=False, now=now, do_notify=False)
        check("보고 모드 무이동",
              (root / "진행중/zombie_w/T1.md").exists()
              and {x["id"] for x in r["reclaimed"]} == {"T1", "T8", "T10"})
        # 실행 모드
        r = run(root, state_path, apply=True, now=now, do_notify=False)
        got = {x["id"]: x for x in r["reclaimed"]}
        check("좀비 회수→대기", (root / "대기/T1.md").exists())
        if (root / "대기/T1.md").exists():
            mm, _ = parse_ticket(root / "대기/T1.md")
            check("회수 메타(owner any·zombie_ban·반납+1)",
                  mm.get("owner") == "any" and mm.get("zombie_ban") == "zombie_w"
                  and mm.get("return_count") == "1"
                  and mm.get("claimed_by") == "")
        check("진척 일꾼 유지", (root / "진행중/good_w/T2.md").exists())
        check("긴 일·막힘·방금선점·조용함 유지",
              all((root / f"진행중/{w}/{t}.md").exists() for w, t in
                  [("long_w", "T3"), ("block_w", "T4"),
                   ("new_w", "T5"), ("quiet_w", "T9")]))
        check("묻기 단계는 이동 없음+기록",
              (root / "진행중/ask_w/T6.md").exists()
              and "zombie_claim" in (root / "진행중/ask_w/T6.md").read_text())
        check("유예 중 유지", (root / "진행중/grace_w/T7.md").exists())
        check("재선점 고리 회수", (root / "대기/T8.md").exists())
        _t10 = root / "대기/T10.md"
        _t10m = parse_ticket(_t10)[0] if _t10.exists() else {}
        check("반납 3회째 대기 격리(ready=false)", _t10.exists()
              and _t10m.get("ready") == "false" and "좀비 점유 회수 누적" in str(_t10m.get("blocked_reason") or ""))
        # 묻은 뒤 진척이 생기면 회수 취소
        p6 = root / "진행중/ask_w/T6.md"
        mm, bb = parse_ticket(p6)
        write_ticket(p6, mm, bb + "- 새 실질 결과: 수치 실측 완료\n")
        r = run(root, state_path, apply=True, now=now + 3600, do_notify=False)
        check("묻은 뒤 진척 생기면 유지", p6.exists()
              and "T6" not in {x["id"] for x in r["reclaimed"]})
    print(json.dumps({"selftest": "PASS" if not fails else "FAIL",
                      "fails": fails}, ensure_ascii=False))
    return 1 if fails else 0


def main():
    ap = argparse.ArgumentParser(description="좀비 점유 자동 회수 (무토큰)")
    ap.add_argument("--apply", action="store_true", help="묻기·회수 실행")
    ap.add_argument("--dry-run", action="store_true", help="상태 파일도 안 씀")
    ap.add_argument("--selftest", action="store_true")
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    ap.add_argument("--state", default=str(DEFAULT_STATE))
    ap.add_argument("--no-notify", action="store_true")
    a = ap.parse_args()
    if a.selftest:
        return selftest()
    r = run(pathlib.Path(a.root), pathlib.Path(a.state), apply=a.apply,
            dry_run=a.dry_run, do_notify=not a.no_notify)
    print(json.dumps(r, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
