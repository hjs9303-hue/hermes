#!/usr/bin/env python3
"""n100_diag_snapshot.py — N100 1분 건강검진표(N100_진단스냅샷.json) + 최근완료 영수증 + 오늘의 상황판.

drive_box_0token_sync.sh 안의 heredoc(2026-12-27)을 분리해 py_compile·gitleaks 검증이 가능하게 했다.
(261227-BOTTLENECK-4-FIX 슬롯2)

이 파일이 바꾼 것:
  1) in_progress — 진행중 티켓 목록(티켓 id·owner·담당자 claimed_by·stage·마감/점유시각).
     제미나이·코덱스가 지시 전에 피클과 겹치는지 1분 건강검진표만 보고 판단할 수 있다.
  2) recent_team_bus_15 — team_bus_hub.jsonl 실제 스키마(summary/topic, from·to 없음)에 맞춰 매핑.
     옛 줄의 빈 from 은 team:log(redis) → team:ask → team_notices 순서로 실제 발신자를 찾고,
     그래도 없으면 앞머리 [이름] → '(미상)' 순. msg 앞의 '--type ... --message ' 껍데기도 정리.
"""
from __future__ import annotations

import datetime
import fcntl
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import time
import urllib.request

HOME = pathlib.Path.home()
STATE = HOME / ".hermes" / "state"
QBASE = HOME / ".hermes" / "local_queue" / "백로그_큐"
WORKER_STATUS = HOME / ".hermes" / "worker_status"
HUB_JSONL = STATE / "team_bus_hub.jsonl"
NOTICES = STATE / "team_notices.json"
OUT_JSON = STATE / "N100_진단스냅샷.json"
# 261227-TOOLS-81-100-TOP6-WIRE #95: 원본 스냅샷에서 필요한 필드만 jq 로 뽑은 슬림 사본(에이전트가 읽는 쪽)
#   롤백: JSON_SLIM_WIRE_V1=0 → 슬림 사본을 쓰지 않는다(원본 OUT_JSON 은 그대로).
OUT_SLIM = STATE / "N100_진단스냅샷_slim.json"
_SNAP_SLIM_JQ = (
    '{generated_at, queue_counts, psi_mem, in_progress_count, recent_done_5, recent_blocked_5, '
    'recent_team_bus_15: [(.recent_team_bus_15 // [])[] | {from, to, at, msg: ((.msg // "")[0:120])}], '
    'in_progress: [(.in_progress // [])[] | {id, owner, assignee, claimed_by, stage, claimed_at, priority, mtime}]}'
)
OUT_RECEIPT = STATE / "N100_최근완료_영수증.md"
OUT_BOARD = STATE / "N100_오늘의_상황판.md"
DIAG_URL = "http://127.0.0.1:8090/diag/readonly?action="
MISSING_FROM = "(미상)"

# ---------- 261227 ZERO_TOKEN_POLL_REPLACE_V1 ③: 8대 결정론 지표 (LLM 0 · stdlib) ----------
# 롤백: ZERO_TOKEN_POLL_REPLACE_V1=0 → 지표 계산·원자 쓰기 모두 건너뛴다(옛 동작 그대로).
_OPS8_LOCK = "/tmp/n100_diag_snapshot_write.lock"
_OPS8_WAIT_OLD_MIN = 120
_OPS8_DOING_OLD_MIN = 30
_OPS8_DONE_WINDOW_SEC = 86400


def _ztpr_on() -> bool:
    return os.environ.get("ZERO_TOKEN_POLL_REPLACE_V1", "1").strip() != "0"


def _write_out(path: pathlib.Path, text: str) -> None:
    """ZERO_TOKEN_POLL_REPLACE_V1 기본: flock + tmp(fsync) + os.replace 원자 기록. =0 이면 옛 write_text."""
    if not _ztpr_on():
        path.write_text(text, encoding="utf-8")
        return
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(_OPS8_LOCK, "a+") as lf:
        fcntl.flock(lf.fileno(), fcntl.LOCK_EX)
        tmp = path.with_name(path.name + ".tmp.%d" % os.getpid())
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
        dfd = os.open(str(path.parent), os.O_RDONLY)
        try:
            os.fsync(dfd)
        finally:
            os.close(dfd)
        fcntl.flock(lf.fileno(), fcntl.LOCK_UN)


def _ops_fm(text: str) -> dict:
    m = re.match(r"^\ufeff?---\r?\n(.*?)\r?\n---", text or "", re.S)
    d: dict = {}
    if not m:
        return d
    for ln in m.group(1).splitlines():
        if ":" not in ln or ln[:1] in (" ", "\t", "-"):
            continue
        k, v = ln.split(":", 1)
        d[k.strip()] = v.strip().strip('"').strip("'")
    return d


def _ops_iso_to_ts(v):
    try:
        return datetime.datetime.fromisoformat(str(v).strip()).timestamp()
    except Exception:
        return None


def _ops_walk_md(folder: pathlib.Path, exclude_top=()):
    out = []
    if not folder.is_dir():
        return out
    for root, dirs, files in os.walk(folder):
        try:
            rel_root = pathlib.Path(root).relative_to(folder)
            if rel_root.parts and rel_root.parts[0] in exclude_top:
                dirs[:] = []
                continue
        except ValueError:
            pass
        for fn in files:
            if fn.endswith(".md") and ".bak" not in fn:
                out.append(pathlib.Path(root) / fn)
    return out


def _ops_read_head(p, n=12000) -> str:
    try:
        with open(p, "r", encoding="utf-8", errors="replace") as f:
            return f.read(n)
    except OSError:
        return ""


def build_ops_8_indicators(qbase: pathlib.Path | None = None, worker_dir: pathlib.Path | None = None,
                           now: float | None = None) -> dict:
    """8대 결정론 지표 (LLM 0 · 순수 stdlib · 로컬 읽기 전용)."""
    qb = qbase or QBASE
    wd = worker_dir or WORKER_STATUS
    now_ts = time.time() if now is None else float(now)

    # 1) 승인 대기: 오픈 ask + 승인/결정 대기 티켓 수와 경과 시간
    try:
        open_asks = int((_redis("LLEN", "team:ask:open") or "0").strip() or 0)
    except Exception:
        open_asks = None
    approval = []
    wait_dir = qb / "대기"
    for p in sorted(wait_dir.glob("*.md")) if wait_dir.is_dir() else []:
        if ".bak" in p.name:
            continue
        fm = _ops_fm(_ops_read_head(p, 3000))
        hit = (bool(fm.get("decision_owner"))
               or str(fm.get("wait_human", "")).lower() in ("1", "true", "yes", "y")
               or bool(fm.get("hq_hold")) or bool(fm.get("hold_reason"))
               or "승인" in str(fm.get("blocked_reason", ""))
               or "결정 대기" in str(fm.get("blocked_reason", "")))
        if hit:
            ts = _ops_iso_to_ts(fm.get("assigned_at") or fm.get("claimed_at") or fm.get("created"))
            if ts is None:
                try:
                    ts = p.stat().st_mtime
                except OSError:
                    ts = now_ts
            approval.append({"id": fm.get("id") or p.stem,
                             "elapsed_min": round(max(0.0, (now_ts - ts) / 60), 1)})
    approval.sort(key=lambda x: -x["elapsed_min"])
    i1 = {"open_asks": open_asks, "approval_tickets": len(approval),
          "oldest_min": approval[0]["elapsed_min"] if approval else 0,
          "oldest_id": approval[0]["id"] if approval else ""}

    # 2) 오래된 티켓: 대기 >120분 / 진행중 >30분 무갱신
    stale_w, stale_d = [], []
    for p in sorted(wait_dir.glob("*.md")) if wait_dir.is_dir() else []:
        if ".bak" in p.name:
            continue
        try:
            age = (now_ts - p.stat().st_mtime) / 60
        except OSError:
            continue
        if age > _OPS8_WAIT_OLD_MIN:
            stale_w.append({"id": p.stem.split("_")[0], "age_min": round(age, 1)})
    for p in _ops_walk_md(qb / "진행중"):
        try:
            age = (now_ts - p.stat().st_mtime) / 60
        except OSError:
            continue
        if age > _OPS8_DOING_OLD_MIN:
            stale_d.append({"id": p.stem.split("_")[0], "age_min": round(age, 1)})
    stale_w.sort(key=lambda x: -x["age_min"])
    stale_d.sort(key=lambda x: -x["age_min"])
    i2 = {"wait_threshold_min": _OPS8_WAIT_OLD_MIN, "doing_threshold_min": _OPS8_DOING_OLD_MIN,
          "wait_count": len(stale_w), "doing_count": len(stale_d),
          "count": len(stale_w) + len(stale_d),
          "items": ([dict(x, stage="대기") for x in stale_w[:8]]
                    + [dict(x, stage="진행중") for x in stale_d[:8]])}

    # 3) 가짜 완료 비율(최근 24h): 엄격 rc==0·실물 영수증 누락 완료 시도
    cut = now_ts - _OPS8_DONE_WINDOW_SEC
    done_recent = []
    for p in _ops_walk_md(qb / "완료", exclude_top=("_아카이브",)):
        try:
            mt = p.stat().st_mtime
        except OSError:
            continue
        if mt < cut - 3600:
            continue
        txt = _ops_read_head(p, 20000)
        if not txt:
            continue
        fm = _ops_fm(txt)
        ca = _ops_iso_to_ts(fm.get("completed_at")) or mt
        if ca >= cut:
            done_recent.append((p, fm, txt))
    ev_n = 0
    fake = []
    for p, fm, txt in done_recent:
        vr = fm.get("verify_result") or ""
        evok = bool(re.search(r"(통과|pass|ok|success|true)", vr, re.I))
        has_how = ("확인 방법" in txt) and ("증거 자리" in txt)
        miss = str(fm.get("evidence_missing", "")).lower() in ("true", "yes", "예")
        ok = bool(fm.get("completed_at")) and evok and has_how and not miss
        if ok:
            ev_n += 1
        else:
            fake.append(p.name[:48])
    tot = len(done_recent)
    i3 = {"window_hours": 24, "completed": tot, "evidenced": ev_n, "fake": len(fake),
          "fake_ratio": round(len(fake) / tot, 3) if tot else 0.0, "sample": fake[:5]}

    # 4) 한도·충전 시간: limit_waiting 워커 수 + 해제 예상 시각(없으면 UNKNOWN)
    ws_data = {}
    if wd.is_dir():
        for f in sorted(wd.glob("*.json")):
            try:
                ws_data[f.stem] = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
    limits = [{"worker": w, "reset_at": str(d.get("reset_at") or "UNKNOWN")}
              for w, d in ws_data.items() if str(d.get("status") or "") == "limit_waiting"]
    i4 = {"count": len(limits), "workers": limits}

    # 5) 빈손 담당자: working인데 티켓 없음 / idle인데 티켓 잠김
    empty = []
    for w, d in ws_data.items():
        st = str(d.get("status") or "").lower()
        tk = d.get("ticket")
        if st == "working" and not tk:
            empty.append({"worker": w, "status": st, "ticket": "", "why": "working_no_ticket"})
        elif st == "idle" and tk:
            empty.append({"worker": w, "status": st, "ticket": str(tk), "why": "idle_with_ticket"})
    i5 = {"count": len(empty), "items": empty}

    # 6) 중복 배정: 같은 티켓 id·요청 제목이 대기/진행중에 여러 파일
    ids: dict = {}
    titles: dict = {}
    for sub in (wait_dir, qb / "진행중"):
        for p in _ops_walk_md(sub):
            fm = _ops_fm(_ops_read_head(p, 2000))
            tid = (fm.get("id") or p.stem).strip()
            ids.setdefault(tid, []).append(p.name[:48])
            ti = re.sub(r"\s+", " ", fm.get("title", "")).strip().lower()
            if len(ti) > 12:
                titles.setdefault(ti, []).append(tid)
    dup_ids = {k: v for k, v in ids.items() if len(v) > 1}
    dup_titles = {k: v for k, v in titles.items() if len(v) > 1}
    i6 = {"count": len(dup_ids) + len(dup_titles),
          "id_groups": [{"id": k, "files": v[:4]} for k, v in list(dup_ids.items())[:8]],
          "title_groups": [{"title": k[:60], "ids": v[:4]} for k, v in list(dup_titles.items())[:8]]}

    # 7) 규칙 버전 일치: protected_core_hashes 기준선 vs 실제 파일 SHA-256
    rule = {"ok": True, "checked": 0, "ok_count": 0, "mismatches": []}
    try:
        ph = json.loads((HOME / ".hermes" / "protected_core_hashes.json").read_text(encoding="utf-8"))
        if isinstance(ph, dict):
            for path, want in ph.items():
                rule["checked"] += 1
                rp = pathlib.Path(path)
                if not rp.is_file():
                    rule["mismatches"].append({"file": path, "why": "missing"})
                    continue
                if hashlib.sha256(rp.read_bytes()).hexdigest() != str(want):
                    rule["mismatches"].append({"file": path, "why": "hash_mismatch"})
                else:
                    rule["ok_count"] += 1
    except Exception as e:  # noqa: BLE001
        rule = {"ok": False, "error": str(e)[:100]}
    if rule.get("mismatches"):
        rule["ok"] = False
    try:
        pb = json.loads((STATE / "policy_baseline.json").read_text(encoding="utf-8"))
        rule["policy_baseline_version"] = pb.get("version")
    except Exception:
        rule["policy_baseline_version"] = None
    i7 = rule

    # 8) 폰 눈확인 대기(최근 24h 최종완료 중 폰 증거 미확인)
    pe_wait = []
    for p, fm, txt in done_recent:
        is_final = fm.get("completion_stage") == "최종완료"
        pe = bool(re.search(r"phone_eye_check:\s*[\"']?\s*(true|yes|완료|통과)", txt)
                  or re.search(r"폰 ?눈확인[^\n]{0,30}(완료|통과|이상 ?없|정상|확인했)", txt))
        pm = bool(re.search(r"폰 ?눈확인[^\n]{0,30}(아직|미확인|안 ?됨|필요|대기)", txt))
        if (is_final and (not pe or pm)) or pm:
            pe_wait.append(p.name[:48])
    i8 = {"count": len(pe_wait), "items": pe_wait[:10]}

    return {
        "generated_at": _now_iso(),
        "deterministic": True,
        "llm_calls": 0,
        "indicators": {
            "1_approval_wait": i1,
            "2_stale_tickets": i2,
            "3_fake_completion_ratio": i3,
            "4_limit_waiting": i4,
            "5_empty_hands": i5,
            "6_duplicate_assignment": i6,
            "7_rule_version": i7,
            "8_phone_eye_wait": i8,
        },
    }


_CLI_FLAG_WITH_ARG = re.compile(r"^--(type|kind|from|ticket|scope)\s+\S+\s+")
_CLI_FLAG_MESSAGE = re.compile(r"^--(message|pin)\s+")


def _now_iso() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def _read_token() -> str:
    tok = os.environ.get("PICKLE_BRIDGE_TOKEN", "")
    if tok:
        return tok
    for ep in (HOME / ".hermes/.env", HOME / "pickle_bridge.env", HOME / ".env"):
        if ep.is_file():
            for ln in ep.read_text(encoding="utf-8", errors="replace").splitlines():
                if "BRIDGE_TOKEN" in ln and "=" in ln:
                    tok = ln.split("=", 1)[1].strip().strip('"').strip("'")
                    break
        if tok:
            break
    return tok


def _diag(tok: str, act: str) -> dict:
    try:
        req = urllib.request.Request(
            DIAG_URL + act, headers={"Authorization": f"Bearer {tok}"}
        )
        with urllib.request.urlopen(req, timeout=5) as r:
            return json.loads(r.read().decode("utf-8"))
    except Exception as e:  # noqa: BLE001
        return {"ok": False, "error": str(e)[:120]}


def _parse_frontmatter(text: str) -> dict:
    """'---' 사이의 단순 key: value 프론트매터만 읽는다 (YAML 의존 없음)."""
    m = re.match(r"^\ufeff?---\r?\n(.*?)\r?\n---", text, re.S)
    fm = {}
    if not m:
        return fm
    for ln in m.group(1).splitlines():
        if ":" not in ln or ln[:1] in (" ", "\t", "-"):
            continue
        k, v = ln.split(":", 1)
        fm[k.strip()] = v.strip().strip('"').strip("'")
    return fm


def build_in_progress(qbase: pathlib.Path | None = None, limit: int = 40) -> list[dict]:
    """진행중/<담당폴더>/*.md 를 읽어 티켓 id·담당자·단계를 목록으로 돌려준다."""
    d = (qbase or QBASE) / "진행중"
    items: list[dict] = []
    if not d.is_dir():
        return items
    try:
        files = sorted(d.rglob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)
    except OSError:
        return items
    for p in files:
        if ".bak" in p.name:
            continue
        try:
            head = p.read_text(encoding="utf-8", errors="replace")[:2500]
        except OSError:
            continue
        fm = _parse_frontmatter(head)
        folder = p.parent.name if p.parent != d else ""
        assignee = fm.get("claimed_by") or folder or fm.get("assignee") or fm.get("owner") or ""
        try:
            mtime = datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime("%m-%d %H:%M")
        except OSError:
            mtime = ""
        items.append({
            "id": fm.get("id") or p.stem,
            "title": fm.get("title") or "",
            "owner": fm.get("owner") or "",
            "assignee": assignee,
            "claimed_by": fm.get("claimed_by") or folder or "",
            "stage": fm.get("stage") or "",
            "claimed_at": fm.get("claimed_at") or "",
            "target_file": fm.get("target_file") or "",
            "priority": str(fm.get("priority") or ""),
            "mtime": mtime,
        })
        if len(items) >= limit:
            break
    return items


def _redis(*args: str, timeout: float = 3.0) -> str:
    try:
        r = subprocess.run(
            ["redis-cli", "--raw", *args], capture_output=True, text=True, timeout=timeout
        )
        return r.stdout or ""
    except Exception:  # noqa: BLE001
        return ""


def _load_team_log_index(max_items: int = 500) -> dict:
    """team:log(redis) 최근 메시지에서 id -> {from, to, summary} 색인."""
    idx: dict = {}
    raw = _redis("LRANGE", "team:log", "0", str(max_items - 1))
    for ln in (raw or "").splitlines():
        ln = ln.strip()
        if not ln.startswith("{"):
            continue
        try:
            jd = json.loads(ln)
        except Exception:  # noqa: BLE001
            continue
        mid = str(jd.get("id") or "")
        if mid:
            idx[mid] = jd
    return idx


def _load_notice_senders() -> dict:
    """team_notices.json 에서 notice_id(와 숫자 접미사) -> from."""
    m: dict = {}
    if not NOTICES.is_file():
        return m
    try:
        d = json.loads(NOTICES.read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        return m
    if isinstance(d, dict):
        for k, v in d.items():
            if not isinstance(v, dict):
                continue
            frm = v.get("from") or ""
            nid = str(v.get("notice_id") or k)
            if not (nid and frm):
                continue
            m[nid] = frm
            if "_" in nid:
                m.setdefault("suffix:" + nid.split("_", 1)[1], frm)
    return m


def _clean_summary(s) -> str:
    """team_bus CLI 인자 껍데기('--type info --message ')를 벗긴다."""
    s = str(s or "").strip()
    for _ in range(4):
        m = _CLI_FLAG_WITH_ARG.match(s)
        if m:
            s = s[m.end():].strip()
            continue
        m = _CLI_FLAG_MESSAGE.match(s)
        if m:
            s = s[m.end():].strip()
            continue
        break
    return s


def _bracket_sender(summary: str) -> str:
    """옛 줄이 앞머리에 '[keyring_4]' 처럼 ASCII 이름을 달고 있으면 그 이름."""
    s = str(summary or "")
    if s.startswith("[") and "]" in s[:40]:
        p = s[1:s.find("]")]
        if p and all(ord(ch) < 128 and (ch.isalnum() or ch in "_-") for ch in p):
            return p
    return ""


def normalize_bus_item(jd: dict, log_index: dict | None = None,
                       notice_senders: dict | None = None, ask_lookup=None) -> dict:
    """team_bus_hub.jsonl 한 줄(실제 스키마: summary/topic 중심)을 from/to/msg/at 로 맞춘다."""
    log_index = log_index or {}
    notice_senders = notice_senders or {}
    mid = str(jd.get("id") or "")
    frm = str(jd.get("from") or jd.get("by") or jd.get("sender") or "").strip()
    if not frm and mid:
        lg = log_index.get(mid) or {}
        frm = str(lg.get("from") or "").strip()
    if not frm and mid:
        frm = notice_senders.get(mid) or ""
        if not frm and "_" in mid:
            frm = notice_senders.get("suffix:" + mid.split("_", 1)[1]) or ""
    if not frm and mid and ask_lookup is not None:
        try:
            frm = str(ask_lookup(mid) or "").strip()
        except Exception:  # noqa: BLE001
            frm = ""
    if not frm:
        frm = _bracket_sender(str(jd.get("summary") or ""))
    to = jd.get("to") or jd.get("target") or jd.get("ch") or jd.get("topic") or ""
    if isinstance(to, (list, tuple)):
        to = ",".join(str(x) for x in to)[:120]
    to = str(to).strip() or MISSING_FROM
    msg = _clean_summary(
        jd.get("msg") or jd.get("text") or jd.get("body") or jd.get("summary") or ""
    )
    return {
        "from": frm or MISSING_FROM,
        "to": to,
        "msg": msg[:140],
        "at": str(jd.get("ts") or jd.get("at") or ""),
    }


def build_recent_team_bus(limit: int = 15) -> list[dict]:
    if not HUB_JSONL.is_file():
        return []
    lines = HUB_JSONL.read_text(encoding="utf-8", errors="replace").splitlines()[-limit:]
    parsed = []
    for ln in lines:
        if not ln.strip():
            continue
        try:
            parsed.append(json.loads(ln))
        except Exception:  # noqa: BLE001
            continue
    parsed.reverse()
    need_lookup = any(
        not (jd.get("from") or jd.get("by") or jd.get("sender")) for jd in parsed
    )
    log_index = _load_team_log_index() if need_lookup else {}
    notice_senders = _load_notice_senders() if need_lookup else {}
    ask_cache: dict = {}

    def _ask_lookup(qid: str) -> str:
        if not str(qid).startswith("q_"):
            return ""
        if qid not in ask_cache:
            ask_cache[qid] = _redis("HGET", "team:ask:" + qid, "from").strip()
        return ask_cache[qid]

    return [
        normalize_bus_item(jd, log_index=log_index, notice_senders=notice_senders, ask_lookup=_ask_lookup)
        for jd in parsed
    ]


def build_board(out: dict) -> list[str]:
    qc = out.get("queue_counts", {}).get("data", {})
    pm = out.get("psi_mem", {}).get("data", {})
    ip = out.get("in_progress", []) or []
    # 261227 STATUS_PARSE_FAIL_GUARD_V1(=0 롤백): 조회 실패·결측을 0으로 표시하지 않고 ?(조회 실패)로
    if os.getenv("STATUS_PARSE_FAIL_GUARD_V1", "1").strip() != "0":
        _qr = out.get("queue_counts") if isinstance(out.get("queue_counts"), dict) else {}
        _pr = out.get("psi_mem") if isinstance(out.get("psi_mem"), dict) else {}
        _q_ok = _qr.get("ok") is True and isinstance(_qr.get("data"), dict)
        qc = _qr.get("data") if _q_ok else {}
        pm = _pr.get("data") if isinstance(_pr.get("data"), dict) else {}
        def _g(v, default="?"):
            return v if isinstance(v, (int, float)) and not isinstance(v, bool) else default
        _q_vals = [_g(qc.get(k)) for k in ("대기", "진행중", "보류", "완료")]
        _q_suffix = "" if _q_ok else " (조회 실패)"
        _cpu_txt = _g((pm.get("psi_some_avg10") or {}).get("cpu"))
        _mem_kb = pm.get("mem_available_kb")
        _mem_txt = ("%dMB" % (int(_mem_kb) // 1024)) if (isinstance(_mem_kb, (int, float)) and not isinstance(_mem_kb, bool)) else "?MB"
    else:
        _q_vals = [qc.get('대기','?'), qc.get('진행중','?'), qc.get('보류','?'), qc.get('완료','?')]
        _q_suffix = ""
        _cpu_txt = pm.get('psi_some_avg10',{}).get('cpu','?')
        _mem_txt = "%dMB" % (int(pm.get('mem_available_kb',0))//1024)
    lines = [
        f"# 📋 N100 오늘의 공통 상황판 ({out.get('generated_at')})",
        f"- **큐**: 대기 {_q_vals[0]} · 진행중 {_q_vals[1]} · 보류 {_q_vals[2]} · 완료 {_q_vals[3]}{_q_suffix}",
        f"- **부하/메모리**: CPU some {_cpu_txt}% · 가용메모리 {_mem_txt}",
        "- **진행중 담당**: " + (", ".join(f"{x.get('id','?')}({x.get('assignee') or x.get('owner') or '?'})" for x in ip[:8]) or "없음"),
        "- **최근 완료 5건**: " + ", ".join(x["file"][:35] for x in out.get("recent_done_5", [])[:5]),
        "- **막힌 티켓 5건**: " + (", ".join(x[:35] for x in out.get("recent_blocked_5", [])[:5]) or "없음"),
        "- **최근 사내연락망 5건**:",
    ]
    for b in out.get("recent_team_bus_15", [])[:5]:
        lines.append(f"  - [{b.get('from','?')}→{b.get('to','?')}] {b.get('msg','')[:70]}")
    return lines[:20]


def build_snapshot(dry_run: bool = False) -> dict:
    tok = _read_token()
    out: dict = {"generated_at": _now_iso()}
    for act in ("queue_counts", "psi_mem", "core_lock_status"):
        out[act] = _diag(tok, act)

    done_files = sorted((QBASE / "완료").rglob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)[:5]
    out["recent_done_5"] = [
        {"file": p.name,
         "mtime": datetime.datetime.fromtimestamp(p.stat().st_mtime).strftime("%m-%d %H:%M")}
        for p in done_files
    ]

    # Detailed completion receipt markdown for Gemini/Codex cross-review
    md_lines = [f"# N100 최근 완료 영수증 ({out['generated_at']})", ""]
    for df in done_files:
        txt = df.read_text(encoding="utf-8", errors="replace")
        tail = txt[-700:] if len(txt) > 700 else txt
        md_lines.append(f"## {df.name}")
        md_lines.append(tail.strip())
        md_lines.append("")
    if not dry_run:
        _write_out(OUT_RECEIPT, "\n".join(md_lines))

    wait_files = sorted((QBASE / "대기").glob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)[:30]
    blocked = []
    for wf in wait_files:
        head = wf.read_text(encoding="utf-8", errors="replace")[:700]
        if 'ready: "false"' in head or "ready: false" in head:
            blocked.append(wf.name)
        if len(blocked) >= 5:
            break
    out["recent_blocked_5"] = blocked

    workers_summary = {}
    if WORKER_STATUS.is_dir():
        for wf in sorted(WORKER_STATUS.glob("*.json")):
            try:
                wd = json.loads(wf.read_text(encoding="utf-8"))
                workers_summary[wf.stem] = {
                    "status": wd.get("status"),
                    "role": wd.get("role", "executor"),
                    "ticket": wd.get("ticket", wd.get("current_ticket", "")),
                }
            except Exception:  # noqa: BLE001
                pass
    out["team_workers"] = workers_summary

    # 261227-BOTTLENECK-4-FIX ①: 진행중 일감 + 담당자 1칸
    try:
        out["in_progress"] = build_in_progress()
        out["in_progress_count"] = len(out["in_progress"])
    except Exception as e:  # noqa: BLE001
        out["in_progress"] = []
        out["in_progress_count"] = 0
        out["in_progress_err"] = str(e)[:80]

    # 261227-BOTTLENECK-4-FIX ③: recent_team_bus_15 실제 스키마 매핑
    try:
        out["recent_team_bus_15"] = build_recent_team_bus()
    except Exception as e:  # noqa: BLE001
        out["recent_team_bus_err"] = str(e)[:80]

    # 261227 ZERO_TOKEN_POLL_REPLACE_V1 ③: 8대 결정론 지표(롤백 =0)
    if _ztpr_on():
        try:
            out["ops_8_indicators"] = build_ops_8_indicators()
        except Exception as e:  # noqa: BLE001
            out["ops_8_indicators"] = {"ok": False, "error": str(e)[:120]}
    if not dry_run:
        _write_out(OUT_BOARD, "\n".join(build_board(out)))
        _write_out(OUT_JSON, json.dumps(out, ensure_ascii=False, indent=2))
    # 261227-TOOLS-81-100-TOP6-WIRE #95: 대형 스냅샷(실측 21KB)의 슬림 사본을 jq 스트리밍 필터로 만든다.
    if (not dry_run) and os.environ.get("JSON_SLIM_WIRE_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
        try:
            import json_slim as _json_slim
            _json_slim.slim_file(str(OUT_JSON), jq_filter=_SNAP_SLIM_JQ, out_path=str(OUT_SLIM))
        except Exception:
            pass
    # 261227 WAVE3 T33: 같은 시각 스냅샷 일관성 체크(시각 일치·카운트 항등식·신선도).
    #   롤백 WAVE3_SNAPSHOT_CONSISTENCY_V1=0 → 이 블록만 건너뛴다(원본 스냅샷 구조 그대로).
    if os.environ.get("WAVE3_SNAPSHOT_CONSISTENCY_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
        try:
            import combo_wave3_loops as _w3
            out["consistency"] = _w3.snapshot_consistency()
            if not dry_run:
                _write_out(OUT_JSON, json.dumps(out, ensure_ascii=False, indent=2))
        except Exception as e:  # noqa: BLE001
            out["consistency"] = {"ok": False, "error": str(e)[:120]}
    return out


def main() -> int:
    dry = "--dry-run" in sys.argv[1:]
    out = build_snapshot(dry_run=dry)
    payload = {
        "generated_at": out.get("generated_at"),
        "in_progress_count": out.get("in_progress_count"),
        "recent_team_bus_15": len(out.get("recent_team_bus_15", [])),
        "bus_missing_from": sum(1 for b in out.get("recent_team_bus_15", []) if b.get("from") == MISSING_FROM),
        "recent_team_bus_err": out.get("recent_team_bus_err", ""),
        "consistency_ok": (out.get("consistency") or {}).get("ok"),
        "consistency_mismatches": (out.get("consistency") or {}).get("mismatches", []),
        "dry_run": dry,
        "ops_8_indicators": out.get("ops_8_indicators"),
    }
    print(json.dumps(payload, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
