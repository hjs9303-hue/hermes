#!/usr/bin/env python3
"""N100 5분 정리 주기용 0토큰 무인 큐 자동 치유 (2026-12-18)."""
import json
import os
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
WAIT = BASE / "대기"
HOLD = BASE / "보류"
DONE = BASE / "완료"

def extract_file_cautions(target_file: str, done_dir: Path = DONE, hold_dir: Path = HOLD, limit: int = 2) -> list[str]:
    """261219-Z02: target_file과 연결된 최근 반납·보류·완료 교훈 중 핵심 주의사항 최대 2줄을 0토큰 추출."""
    tf = (target_file or "").strip().strip('"\'')
    if not tf or tf in ("없음", "미지정"):
        return []
    tf_base = Path(tf).name
    cautions: list[str] = []
    seen: set[str] = set()

    candidates = []
    if hold_dir.exists():
        candidates.extend([("보류", x) for x in sorted(hold_dir.rglob("*.md"), key=lambda m: m.stat().st_mtime, reverse=True)[:40]])
    if done_dir.exists():
        candidates.extend([("완료", x) for x in sorted(done_dir.rglob("*.md"), key=lambda m: m.stat().st_mtime, reverse=True)[:80]])

    pat_reason = re.compile(
        r"^(?:[-*]\s*)?(?:\*\*)?(hold_reason|blocked_reason|gate_reason|거절\s*이유|반납\s*사유|실패\s*모양|다시\s*쓸\s*것|교훈\s*한\s*줄|주의)(?:\*\*)?\s*[:：]\s*(.+)$",
        re.M,
    )
    _skip_bp = (
        "같은 일이 오면 이 티켓의 과정과 증거 자리를 먼저 읽는다",
        "다음 일은 이 보고서",
        "없었음, 막힌 자리가 기록되지 않아",
    )
    for src_kind, fp in candidates:
        if len(cautions) >= limit:
            break
        if fp.name.startswith(".") or ".bak" in fp.name:
            continue
        try:
            body = fp.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        head = body[:1800]
        if tf not in head and tf_base not in head:
            continue
        tid_m = re.search(r"^id:\s*([^\n]+)", head, re.M)
        tid = tid_m.group(1).strip().strip("\"'") if tid_m else fp.stem[:24]
        for m in pat_reason.finditer(body):
            raw_line = m.group(0)
            if "〔자동 채움〕" in raw_line or "[자동 채움]" in raw_line:
                continue
            label = m.group(1).strip()
            val = re.sub(r"\s+", " ", m.group(2).replace("(자동추출)", "")).strip().strip('"\'')
            if not val or val in ("없음", "-", "none", "null", "미확인", "없었음") or len(val) < 4:
                continue
            if any(val.startswith(bp) for bp in _skip_bp):
                continue
            line = f"[{src_kind}/{tid}] {label}: {val[:110]}"
            norm = val[:40]
            if norm not in seen:
                seen.add(norm)
                cautions.append(line)
                break
    try:
        cautions = byproduct_cautions(tf, limit=limit) + cautions
    except Exception:
        pass
    return cautions[:limit]


def extract_done_lessons(target_file: str, done_dir: Path = DONE, limit: int = 2) -> list[str]:
    """261219-Q91 (2): 동일 target_file 최근 완료 티켓에서 쓸모 있는 교훈 최대 2줄을 0토큰 추출."""
    tf = (target_file or "").strip().strip('"\'')
    if not tf or tf in ("없음", "미지정"):
        return []
    tf_base = Path(tf).name
    if not done_dir.exists():
        return []
    pat = re.compile(
        r"^(?:[-*·]\s*)?(?:\*\*)?(?:다시\s*쓸\s*것|교훈(?:\s*한\s*줄)?|재사용|주의\s*사항|실패\s*모양)(?:\*\*)?\s*[:：]\s*(.+)$",
        re.M,
    )
    _bp = (
        "같은 일이 오면 이 티켓의 과정과 증거 자리를 먼저 읽는다",
        "다음 일은 이 보고서",
        "없었음, 막힌 자리가 기록되지 않아",
    )
    out: list[str] = []
    seen: set[str] = set()
    for fp in sorted(done_dir.rglob("*.md"), key=lambda m: m.stat().st_mtime, reverse=True)[:80]:
        if len(out) >= limit:
            break
        if fp.name.startswith(".") or ".bak" in fp.name:
            continue
        try:
            body = fp.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        head = body[:2000]
        if tf not in head and tf_base not in head:
            continue
        tid_m = re.search(r"^id:\s*([^\n]+)", head, re.M)
        tid = tid_m.group(1).strip().strip("\"'") if tid_m else fp.stem[:24]
        for m in pat.finditer(body):
            if "〔자동 채움〕" in m.group(0) or "[자동 채움]" in m.group(0):
                continue
            val = re.sub(r"\s+", " ", m.group(1).replace("(자동추출)", "")).strip().strip('"\'')
            if len(val) < 15 or val.startswith(("없음", "없었음", "미확인")):
                continue
            if any(val.startswith(b) for b in _bp):
                continue
            norm = val[:40]
            if norm not in seen:
                seen.add(norm)
                out.append(f"[완료교훈/{tid}] {val[:120]}")
                break
    return out[:limit]


PATTERNS_JSON = Path.home() / ".hermes/templates/patterns_30.json"

def recommend_patterns(text="", target_file="", limit=2):
    """261219-P31: 티켓 성격에 맞는 코딩 패턴 30선 번호를 0토큰으로 추천한다.
    카탈로그(patterns_30.json)가 없으면 빈 값 — 사전문맥 조립을 막지 않는다."""
    try:
        pats = json.loads(PATTERNS_JSON.read_text(encoding="utf-8")).get("patterns") or []
    except Exception:
        return []
    hay = (str(text or "")[:2000] + " " + str(target_file or "")).lower()
    scored = []
    for i, p in enumerate(pats, 1):
        score = 0
        for word in re.split(r"[^0-9a-z가-힣]+", p.get("name","").lower()):
            if len(word) >= 2 and word in hay:
                score += 3
        for word in re.split(r"[^0-9a-z가-힣]+", p.get("when","").lower()):
            if len(word) >= 3 and word in hay:
                score += 1
        pid = str(p.get("id",""))
        if pid.startswith("js-") and any(x in hay for x in (".js", ".html", "화면", "버튼", "모듈")):
            score += 1
        if pid.startswith("py-") and ".py" in hay:
            score += 1
        if score:
            scored.append((-score, i, p))
    scored.sort()
    return [f"P{i:02d} {p.get('name','')}" for _, i, p in scored[:limit]]


MESH_STATE = Path("/home/fred9303/.hermes/state/dependency_mesh.json")


def mesh_context_lines(target_file="", project="", text=""):
    """261219-889 (Z02 후속): 지식 그물망 인덱스에서 [관련 조사지도 + 영향 파일 + 최근 교훈]과
    고아 티켓·누락 후속 수를 0토큰으로 뽑는다. 그물망 파일이 없으면 빈 값."""
    try:
        m = json.loads(MESH_STATE.read_text(encoding="utf-8"))
    except Exception:
        return [], ""
    files = m.get("files") or {}
    tf = str(target_file or "").strip().strip('"\'')
    base = Path(tf).name if tf and tf not in ("없음", "미지정") else ""
    cand = []
    if base:
        for key, node in files.items():
            if key == tf or key.split("/")[-1] == base or base in key:
                cand.append(node)
    if not cand and text:
        head = text[:1500]
        for key, node in files.items():
            k = key.split("/")[-1]
            if len(k) > 4 and k in head:
                cand.append(node)
    cand.sort(key=lambda n: -(n.get("score") or 0))
    maps, affected, lessons, tickets = [], [], [], []
    for n in cand[:3]:
        maps.extend(n.get("maps") or [])
        affected.extend(n.get("affected") or [])
        lessons.extend(n.get("lessons") or [])
        tickets.extend(n.get("active_tickets") or [])
    def _uniq(xs, n):
        out = []
        for x in xs:
            if x and x not in out:
                out.append(x)
        return out[:n]
    lines = []
    mg = _uniq(maps, 3)
    af = _uniq(affected, 6)
    ls = _uniq(lessons, 2)
    tk = _uniq(tickets, 4)
    if mg:
        lines.append("지식그물망 조사지도: " + " / ".join(str(x)[:-3] if str(x).endswith(".md") else str(x) for x in mg))
    if af:
        lines.append("지식그물망 영향 파일: " + ", ".join(str(x) for x in af))
    if ls:
        lines.append("지식그물망 최근 교훈: " + " / ".join(str(x)[:120] for x in ls))
    if tk:
        lines.append("지식그물망 연결 활성 티켓: " + ", ".join(str(x) for x in tk))
    st = m.get("stats") or {}
    glob = "고아 티켓 %d · 누락 후속 %d · 그물망 %s" % (
        st.get("orphan_tickets", 0), st.get("missing_followups", 0), (m.get("generated_at") or "")[:16])
    return lines, glob



def release_stale_file_locks(wait_dir=WAIT, now=None, max_age=7200):
    """261219-ZT06: 2시간 넘게 파일 잠금·충돌로 막힌 대기 티켓의 비본질 잠금만 푼다.
    결정·비밀번호·삭제·구매·키 발급·보안 건과 미래 resume_after 건은 건드리지 않는다."""
    now = time.time() if now is None else now
    sens = ("결정", "비밀번호", "삭제", "구매", "결제", "키 발급", "키발급", "보안", "승인")
    released = []
    if not Path(wait_dir).exists():
        return released
    for f in sorted(Path(wait_dir).glob("*.md")):
        try:
            if now - f.stat().st_mtime < max_age:
                continue
            txt = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        head = txt[:2500]
        if any(k in f.name or k in head for k in sens):
            continue
        if re.search(r"^decision_owner:\s*\S", head, re.M):
            continue
        m = re.search(r'^resume_after:\s*"?(\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2})?)', head, re.M)
        if m:
            try:
                fmt = "%Y-%m-%d %H:%M" if len(m.group(1)) > 10 else "%Y-%m-%d"
                if time.mktime(time.strptime(m.group(1).replace("T", " "), fmt)) > now:
                    continue
            except Exception:
                pass
        lockish = re.search(r"^(file_lock|lock_owner|locked_by):\s*\S", head, re.M) or \
            re.search(r"^(blocked_reason|gate_reason):.*(잠금|충돌|데드락|deadlock|file_lock)", head, re.M | re.I)
        if not lockish:
            continue
        nt = txt
        for key in ("file_lock", "lock_owner", "locked_by", "blocked_reason", "gate_reason", "blocked_at"):
            nt = re.sub(rf"^{key}:.*\n", "", nt, flags=re.M)
        if re.search(r"^ready:", nt, re.M):
            nt = re.sub(r"^ready:.*$", 'ready: "true"', nt, count=1, flags=re.M)
        nt += "\n- 261219-ZT06: 2시간 묵은 파일 잠금·충돌 자동 해제 (0토큰 정리 주기)\n"
        f.write_text(nt, encoding="utf-8")
        released.append(f.name)
    return released


def auto_unhold_due(hold_dir=HOLD, wait_dir=WAIT, now=None, limit=5):
    """261221-SH-UNHOLD1: resume_after 도래+선행 완료 보류만 대기로 자동 복귀.
    SH_AUTO_UNHOLD=0 이면 끈다. 사람결정·민감·대기상한(50) 건은 건드리지 않는다."""
    if os.environ.get("SH_AUTO_UNHOLD", "1") == "0":
        return []
    now = time.time() if now is None else now
    hold_dir, wait_dir = Path(hold_dir), Path(wait_dir)
    if not hold_dir.exists() or (wait_dir.exists() and len(list(wait_dir.glob("*.md"))) >= 50):
        return []
    moved = []
    for f in sorted(hold_dir.rglob("*.md")):
        if len(moved) >= limit:
            break
        try:
            txt = f.read_text(encoding="utf-8", errors="ignore")
        except Exception:
            continue
        head = txt[:2500]
        if not re.search(r'^ready:\s*"?(?:false|0|no|n)"?\s*$', head, re.M | re.I):
            continue
        m = re.search(r'^resume_after:\s*"?(\d{4}-\d{2}-\d{2}(?:[ T]\d{2}:\d{2})?)', head, re.M)
        if not m:
            continue
        try:
            fmt = "%Y-%m-%d %H:%M" if len(m.group(1)) > 10 else "%Y-%m-%d"
            if time.mktime(time.strptime(m.group(1).replace("T", " "), fmt)) > now:
                continue
        except Exception:
            continue
        if re.search(r"^decision_owner:\s*\S", head, re.M) or re.search(r'^wait_human:\s*"?(?:true|1)', head, re.M | re.I):
            continue
        hr = re.search(r"^hold_reason:\s*(.+)$", head, re.M)
        if hr and any(k in hr.group(1) for k in ("사람", "결정", "승인", "비밀번호", "결제", "보안")):
            continue
        deps = []
        dm = re.search(r"^depends_on:\s*(.+)$", head, re.M)
        if dm:
            deps = re.findall(r"[0-9]{6}-[A-Za-z0-9_-]+", dm.group(1))
        def _done(dep):
            return any(next((BASE / d).rglob("*" + dep + "*.md"), None) is not None for d in ("완료", "취소") if (BASE / d).exists())
        if deps and not all(_done(d) for d in deps):
            continue
        if (wait_dir / f.name).exists():
            continue
        nt = txt
        for key in ("hold_reason", "resume_after", "blocked_reason", "gate_reason"):
            nt = re.sub(rf"^{key}:.*\n", "", nt, flags=re.M)
        nt = re.sub(r"^ready:.*$", 'ready: "true"', nt, count=1, flags=re.M)
        nt = re.sub(r"^status:.*$", 'status: "대기"', nt, count=1, flags=re.M)
        nt = re.sub(r"^claimed_by:.*$", 'claimed_by: ""', nt, count=1, flags=re.M)
        nt = re.sub(r"^claimed_at:.*$", 'claimed_at: ""', nt, count=1, flags=re.M)
        nt += "\n- 261221-SH-UNHOLD1: resume_after 도래·선행 완료 확인으로 보류→대기 자동 복귀 (0토큰)\n"
        wait_dir.mkdir(parents=True, exist_ok=True)
        (wait_dir / f.name).write_text(nt, encoding="utf-8")
        f.unlink()
        moved.append(f.name)
    return moved


def runbook_check(nas="/mnt/nas_10tb", wal_dir=None, disk_path="/", wal_limit=100*1024*1024):
    """261220-RUN1: 핵심 장애 4종 드라이런 탐지(삭제·TRUNCATE·락해제 실행 없음)."""
    import shutil as _sh
    wal_dir = Path(wal_dir) if wal_dir else Path.home() / ".hermes/state"
    wal_big = []
    if wal_dir.exists():
        for f in wal_dir.glob("*.db-wal"):
            try:
                if f.stat().st_size > wal_limit:
                    wal_big.append(f.name)
            except OSError:
                pass
    try:
        du = _sh.disk_usage(disk_path); disk_pct = round(du.used * 100 / du.total, 1) if du.total else 0
    except OSError:
        disk_pct = -1
    return {"nas_ok": Path(nas).is_mount(), "wal_big": wal_big,
            "stale_lock_candidates": sum(1 for _ in Path("/tmp").glob("qb_*.lock")),
            "disk_pct": disk_pct, "disk_alert": disk_pct >= 90, "dry_run": True}


# ==== 261220-BYP1 작업 부산물 3종 복리연동 (영수증·교훈·색인후보) ====
# 새 스크립트·데몬 0개. 저장소 state/byproducts.jsonl, BYPRODUCT_SYNC=0 즉시 OFF.
import hashlib as _bp_hashlib
import gzip as _bp_gzip
BYPRODUCT_STORE = Path.home() / '.hermes/state/byproducts.jsonl'
BYPRODUCT_ARCHIVE = Path.home() / '.hermes/state/archive/byproducts'
_BP_SECRET_RE = re.compile(r'(sk-[A-Za-z0-9]{16,}|ghp_[A-Za-z0-9]{16,}|xox[bap]-|AKIA[0-9A-Z]{16}|-----BEGIN|password\s*[:=]|api[_-]?key\s*[:=]|secret\s*[:=]|token\s*[:=]\s*\S{12,}|client_secret)', re.I)
_BP_PRIVATE_RE = re.compile(r'(개인|비공개|private|superseded_by|dup_of)', re.I)

def _bp_enabled():
    return os.environ.get('BYPRODUCT_SYNC', '1') != '0'

def _bp_sig(kind, target_file, summary):
    raw = '%s|%s|%s' % (kind, target_file or '', (summary or '')[:100])
    return _bp_hashlib.sha256(raw.encode('utf-8')).hexdigest()[:12]

def _bp_load(store=None):
    store = Path(store) if store else BYPRODUCT_STORE
    rows = []
    try:
        for line in store.read_text(encoding='utf-8', errors='ignore').splitlines():
            if line.strip():
                try:
                    rows.append(json.loads(line))
                except Exception:
                    pass
    except OSError:
        pass
    return rows

def _bp_save(rows, store=None):
    store = Path(store) if store else BYPRODUCT_STORE
    store.parent.mkdir(parents=True, exist_ok=True)
    tmp = store.with_suffix('.jsonl.tmp')
    tmp.write_text(''.join(json.dumps(r, ensure_ascii=False) + chr(10) for r in rows), encoding='utf-8')
    tmp.replace(store)

def record_byproduct(kind, ticket_id, summary, target_file='', evidence='', rollback_path=None, store=None, now=None):
    if kind not in ('receipt', 'lesson', 'index_candidate'):
        return {'status': 'bad_kind', 'kind': kind}
    if not _bp_enabled():
        return {'status': 'off'}
    summary = re.sub(r'\s+', ' ', str(summary or '')).strip()[:100]
    if not summary:
        return {'status': 'empty'}
    if _BP_SECRET_RE.search(summary) or _BP_SECRET_RE.search(str(evidence or '')):
        return {'status': 'blocked_secret'}
    if _BP_PRIVATE_RE.search(summary):
        return {'status': 'blocked_private'}
    now = float(now) if now else time.time()
    sig = _bp_sig(kind, target_file, summary)
    rows = _bp_load(store)
    for r in rows:
        if r.get('sig_hash') == sig and now - float(r.get('last_epoch') or r.get('ts_epoch') or 0) <= 7 * 86400:
            r['count'] = int(r.get('count') or 1) + 1
            r['last_ts'] = datetime.fromtimestamp(now).isoformat(timespec='seconds')
            r['last_epoch'] = now
            _bp_save(rows, store)
            return {'status': 'dedup', 'sig_hash': sig, 'count': r['count']}
    rows.append({'ts': datetime.fromtimestamp(now).isoformat(timespec='seconds'), 'ts_epoch': now,
        'last_epoch': now, 'last_ts': datetime.fromtimestamp(now).isoformat(timespec='seconds'),
        'ticket_id': str(ticket_id or ''), 'kind': kind, 'target_file': str(target_file or ''),
        'sig_hash': sig, 'summary_1line': summary, 'evidence': str(evidence or '')[:120],
        'ttl_days': 30, 'rollback_path': rollback_path, 'count': 1})
    _bp_save(rows, store)
    return {'status': 'recorded', 'sig_hash': sig, 'count': 1}

def record_receipt(ticket_id, summary, target_file='', evidence='', **kw):
    return record_byproduct('receipt', ticket_id, summary, target_file, evidence, **kw)

def record_lesson(ticket_id, summary, target_file='', evidence='', **kw):
    return record_byproduct('lesson', ticket_id, summary, target_file, evidence, **kw)

def index_byproduct(ticket_id, summary, target_file='', evidence='', **kw):
    return record_byproduct('index_candidate', ticket_id, summary, target_file, evidence, **kw)

def byproduct_cautions(target_file, limit=2, store=None):
    tf = Path(str(target_file or '')).name
    if not tf:
        return []
    out = []
    for r in reversed(_bp_load(store)):
        if r.get('kind') == 'lesson' and Path(str(r.get('target_file') or '')).name == tf:
            out.append('[부산물교훈/%s] %s (x%d)' % (r.get('ticket_id', ''), r.get('summary_1line', ''), int(r.get('count') or 1)))
            if len(out) >= limit:
                break
    return out

def archive_old_byproducts(days=30, store=None, archive_root=None, now=None):
    if not _bp_enabled():
        return {'status': 'off', 'archived': 0}
    now = float(now) if now else time.time()
    rows = _bp_load(store)
    old = [r for r in rows if now - float(r.get('ts_epoch') or now) > days * 86400]
    keep = [r for r in rows if now - float(r.get('ts_epoch') or now) <= days * 86400]
    if not old:
        return {'status': 'ok', 'archived': 0, 'kept': len(keep)}
    root = Path(archive_root) if archive_root else BYPRODUCT_ARCHIVE
    dst_dir = root / datetime.fromtimestamp(now).strftime('%Y-%m')
    dst_dir.mkdir(parents=True, exist_ok=True)
    dst = dst_dir / ('byproducts_%s.jsonl.gz' % datetime.fromtimestamp(now).strftime('%Y%m%d_%H%M%S'))
    with _bp_gzip.open(dst, 'wt', encoding='utf-8') as fh:
        for r in old:
            fh.write(json.dumps(r, ensure_ascii=False) + chr(10))
    _bp_save(keep, store)
    return {'status': 'ok', 'archived': len(old), 'kept': len(keep), 'archive': str(dst)}

def sync_byproducts_from_done(done_dir=None, limit=50, store=None):
    if not _bp_enabled():
        return {'status': 'off'}
    done_dir = Path(done_dir) if done_dir else DONE
    stats = {'receipt': 0, 'lesson': 0, 'index_candidate': 0, 'dedup': 0, 'blocked': 0}
    def _fm(head, key):
        m = re.search(r'(?m)^%s:\s*"?([^"\n]+)' % key, head)
        return m.group(1).strip().strip(chr(34)) if m else ''
    def _tally(kind, r):
        stats[kind if r['status'] == 'recorded' else ('dedup' if r['status'] == 'dedup' else 'blocked')] += 1
    try:
        files = sorted(done_dir.rglob('*.md'), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
    except OSError:
        files = []
    for fp in files:
        if '.bak' in fp.name:
            continue
        try:
            head = fp.read_text(encoding='utf-8', errors='ignore')[:2000]
        except OSError:
            continue
        tid, title, target = _fm(head, 'id'), _fm(head, 'title'), _fm(head, 'target_file')
        if not tid or not title:
            continue
        _tally('receipt', record_receipt(tid, title, target_file=target, evidence='done_ticket', store=store))
        _tally('index_candidate', index_byproduct(tid, title, target_file=target, evidence='done_ticket', store=store))
    try:
        holds = sorted(HOLD.rglob('*.md'), key=lambda p: p.stat().st_mtime, reverse=True)[:limit]
    except OSError:
        holds = []
    for fp in holds:
        if '.bak' in fp.name:
            continue
        try:
            head = fp.read_text(encoding='utf-8', errors='ignore')[:2000]
        except OSError:
            continue
        tid = _fm(head, 'id')
        reason = _fm(head, 'hold_reason') or _fm(head, 'blocked_reason')
        if not tid or not reason or reason in ('없음', '-'):
            continue
        _tally('lesson', record_lesson(tid, reason, target_file=_fm(head, 'target_file'), evidence='hold_ticket', store=store))
    stats['archive'] = archive_old_byproducts(store=store)
    stats['status'] = 'ok'
    return stats

def _test_byproduct():
    import tempfile
    td = Path(tempfile.mkdtemp()); store = td / 'byproducts.jsonl'
    r1 = record_receipt('T-1', '합성 영수증', target_file='zero_routines.py', store=store)
    r2 = record_receipt('T-1', '합성 영수증', target_file='zero_routines.py', store=store)
    r3 = record_lesson('T-2', 'api_key=abcd1234abcd1234 노출', store=store)
    r4 = record_lesson('T-3', '같은 파일 반납 반복', target_file='zero_routines.py', store=store)
    os.environ['BYPRODUCT_SYNC'] = '0'
    r5 = record_receipt('T-4', '꺼짐 확인', store=store)
    del os.environ['BYPRODUCT_SYNC']
    record_receipt('T-5', '오래된 영수증', store=store, now=time.time() - 31 * 86400)
    arch = archive_old_byproducts(store=store, archive_root=td / 'archive')
    rows = _bp_load(store)
    ok = (r1['status'] == 'recorded' and r2['status'] == 'dedup' and r2['count'] == 2
        and r3['status'] == 'blocked_secret' and r4['status'] == 'recorded'
        and r5['status'] == 'off' and arch['archived'] == 1 and len(rows) == 2
        and bool(byproduct_cautions('zero_routines.py', store=store)))
    print(json.dumps({'ok': ok, 'r2': r2, 'r3': r3, 'r5': r5, 'archive': arch, 'rows': len(rows)}, ensure_ascii=False))
    return 0 if ok else 1

def _read_load1() -> float:
    try:
        return float(Path("/proc/loadavg").read_text(encoding="utf-8").split()[0])
    except Exception:
        try:
            return float(os.getloadavg()[0])
        except Exception:
            return 0.0


def max_llm_concurrency(load1=None) -> int:
    """261222-BLIND-2-DAGCAP: 4코어 N100 LLM 동시성 상한 (DAG_INVERT_V1=0 시 즉시 OFF)."""
    if os.environ.get("DAG_INVERT_V1", "1") == "0":
        return 2
    import math
    l1 = _read_load1() if load1 is None else float(load1)
    if l1 >= 9.0:
        return 0
    return max(1, min(2, math.floor(4.0 - l1 * 0.4)))


_SIMPLE_DAG_KINDS = {"aggregate", "move", "regex", "집계", "이동", "정규식"}


def run_dag_first(task_kind="", dag_fn=None, llm_fn=None, load1=None, **kwargs):
    """261222-BLIND-2-DAGCAP: 결정론적 DAG(rc=0) 우선, rc=1/2 모호·예외 시에만 상한 확인 후 LLM 단발 호출."""
    if os.environ.get("DAG_INVERT_V1", "1") == "0":
        res = llm_fn(**kwargs) if callable(llm_fn) else None
        return {"status": "off", "mode": "off", "rc": None, "max_llm": max_llm_concurrency(load1=load1), "result": res}

    rc = 0
    dag_res = None
    if callable(dag_fn):
        try:
            out = dag_fn(**kwargs)
            if isinstance(out, tuple) and len(out) == 2 and isinstance(out[0], int):
                rc, dag_res = out[0], out[1]
            elif isinstance(out, dict) and "rc" in out:
                rc, dag_res = int(out["rc"]), out
            elif isinstance(out, int):
                rc, dag_res = out, None
            else:
                rc, dag_res = 0, out
        except Exception as e:
            rc, dag_res = 2, {"error": str(e)[:160]}
    elif str(task_kind).strip().lower() in _SIMPLE_DAG_KINDS:
        rc, dag_res = 0, {"kind": task_kind, "handled": "dag"}
    else:
        rc, dag_res = 1, {"kind": task_kind, "reason": "no_dag_fn"}

    cap = max_llm_concurrency(load1=load1)
    if rc == 0:
        return {"status": "dag_done", "mode": "dag", "rc": 0, "max_llm": cap, "result": dag_res}

    if cap <= 0:
        return {"status": "llm_blocked_high_load", "mode": "dag_only", "rc": rc, "max_llm": 0, "result": dag_res}

    llm_res = llm_fn(**kwargs) if callable(llm_fn) else None
    return {"status": "llm_called", "mode": "llm_fallback", "rc": rc, "max_llm": cap, "dag_result": dag_res, "result": llm_res}


# 261220-161: 입구 인자 빈틈 — --help/오타 인자가 본문 치유(티켓 이동·알림·잠금 해제)를 돌리지 않게 먼저 가른다
_TEST_FLAGS = ("--test-caution", "--test-pattern", "--test-mesh", "--test-unhold", "--test-runbook", "--test-byproduct", "--byproduct-sync", "--test-dagcap")
_ARGV = sys.argv[1:]
# 261220-IMP1 (2026-12-22 keyring_4): zero_status_chain.py 가 ["--once"] 로 부른다. 이 스크립트는
# 원래 "인자 없이 실행 = 본문 1회" 구조라 --once 는 같은 뜻인데, 261220-161 입구 가드가 이를
# 오타 인자로 보고 exit(2) 로 끝내 10분 연쇄에서 로테이션·청소가 통째로 안 돌았다
# (실측: 다리_접근기록.jsonl 08:02 이후 46MB, 로테이션 0회). 뜻이 같은 인자만 조용히 받는다.
_NOOP_FLAGS = ("--once",)
_ARGV = [a for a in _ARGV if a not in _NOOP_FLAGS]
if _ARGV and not any(_t in _ARGV for _t in _TEST_FLAGS):
    if any(_a in ("-h", "--help") for _a in _ARGV):
        print("사용법: auto_queue_self_heal.py [-h|--help] [--test-caution [파일] | --test-pattern [문구] [파일] | --test-mesh [파일]]")
        print("  인자 없이 실행하면 큐 자동 치유 본문이 돕니다(정기 5분 회차).")
        sys.exit(0)
    print("알 수 없는 인자: " + " ".join(_ARGV), file=sys.stderr)
    print("사용법은 --help 를 보세요. (오타 인자로 치유 본문을 돌리지 않습니다)", file=sys.stderr)
    sys.exit(2)





if "--test-byproduct" in sys.argv:
    sys.exit(_test_byproduct())

if "--byproduct-sync" in sys.argv:
    print(json.dumps(sync_byproducts_from_done(), ensure_ascii=False))
    sys.exit(0)

if "--test-runbook" in sys.argv:
    import tempfile
    _td = Path(tempfile.mkdtemp()); (_td / "x.db-wal").write_bytes(b"x" * 2048)
    _r = runbook_check(nas=str(_td), wal_dir=_td, disk_path=str(_td), wal_limit=1024)
    _r2 = runbook_check()
    print(json.dumps({"synthetic": _r, "live": _r2}, ensure_ascii=False))
    sys.exit(0 if _r["wal_big"] == ["x.db-wal"] and _r["dry_run"] and _r2["nas_ok"] else 1)

if "--test-unhold" in sys.argv:
    import tempfile
    _td = Path(tempfile.mkdtemp()); _h = _td / "보류"; _w = _td / "대기"; _h.mkdir(); _w.mkdir()
    def _mk(name, extra):
        (_h / name).write_text('---\nid: "T1"\nstatus: "보류"\nready: "false"\n' + extra + '---\n본문\n', encoding="utf-8")
    _mk("due.md", 'resume_after: "2020-01-01"\n')
    _mk("future.md", 'resume_after: "2999-01-01"\n')
    _mk("human.md", 'resume_after: "2020-01-01"\ndecision_owner: "지우"\n')
    _mk("dep.md", 'resume_after: "2020-01-01"\ndepends_on: "261221-NOSUCHDEP"\n')
    _moved = auto_unhold_due(_h, _w)
    os.environ["SH_AUTO_UNHOLD"] = "0"; _off = auto_unhold_due(_h, _w)
    print(json.dumps({"moved": _moved, "flag_off_moved": _off, "left": sorted(x.name for x in _h.glob("*.md"))}, ensure_ascii=False))
    sys.exit(0 if _moved == ["due.md"] and _off == [] else 1)

if "--test-caution" in sys.argv:
    _idx = sys.argv.index("--test-caution")
    _tf = sys.argv[_idx + 1] if _idx + 1 < len(sys.argv) else "zero_routines.py"
    _res = extract_file_cautions(_tf)
    print(json.dumps({"target_file": _tf, "count": len(_res), "cautions": _res}, ensure_ascii=False, indent=2))
    sys.exit(0)


if "--test-pattern" in sys.argv:
    _idx = sys.argv.index("--test-pattern")
    _txt = sys.argv[_idx + 1] if _idx + 1 < len(sys.argv) else "화면 버튼 모듈"
    _tf2 = sys.argv[_idx + 2] if _idx + 2 < len(sys.argv) else ""
    print(json.dumps({"text": _txt, "target_file": _tf2, "patterns": recommend_patterns(_txt, _tf2)}, ensure_ascii=False))
    sys.exit(0)


if "--test-mesh" in sys.argv:
    _idx = sys.argv.index("--test-mesh")
    _tf = sys.argv[_idx + 1] if _idx + 1 < len(sys.argv) else "zero_routines.py"
    _ml, _mg = mesh_context_lines(_tf, "", "")
    print(json.dumps({"target_file": _tf, "lines": _ml, "globals": _mg}, ensure_ascii=False, indent=2))
    sys.exit(0)


if "--test-dagcap" in sys.argv:
    _llm_calls = []
    def _syn_llm(**kw):
        _llm_calls.append(kw)
        return {"llm": "called", "kw": kw}
    _c1 = run_dag_first(task_kind="regex", dag_fn=lambda: (0, {"matched": 3}), llm_fn=_syn_llm, load1=7.48)
    _c2 = run_dag_first(task_kind="ambiguous", dag_fn=lambda: (1, {"reason": "unclear"}), llm_fn=_syn_llm, load1=7.48)
    _c3 = run_dag_first(task_kind="exception", dag_fn=lambda: (_ for _ in ()).throw(RuntimeError("boom")), llm_fn=_syn_llm, load1=9.2)
    os.environ["DAG_INVERT_V1"] = "0"
    _c_off = run_dag_first(task_kind="regex", llm_fn=_syn_llm, load1=9.2)
    del os.environ["DAG_INVERT_V1"]
    _live_l1 = _read_load1()
    _live_cap = max_llm_concurrency(_live_l1)
    _ok = (
        _c1["status"] == "dag_done" and _c1["rc"] == 0
        and _c2["status"] == "llm_called" and _c2["max_llm"] == 1
        and _c3["status"] == "llm_blocked_high_load" and _c3["max_llm"] == 0
        and _c_off["status"] == "off"
        and len(_llm_calls) == 2
    )
    print(json.dumps({
        "ok": _ok,
        "live_load1": _live_l1,
        "live_max_llm": _live_cap,
        "load748_max_llm": max_llm_concurrency(7.48),
        "load900_max_llm": max_llm_concurrency(9.0),
        "cases": [_c1["status"], _c2["status"], _c3["status"], _c_off["status"]],
    }, ensure_ascii=False))
    sys.exit(0 if _ok else 1)



# ==== 261220-V3C: 45초 시간예산 분해 (5/15/15/5) ====
BUDGET_TOTAL = 45.0
STAGE_BUDGETS = {"scan": 5.0, "heal": 15.0, "recover": 15.0, "flush": 5.0}
STAGE_ORDER = ["scan", "heal", "recover", "flush"]
_T0 = time.time()
_T_HARD = _T0 + BUDGET_TOTAL
_STAGE_CUM = {"scan": 5.0, "heal": 20.0, "recover": 35.0, "flush": 40.0}
_STAGE_DEADLINE = {}
_BUDGET_SKIPPED = []
_CURSOR_PATH = Path.home() / ".hermes/state/self_heal_cursor.json"


def _load_cursor():
    try:
        j = json.loads(_CURSOR_PATH.read_text(encoding="utf-8"))
        return STAGE_ORDER.index(j.get("start_stage", "scan"))
    except Exception:
        return 0


_CURSOR_START = _load_cursor()


def _budget_go(stage):
    """이 구간을 지금 돌릴 수 있는가. 예산은 T0 기준 누적(5/20/35/40초)+하드 45초."""
    now = time.time()
    if STAGE_ORDER.index(stage) < _CURSOR_START:
        return False
    dl = _STAGE_DEADLINE.setdefault(stage, min(_T_HARD, _T0 + _STAGE_CUM[stage]))
    if dl - now <= 0.5:
        if stage not in _BUDGET_SKIPPED:
            _BUDGET_SKIPPED.append(stage)
        print("BUDGET_SKIP stage=%s left=%.1f" % (stage, dl - now), flush=True)
        return False
    return True


def _sub_timeout(default):
    """지금 구간 deadline 과 전체 hard deadline 안으로 subprocess timeout 을 조인다."""
    now = time.time()
    cand = [_T_HARD] + [v for v in _STAGE_DEADLINE.values() if v >= now]
    return max(1.0, min(float(default), min(cand) - now))


def _save_cursor():
    try:
        one = [s for s in STAGE_ORDER if s in _BUDGET_SKIPPED]
        if one:
            j = {"start_stage": min(one, key=STAGE_ORDER.index),
                 "skipped": _BUDGET_SKIPPED,
                 "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        else:
            j = {"start_stage": "scan", "skipped": [],
                 "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
        _CURSOR_PATH.parent.mkdir(parents=True, exist_ok=True)
        _CURSOR_PATH.write_text(json.dumps(j, ensure_ascii=False), encoding="utf-8")
    except Exception:
        pass


def _auto_split_returned(limit=3):
    """retry_count>=2 이고 split_depth==0 인 대기 티켓 → status=split, 자식 3장 발행 (0토큰)."""
    made = []
    try:
        _sd = str(Path.home() / ".hermes/scripts")
        if _sd not in sys.path:
            sys.path.insert(0, _sd)
        from ticket_number import alloc_id as _alloc
        import queue_board as _qb
    except Exception as _e:
        print("AUTO_SPLIT_ERR=import %s" % str(_e)[:80])
        return made
    try:
        if len(list(WAIT.glob("*.md"))) >= 110:
            print("AUTO_SPLIT_SKIP daegi_full")
            return made
    except Exception:
        pass
    for f in sorted(WAIT.glob("*.md"))[:200]:
        if len(made) >= limit:
            break
        try:
            meta, _body = _qb.parse(f)
        except Exception:
            continue
        tid = str(meta.get("id") or "").strip().strip('"')
        if not tid:
            continue
        try:
            rc = int(meta.get("retry_count") or 0)
        except Exception:
            rc = 0
        try:
            sd = int(meta.get("split_depth") or 0)
        except Exception:
            sd = 0
        if rc < 2 or sd >= 1:
            continue
        if str(meta.get("status") or "").strip() in ("split", "보류", "취소"):
            continue
        if list(WAIT.glob("auto_split_%s_*.md" % tid)):
            continue  # 이미 분할함
        # 부모 → status=split, ready=false (삭제 0건)
        try:
            txt = f.read_text(encoding="utf-8")
            if re.search(r"^status:", txt, re.M):
                txt2 = re.sub(r'^status:.*$', 'status: "split"', txt, count=1, flags=re.M)
            else:
                txt2 = txt
            if re.search(r"^ready:", txt2, re.M):
                txt2 = re.sub(r'^ready:.*$', 'ready: "false"', txt2, count=1, flags=re.M)
            else:
                txt2 = txt2.replace("---\n", '---\nready: "false"\n', 1)
            if re.search(r"^no_reclaim:", txt2, re.M):
                txt2 = re.sub(r'^no_reclaim:.*$', 'no_reclaim: "1"', txt2, count=1, flags=re.M)
            else:
                txt2 = txt2.replace("---\n", '---\nno_reclaim: "1"\n', 1)
            txt2 += ("\n\n## 자동 3분할 (261220-V3C)\n- %s retry_count=%d → 자식 3장 생성, status=split (원본 보존)\n"
                     % (time.strftime("%Y-%m-%dT%H:%M:%S%z"), rc))
            f.write_text(txt2, encoding="utf-8")
        except Exception as _e:
            print("AUTO_SPLIT_PARENT_ERR=%s %s" % (tid, str(_e)[:60]))
            continue
        prio = meta.get("priority") or meta.get("prio") or 1
        pj = str(meta.get("project") or "")
        kids = [("repro", "원인 재현 및 로그 1줄 확정"),
                ("patch", "최소 범위 코드 수정"),
                ("verify", "단일 테스트 및 회귀 확인")]
        for key, desc in kids:
            try:
                nid = _alloc(WAIT.parent)
            except Exception:
                continue
            title = "[%s:%s] %s" % (tid, key, desc)
            slug = key
            name = "auto_split_%s_%s.md" % (tid, key)
            nm = {"id": nid, "title": title, "owner": "any", "priority": prio,
                  "status": "대기", "tier": "light", "stage": "선작업", "size": "작음",
                  "est": "10분", "created": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                  "source": "자동 3분할 — %s" % tid, "parent": tid, "split_depth": 1,
                  "retry_count": 0}
            if pj:
                nm["project"] = pj
            fl = "".join('%s: "%s"\n' % (k, v) if k != "split_depth" and not str(v).isdigit()
                         else "%s: %s\n" % (k, v) for k, v in nm.items())
            bd = ("\n# %s\n\n부모 %s 가 retry_count>=2 라 자동 3분할로 만들어진 자식 티켓이에요.\n"
                  "- 부모: %s %s\n- 할 일: %s\n" % (title, tid, tid, meta.get("title") or "", desc))
            (WAIT / name).write_text("---\n" + fl + "---\n" + bd, encoding="utf-8")
            made.append((nid, name))
    return made




cleaned = 0
released = 0
staged = 0
ctx_added = 0
if _budget_go("scan"):
    # 1. 본티켓 완료된 옛 [선작업] 정리
    done_ids = set()
    for f in DONE.rglob("*.md"):
        m = re.search(r"(?:^|_)(\d{6}-(?:[A-Z0-9-]+|\d+))", f.name)
        if m:
            done_ids.add(m.group(1))

    cleaned = 0
    for f in sorted(WAIT.glob("*.md")):
        t = f.read_text(encoding="utf-8", errors="replace")[:600]
        m_pre = re.search(r"\[선작업\]\s*([0-9]{6}-[A-Za-z0-9-]+)", t)
        if m_pre and m_pre.group(1) in done_ids:
            (DONE / f.name).write_text(
                f.read_text(encoding="utf-8", errors="replace") + f"\n\n## 자동 정리 (본티켓 {m_pre.group(1)} 이미 완료)\n",
                encoding="utf-8",
            )
            f.unlink()
            cleaned += 1

if _budget_go("scan"):
    # 2. 실패/반납 보류 자동 재판정 복구 (회당 최대 10건, 사람결정·민감·날짜보류 제외)
    released = 0
    for f in sorted(HOLD.rglob("*.md")):
        if released >= 10:
            break
        t = f.read_text(encoding="utf-8", errors="replace")
        head = t[:1500]
        dm = re.search(r"^decision_owner:\s*(.*)$", head, re.M)
        do = dm.group(1).strip().strip("\"'") if dm else ""
        if any(k in do for k in ("지우", "인우", "사람")) or re.search(r"^wait_human:\s*\"?(?:true|1)", head, re.M | re.I):
            continue
        if re.search(r"비밀|토큰\s*교체|패스워드|삭제\s*승인|결제|재시작\s*승인", f.name + " " + head[:400]):
            continue
        # 261218-10148: ready:false 잠금 및 부모 총괄 티켓은 자동으로 풀지 않는다.
        if re.search(r'^ready:\s*"?(?:false|0|no|n)"?\s*$', head, re.M | re.I):
            continue
        if "총괄" in f.name or "-PJ" in f.name or "총괄 티켓은 선점하지 않" in head:
            continue
        if "실패/반납" not in head and "반납" not in head:
            continue
        nt = t
        for key in ("hold_reason", "resume_after", "blocked_reason", "decision_owner", "hold_decision_owner", "gate_reason"):
            nt = re.sub(rf"^{key}:.*\n", "", nt, flags=re.M)
        nt = re.sub(r"^ready:.*$", 'ready: "true"', nt, count=1, flags=re.M)
        nt = re.sub(r"^owner:.*$", 'owner: "any"', nt, count=1, flags=re.M)
        nt = re.sub(r"^status:.*$", 'status: "대기"', nt, count=1, flags=re.M)
        # 261219-Z3867: 대기로 돌리면서 claimed_by 를 안 비우면 '대기 폴더인데 담당자가 있는 유령'이 된다.
        if re.search(r"^claimed_by:", nt, re.M):
            nt = re.sub(r"^claimed_by:.*$", 'claimed_by: ""', nt, count=1, flags=re.M)
        if re.search(r"^claimed_at:", nt, re.M):
            nt = re.sub(r"^claimed_at:.*$", 'claimed_at: ""', nt, count=1, flags=re.M)
        if not re.search(r"^stage:", nt, re.M) and nt.startswith("---\n"):
            st = "실행" if re.search(r'^tier:\s*"?light"?', nt, re.M) else "선작업"
            nt = nt.replace("---\n", f'---\nstage: "{st}"\n', 1)
        (WAIT / f.name).write_text(nt, encoding="utf-8")
        f.unlink()
        released += 1

if _budget_go("scan"):
    # 3. 대기 티켓 stage 비어있으면 자동 채움
    staged = 0
    for f in sorted(WAIT.glob("*.md")):
        t = f.read_text(encoding="utf-8", errors="replace")
        if not re.search(r"^stage:", t, re.M) and t.startswith("---\n"):
            st = "실행" if re.search(r'^tier:\s*"?light"?', t, re.M) else "선작업"
            f.write_text(t.replace("---\n", f'---\nstage: "{st}"\n', 1), encoding="utf-8")
            staged += 1

    print(f"SELF_HEAL cleaned={cleaned} released={released} staged={staged}")

if _budget_go("heal"):
    # 4. 앞줄 10건 사전 문맥 자동 조립 (0토큰)
    ctx_added = 0
    _done_list = [(f.name, f.read_text(encoding="utf-8", errors="ignore")[:300]) for f in sorted(DONE.rglob("*.md"), key=lambda p: p.stat().st_mtime, reverse=True)[:40]]
    for f in sorted(WAIT.glob("*.md"))[:10]:
        t = f.read_text(encoding="utf-8", errors="replace")
        if "## 사전 문맥" in t:
            continue
        tf_m = re.search(r'^target_file:\s*"?([^\n"]+)"?', t, re.M)
        pj_m = re.search(r'^project:\s*"?([^\n"]+)"?', t, re.M)
        tf = tf_m.group(1).strip() if tf_m else ""
        pj = pj_m.group(1).strip() if pj_m else ""
        rel_done = [dn for dn, dt in _done_list if (tf and tf in dt) or (pj and pj in dt)][:2]
        dash_p = Path.home() / ".hermes/services/runtime/dashboard" / tf if tf else None
        tf_stat = f"존재({dash_p.stat().st_size}B)" if dash_p and dash_p.exists() else (tf or "미지정")
        _fn_list = []
        _scan_p = dash_p if (dash_p and dash_p.exists()) else (Path.home() / ".hermes/scripts" / tf if tf else None)
        if _scan_p and _scan_p.exists() and _scan_p.is_file():
            for _ln_no, _ln in enumerate(_scan_p.read_text(encoding="utf-8", errors="ignore").splitlines()[:800], 1):
                if re.match(r"^\s*(def |async def |function |const \w+ = \()", _ln):
                    _fn_list.append(f"L{_ln_no}:{_ln.strip()[:40]}")
                    if len(_fn_list) >= 8:
                        break
        _sk_map = {
            "투자": "investment", "차트": "chabun-chart-analyzer", "모듈": "ticket-file-lock-modular",
            "잠금": "ticket-file-lock-modular", "검증": "verification", "검수": "verification",
            "개선": "proactive-improvement-discovery", "텔레그램": "telegram-analysis-pipeline",
            "프록시": "hermes-proxy-dynamic-routing", "메모리": "memory-canonical-path-governance",
        }
        _rec_sk = sorted({v for k, v in _sk_map.items() if k in t[:1200]})[:2]
        _imap_dir = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도")
        _imap_hits = [mf.name for mf in sorted(_imap_dir.glob("*.md"), key=lambda x: x.stat().st_mtime, reverse=True)[:15] if (pj and pj[:2] in mf.name) or (tf and tf.split(".")[0] in mf.name)][:1] if _imap_dir.exists() else []
        _tools = ["locate_code.py"]
        if any(x in (tf + t[:600]) for x in (".py", "queue_board", "ticket_wake")):
            _tools.append("safe_edit.py")
        if any(x in (tf + t[:600]) for x in (".html", ".js", "대시보드", "앱")):
            _tools.append("linux_assist.py jscheck")
        _tools.append("quick_test.py")
        _cautions = extract_file_cautions(tf)
        _caution_txt = " / ".join(_cautions) if _cautions else "없음"
        _done_lessons = extract_done_lessons(tf)
        _done_lesson_txt = " / ".join(_done_lessons) if _done_lessons else "없음"
        _mesh_lines, _mesh_glob = mesh_context_lines(tf, pj, t)
        _pat = recommend_patterns(t, tf)
        _pat_txt = ", ".join(_pat) if _pat else "없음"
        ctx_blk = f"\n\n## 사전 문맥 (0토큰 자동 조립)\n- 대상파일 상태: {tf_stat}\n- 추천 스킬: {', '.join(_rec_sk) if _rec_sk else '기본'}\n- 추천 보조도구: {' -> '.join(_tools)}\n- 관련 조사지도: {', '.join(_imap_hits) if _imap_hits else '없음'}\n- 주요 함수: {' | '.join(_fn_list) if _fn_list else '없음'}\n- 관련 최근 완료: {', '.join(rel_done) if rel_done else '없음'}\n- 동일 파일 최근 완료 교훈(2줄): {_done_lesson_txt}\n- 과거 실패·반납 주의(2줄): {_caution_txt}\n- 추천 코딩 패턴(30선): {_pat_txt}\n"
        if _mesh_lines:
            ctx_blk += "".join("- " + _ln + "\n" for _ln in _mesh_lines)
        if _mesh_glob:
            ctx_blk += "- 지식그물망 상태: " + _mesh_glob + "\n"
        f.write_text(t + ctx_blk, encoding="utf-8")
        ctx_added += 1
    print(f"PRE_CONTEXT_ADDED={ctx_added}")

if _budget_go("heal"):
    # 5. 7일 지난 일회성 검증 스크립트(verify_*_ok.py) 자동 보관 (0토큰)
    _scr_dir = Path.home() / ".hermes/scripts"
    _arch_v = _scr_dir / "_archive" / "verify_oneshot"
    _arch_v.mkdir(parents=True, exist_ok=True)
    _cut7 = time.time() - 7 * 86400
    _v_moved = 0
    for _vf in _scr_dir.glob("verify_*_ok.py"):
        if _vf.is_file() and _vf.stat().st_mtime < _cut7:
            shutil.move(str(_vf), str(_arch_v / _vf.name))
            _v_moved += 1
    print(f"ONESHOT_VERIFY_ARCHIVED={_v_moved}")

if _budget_go("heal"):
    # 6. 14일 지난 오래된 .bak* 임시 백업을 NAS 보관함으로 이동 (0토큰, 삭제 아님 · 261220-SCALE4)
    _cut14 = time.time() - 14 * 86400
    _bak_cleaned = 0
    _bak_arch_root = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/99_아카이브/2026-12/.bak_자동정리")
    _bak_day = _bak_arch_root / time.strftime("%Y%m%d")
    _nas_ok = _bak_arch_root.parent.exists() and os.access(str(_bak_arch_root.parent), os.W_OK)
    for _bd in (Path.home() / ".hermes/scripts", Path.home() / ".hermes/services/runtime/dashboard"):
        if _bd.exists() and _nas_ok:
            for _bf in _bd.glob("*.bak*"):
                if _bf.is_file() and _bf.stat().st_mtime < _cut14:
                    try:
                        _bak_day.mkdir(parents=True, exist_ok=True)
                        _dst = _bak_day / (_bf.parent.name + "__" + _bf.name)
                        _n = 1
                        while _dst.exists():
                            _dst = _bak_day / ("%s__%s.%d" % (_bf.parent.name, _bf.name, _n))
                            _n += 1
                        shutil.move(str(_bf), str(_dst))
                        _bak_cleaned += 1
                    except Exception:
                        pass
    print(f"OLD_BAK_ARCHIVED={_bak_cleaned} nas_ok={_nas_ok}")

if _budget_go("heal"):
    # 7. 3일 경과 서류 자동 아카이브 (0토큰, 일 1회 게이트 -> queue_ttl_archive.py --days 3)
    _arch_state = Path.home() / ".hermes/state/queue_archive_3d.json"
    _arch_script = Path(__file__).resolve().parent / "queue_ttl_archive.py"
    _arch_moved = 0
    _arch_status = "skip"
    if _arch_script.exists():
        _last_ts = 0.0
        if _arch_state.exists():
            try:
                _last_ts = _arch_state.stat().st_mtime
            except Exception:
                _last_ts = 0.0
        if (time.time() - _last_ts) >= 86400:
            try:
                _res = subprocess.run(
                    [
                        sys.executable,
                        str(_arch_script),
                        "--days", "3",
                        "--apply",
                        "--force",
                        "--json",
                        "--state", str(_arch_state),
                    ],
                    capture_output=True,
                    text=True,
                    timeout=_sub_timeout(60),
                )
                if _res.returncode == 0 and _res.stdout.strip():
                    _rep = json.loads(_res.stdout.strip())
                    _arch_moved = int(_rep.get("moved", 0))
                    _arch_status = "ran"
                    _arch_state.parent.mkdir(parents=True, exist_ok=True)
                    _arch_state.write_text(
                        json.dumps(
                            {
                                "last_apply": time.strftime("%Y-%m-%dT%H:%M:%S+09:00"),
                                "moved": _arch_moved,
                                "total": int(_rep.get("total", 0)),
                            },
                            ensure_ascii=False,
                        ),
                        encoding="utf-8",
                    )
                else:
                    _arch_status = f"err({_res.returncode})"
            except Exception as _e:
                _arch_status = f"exc({str(_e)[:40]})"
        else:
            _arch_status = "cooldown"
    print(f"ARCHIVE_3D status={_arch_status} moved={_arch_moved}")

if _budget_go("heal"):
    # [Q82+S02] empty in-progress & stale human auto-clean
    try:
        _inprog = Path("/home/fred9303/.hermes/local_queue/백로그_큐/진행중")
        _rm_empty = 0
        if _inprog.exists():
            for _d in _inprog.iterdir():
                if _d.is_dir() and not any(_d.iterdir()):
                    try:
                        _d.rmdir()
                        _rm_empty += 1
                    except Exception:
                        pass
        _ws_dir = Path.home() / ".hermes/registry/worker_status"
        _cleared_human = 0
        if _ws_dir.exists():
            _now = time.time()
            for _jf in _ws_dir.glob("*.json"):
                try:
                    _jd = json.loads(_jf.read_text(encoding="utf-8", errors="ignore"))
                    if _jd.get("status") == "human" and (_now - _jf.stat().st_mtime) > 43200:
                        _jd["status"] = "idle"
                        _jd["cleared_reason"] = "auto_stale_human_12h"
                        _jf.write_text(json.dumps(_jd, ensure_ascii=False, indent=2), encoding="utf-8")
                        _cleared_human += 1
                except Exception:
                    pass
        print(f"Q82_EMPTY_RM={_rm_empty} S02_HUMAN_CLR={_cleared_human}")
    except Exception as _e:
        print(f"Q82_S02_ERR={_e}")

if _budget_go("heal"):
    # 261219-S12: 사내연락망 질문 10분 무응답 → 총괄 자동 에스컬레이션(새 크론 없이 이 5분 주기에 얹음)
    try:
        _tb = subprocess.run(["python3", str(Path.home() / ".hermes/scripts/team_bus.py"), "escalate-stale"],
                             capture_output=True, text=True, timeout=_sub_timeout(45))
        print("TEAM_BUS_ESCALATE=" + ((_tb.stdout or "").strip()[-200:] or f"rc{_tb.returncode}"))
    except Exception as _e:
        print(f"TEAM_BUS_ESCALATE_ERR={str(_e)[:80]}")


if _budget_go("recover"):
    # 8. 제안함 중복·7일 지난 옛 제안 자동 정리 (261219-ZT04, 0토큰)
    try:
        _prop = BASE / "제안함"
        _dup_dir = BASE / "_아카이브" / "제안함_중복"
        _old_dir = BASE / "_아카이브" / "제안함_7일"
        _sens = ("결정", "비밀번호", "삭제", "구매", "결제", "키 발급", "키발급", "보안", "승인")
        _seen_titles = {}
        _dup_moved = 0
        _old_moved = 0
        if _prop.exists():
            _files = sorted(_prop.glob("*.md"), key=lambda x: x.stat().st_mtime)
            for _f in _files:
                try:
                    _head = _f.read_text(encoding="utf-8", errors="ignore")[:2000]
                except Exception:
                    _head = ""
                if any(k in _f.name or k in _head for k in _sens):
                    continue
                _m = re.search(r"^title:\s*(.+)$", _head, re.M)
                _title = (_m.group(1).strip().strip(chr(34)) if _m else _f.stem)
                _norm = re.sub(r"[\s_\-\[\]()0-9]+", "", _title).lower()
                if _norm and _norm in _seen_titles:
                    _dup_dir.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(_f), str(_dup_dir / _f.name))
                    _dup_moved += 1
                    continue
                if _norm:
                    _seen_titles[_norm] = _f.name
                if time.time() - _f.stat().st_mtime > 7 * 86400:
                    _old_dir.mkdir(parents=True, exist_ok=True)
                    shutil.move(str(_f), str(_old_dir / _f.name))
                    _old_moved += 1
        print(f"PROPOSAL_DEDUPE dup={_dup_moved} old7={_old_moved}")
    except Exception as _e:
        print(f"PROPOSAL_DEDUPE_ERR={str(_e)[:80]}")


if _budget_go("recover"):
    # 8b. 제안함 입구 상한(하루 3건)·근거누락 0토큰 격리 (261220-TOKEN3, keyring_4 2026-12-21)
    try:
        _peg_p = Path.home() / ".hermes/scripts/proposal_entry_gate.py"
        _peg_state_p = Path.home() / ".hermes/state/proposal_entry_gate.json"
        if _peg_p.exists():
            _now_ts = time.time()
            try:
                _peg_st = json.loads(_peg_state_p.read_text(encoding="utf-8"))
            except Exception:
                _peg_st = {}
            _since = _peg_st.get("last_ts")
            if not isinstance(_since, (int, float)) or _since <= 0:
                _since = _now_ts - 86400
            _peg = subprocess.run(
                ["python3", str(_peg_p), "--apply", "--json", "--since", str(float(_since))],
                capture_output=True, text=True, timeout=_sub_timeout(25))
            _line = (_peg.stdout or "").strip().splitlines()
            _jr = {}
            try:
                _jr = json.loads(_line[-1]) if _line else {}
            except Exception:
                _jr = {}
            print("PROPOSAL_ENTRY_GATE cap=%s today_new=%s capped=%s no_evidence=%s apply=1"
                  % (_jr.get("cap"), _jr.get("today_new"),
                     len(_jr.get("capped") or []), len(_jr.get("no_evidence") or [])))
            try:
                _peg_state_p.parent.mkdir(parents=True, exist_ok=True)
                _peg_state_p.write_text(json.dumps(
                    {"last_ts": _now_ts, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                     "last": {"today_new": _jr.get("today_new"),
                              "capped": len(_jr.get("capped") or []),
                              "no_evidence": len(_jr.get("no_evidence") or [])}},
                    ensure_ascii=False), encoding="utf-8")
            except Exception:
                pass
    except Exception as _e:
        print(f"PROPOSAL_ENTRY_GATE_ERR={str(_e)[:100]}")


if _budget_go("recover"):
    # 9. 사내연락망 감독관: 0순위 방치·장기 정체 감시 (261219-S14, 0토큰)
    try:
        _sup_state_p = Path.home() / ".hermes/state/supervisor_ping.json"
        _sup_state = {}
        if _sup_state_p.exists():
            try:
                _sup_state = json.loads(_sup_state_p.read_text(encoding="utf-8"))
            except Exception:
                _sup_state = {}
        _now = time.time()
        _alerts = []
        _wait_files = []
        _qdb_p = Path.home() / ".hermes/state/queue.db"
        if _qdb_p.exists():
            try:
                import sqlite3 as _sq
                with _sq.connect(f"file:{_qdb_p}?mode=ro", uri=True, timeout=10) as _c:
                    for (_fn,) in _c.execute("SELECT filename FROM tickets WHERE status='대기'"):
                        _fp = BASE / _fn if "/" in _fn else BASE / "대기" / _fn
                        if _fp.is_file():
                            _wait_files.append(_fp)
            except Exception:
                _wait_files = []
        for _f in _wait_files:
            if _now - _f.stat().st_mtime < 600:
                continue
            try:
                _h = _f.read_text(encoding="utf-8", errors="ignore")[:1500]
            except Exception:
                continue
            if re.search(r"^prio:\s*0\s*$", _h, re.M):
                _alerts.append(("p0", _f.name, int((_now - _f.stat().st_mtime) // 60)))
        _inprog = BASE / "진행중"
        if _inprog.exists():
            for _d in _inprog.iterdir():
                if not _d.is_dir() or _d.name.startswith("_"):
                    continue
                for _f in _d.glob("*.md"):
                    _age = _now - _f.stat().st_mtime
                    if _age > 1800:
                        _alerts.append(("stalled", _d.name + "/" + _f.name, int(_age // 60)))
        _sent = 0
        for _kind, _name, _mins in _alerts:
            if _sent >= 3:
                break
            _key = _kind + ":" + _name
            if _now - float(_sup_state.get(_key, 0)) < 1800:
                continue
            _msg = ("[감독관] 0순위 대기 %d분 방치: %s" % (_mins, _name)) if _kind == "p0" else ("[감독관] 진행중 %d분 정체: %s" % (_mins, _name))
            subprocess.run(["python3", str(Path.home() / ".hermes/scripts/team_bus.py"), "send", "#총괄", _msg, "--from", "supervisor_0token"], capture_output=True, text=True, timeout=_sub_timeout(15))
            _sup_state[_key] = _now
            _sent += 1
        _sup_state = {k: v for k, v in _sup_state.items() if _now - float(v) < 86400}
        _sup_state_p.parent.mkdir(parents=True, exist_ok=True)
        _sup_state_p.write_text(json.dumps(_sup_state, ensure_ascii=False), encoding="utf-8")
        print(f"SUPERVISOR_PING alerts={len(_alerts)} sent={_sent}")
    except Exception as _e:
        print(f"SUPERVISOR_PING_ERR={str(_e)[:80]}")


if _budget_go("recover"):
    # 10. 2시간 묵은 파일 잠금·충돌 데드락 자동 해제 (261219-ZT06, 0토큰)
    try:
        _zt06 = release_stale_file_locks()
        print(f"STALE_LOCK_RELEASED={len(_zt06)}")
        print(f"SH_AUTO_UNHOLD={len(auto_unhold_due())}")
        print(f"RUNBOOK={runbook_check()}")
    except Exception as _e:
        print(f"STALE_LOCK_ERR={str(_e)[:80]}")

    try:
        import remote_ticket_intake; remote_ticket_intake.run()
    except Exception:
        pass

if _budget_go("recover"):
    # 11. 잡을 수 있는 일 0건 10분 지속 자동 해소 (AA057, 0토큰)
    try:
        _cg = subprocess.run(["python3", str(Path.home() / ".hermes/scripts/zero_claimable_guard.py")],
                             capture_output=True, text=True, timeout=_sub_timeout(60))
        print(((_cg.stdout or "").strip()[-300:]) or f"CLAIMABLE_ZERO_ERR rc{_cg.returncode}")
    except Exception as _e:
        print(f"CLAIMABLE_ZERO_ERR={str(_e)[:80]}")

if _budget_go("flush"):
    # 12. 0토큰 영구 청소 확장 3종 (261220-IMP1~3)
    try:
        # IMP1: 다리_접근기록.jsonl 10MB 초과 시 무중단 로테이션 & 7일 지난 로테이션 정리
        _bridge_log = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/다리_접근기록.jsonl")
        _rot_dir = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/99_아카이브/다리_로그")
        _rotated = 0
        if _bridge_log.exists() and _bridge_log.stat().st_size > 10 * 1024 * 1024:
            _rot_dir.mkdir(parents=True, exist_ok=True)
            _dst = _rot_dir / ("다리_접근기록_" + datetime.now().strftime("%Y%m%d_%H%M%S") + ".jsonl")
            shutil.copy2(_bridge_log, _dst)
            _bridge_log.write_text("", encoding="utf-8")
            _rotated = 1
        _purged_logs = 0
        if _rot_dir.exists():
            _cutoff = time.time() - 7 * 86400
            for _lf in _rot_dir.glob("다리_접근기록_*.jsonl"):
                if _lf.stat().st_mtime < _cutoff:
                    _lf.unlink()
                    _purged_logs += 1

        # IMP2: 제안함 근거없음/3일 지난 토론 & 보류 .t_ 임시파일 정리
        _prop_arch = BASE / "아카이브" / "_정리된제안"
        _tmp_arch = BASE / "아카이브" / "_임시정리"
        _imp2_cnt = 0
        _now_ts = time.time()
        for _f in (BASE / "제안함").rglob("*.md"):
            if _f.name.startswith("근거없음_") or (_f.name.startswith("토론_") and _now_ts - _f.stat().st_mtime > 3 * 86400):
                _prop_arch.mkdir(parents=True, exist_ok=True)
                shutil.move(str(_f), str(_prop_arch / _f.name))
                _imp2_cnt += 1
        for _f in (BASE / "보류").rglob(".t_*.md"):
            _tmp_arch.mkdir(parents=True, exist_ok=True)
            shutil.move(str(_f), str(_tmp_arch / _f.name))
            _imp2_cnt += 1

        # IMP3: worker_status 미등록 1회성 임시/퇴역 상태파일 격리
        _reg_p = Path.home() / ".hermes/registry/teams.json"
        _keep = {"coord_duty", "gemini_auto", "gemini_auto_2", "gemini_web", "nvidia_team", "openrouter_team", "stale_ticket_watch", "queueing", "queueing_2"}
        if _reg_p.exists():
            _rd = json.loads(_reg_p.read_text(encoding="utf-8"))
            for _lst in (_rd.get("teams") or {}).values():
                _keep.update(_lst)
        _ws_dir = Path.home() / ".hermes/worker_status"
        _ws_arch = _ws_dir / "_archive"
        _imp3_cnt = 0
        for _wf in _ws_dir.glob("*.json"):
            if _wf.stem not in _keep:
                _ws_arch.mkdir(parents=True, exist_ok=True)
                shutil.move(str(_wf), str(_ws_arch / _wf.name))
                _imp3_cnt += 1
        print(f"ZERO_CLEANUP_IMP123 rotated={_rotated} purged={_purged_logs} prop_hold={_imp2_cnt} ws_arch={_imp3_cnt}")
    except Exception as _e:
        print(f"ZERO_CLEANUP_IMP123_ERR={str(_e)[:100]}")

if _budget_go("flush"):
    # 13. 조건부 자동 부스터 (2026-12-20): 20건+ & load<=2.0 -> 전체:2, 10건↓ 또는 load>=3.5/D>=2/게이트 차단 -> 전체:1
    try:
        _scripts_dir = str(Path.home() / ".hermes/scripts")
        if _scripts_dir not in sys.path:
            sys.path.insert(0, _scripts_dir)
        import booster_control as _bc_auto
        _ab = _bc_auto.auto_tick()
        print("AUTO_BOOSTER=%s %s" % (_ab.get("action"), str(_ab.get("detail") or "")[:160]))
    except Exception as _e:
        print("AUTO_BOOSTER_ERR=%s" % str(_e)[:100])

# 15. 2회 이상 반납 티켓 자동 3분할 (261220-V3C)
if _budget_go("flush"):
    try:
        _sp = _auto_split_returned()
        if _sp:
            print("AUTO_SPLIT n=%d %s" % (len(_sp), ",".join(x[0] for x in _sp)))
    except Exception as _e:
        print("AUTO_SPLIT_ERR=%s" % str(_e)[:100])

_save_cursor()
print("BUDGET_DONE secs=%.1f skipped=%s" % (time.time() - (_T_HARD - BUDGET_TOTAL), ",".join(_BUDGET_SKIPPED) or "-"))



# === 14. LOAD_CAUSE_AUTO_RECOVER (pickle_2 2026-12-20) ===
def _load_policy_cfg():
    """config/load_policy.json 정본 (metric=load5, load5_max, heavy_only, exempt_workers)."""
    from pathlib import Path
    try:
        p = Path.home() / ".hermes/config/load_policy.json"
        d = json.loads(p.read_text(encoding="utf-8"))
        return d if isinstance(d, dict) else {}
    except Exception:
        return {}


def _auto_recover_load_and_silent_failures():
    import os, re, subprocess
    from collections import defaultdict
    from pathlib import Path
    actions = []
    # A) failed systemd user units -> revive (except protected 3)
    protected = {"hermes-gateway.service", "pickle-bridge.service", "cloudflared.service"}
    try:
        r = subprocess.run(["systemctl", "--user", "--failed", "--no-legend", "--plain"], capture_output=True, text=True, timeout=5)
        for line in r.stdout.splitlines():
            unit = line.split()[0] if line.split() else ""
            if unit and unit not in protected:
                subprocess.run(["systemctl", "--user", "restart", unit], capture_output=True, timeout=10)
                actions.append(f"revived:{unit}")
    except Exception:
        pass
    # B) 261224 GATEFIX: 부하 정책(load5 + config/load_policy.json)을 넘을 때만,
    #    '완전히 같은 명령(스크립트+인자)'의 중복 중 자체 flock 락이 없는 무거운 스크립트만
    #    가장 오래된 1개를 남기고 종료한다.
    #    기존 버그: load1 순간값>=5.0 에서 스크립트 경로만으로 묶어 kill →
    #    agent-wake@coord_duty·keyring_5(같은 agent_wake_run.py, 다른 에이전트),
    #    full_app_qa 크론 검수, muse4-worker 등 정상 병렬 작업을 21:41:17 처럼 중도종료시켰다.
    try:
        pol = _load_policy_cfg()
        metric = str(pol.get("metric") or "load5")
        try:
            vals = os.getloadavg()
            cur_load = float({"load1": vals[0], "load5": vals[1], "load15": vals[2]}.get(metric, vals[1]))
        except Exception:
            cur_load = 0.0
        load_max = float(os.environ.get("LOAD_GUARD_5MAX", pol.get("load5_max") or 8.0))
        heavy_only = bool(pol.get("heavy_only", True))
        exempt = set(pol.get("exempt_workers") or []) | {"keyring", "keyring_2", "keyring_3", "keyring_4", "keyring_5"}
        min_free_mb = int(pol.get("min_free_mem_mb") or 400)
        free_mb = 999999
        try:
            for _ln in Path("/proc/meminfo").read_text().splitlines():
                if _ln.startswith("MemAvailable:"):
                    free_mb = int(_ln.split()[1]) // 1024
                    break
        except Exception:
            pass
        if os.environ.get("AUTO_DEDUP_LOAD_GUARD", "1") != "0" and cur_load >= load_max and free_mb >= min_free_mb:
            ps = subprocess.run(["ps", "-eo", "pid,etimes,args"], capture_output=True, text=True, timeout=5).stdout.splitlines()
            by_cmd = defaultdict(list)
            heavy_kw = ("qa", "gate", "audit", "scan", "backfill", "bulk", "render", "harvest", "crawl", "digest")
            for row in ps[1:]:
                parts = row.strip().split(None, 2)
                if len(parts) != 3 or not parts[0].isdigit():
                    continue
                pid, etimes, cmd = int(parts[0]), parts[1], parts[2]
                if pid == os.getpid():
                    continue
                toks = cmd.split()
                # 자체 flock 락으로 단일 실행이 보장된 프로세스(크론 검수·agent-wake@·워커)는 제외
                if any(t == "flock" or t.endswith("/flock") for t in toks):
                    continue
                if any(t in exempt for t in toks):
                    continue
                sp = next((t for t in toks if "/.hermes/scripts/" in t and t.endswith(".py")), None)
                if not sp:
                    continue
                if heavy_only:
                    nm = Path(sp).stem.lower()
                    if not any(k in nm for k in heavy_kw):
                        continue
                script_args = tuple(toks[toks.index(sp):])
                by_cmd[(sp, script_args)].append((int(etimes or 0), pid))
            killed = 0
            for (script, _argv), procs in by_cmd.items():
                if len(procs) < 2:
                    continue
                procs.sort(reverse=True)  # etimes 큰 것(가장 오래된) 1개 유지
                for _et, kp in procs[1:]:
                    subprocess.run(["kill", str(kp)], capture_output=True, timeout=3)
                    killed += 1
                    actions.append(f"dedup:{Path(script).name}x{len(procs)-1}")
                if killed >= 5:
                    break
    except Exception:
        pass
    if actions:
        print("AUTO_RECOVER:", ",".join(actions))
    return actions



# ==== 261221-LIFE21 30일 미사용·오탐 항목 자동 퇴역 (삭제 0건 · archive/ 보관 · 기본 드라이런) ====

PROTECT_TAGS = {"awaiting_user", "p0", "security", "rollback", "read_only"}


def retire_stale_items(items, archive_root, days=30, max_move=30):
    """AUTO_RETIRE_ENABLED=0 즉시 OFF. AUTO_RETIRE_DRYRUN 기본 1(이동 안 함).
    items: [{name, path, last_used(epoch), tags[], future_date(bool)}] → {status,candidates,moved}"""
    import os as _os, shutil as _sh, time as _time
    if _os.getenv("AUTO_RETIRE_ENABLED", "1") == "0":
        return {"status": "OFF", "candidates": [], "moved": []}
    dryrun = _os.getenv("AUTO_RETIRE_DRYRUN", "1") != "0"
    cutoff = _time.time() - days * 86400
    candidates, moved = [], []
    ym = _time.strftime("%Y-%m")
    for it in items or []:
        tags = {str(t).lower() for t in it.get("tags", [])}
        if (tags & PROTECT_TAGS) or it.get("future_date"):
            continue
        try:
            lu = float(it.get("last_used") or 0)
        except (TypeError, ValueError):
            continue
        if lu > cutoff:
            continue
        candidates.append(it.get("name"))
        if dryrun or len(moved) >= max_move:
            continue
        src = it.get("path")
        if not src or not _os.path.exists(src):
            continue
        dst_dir = _os.path.join(str(archive_root), ym)
        try:
            _os.makedirs(dst_dir, exist_ok=True)
            _sh.move(src, _os.path.join(dst_dir, _os.path.basename(src)))
            moved.append(it.get("name"))
        except Exception:
            pass
    return {"status": "DRYRUN" if dryrun else "APPLIED", "candidates": candidates[:100], "moved": moved}



if __name__ == "__main__":
    _auto_recover_load_and_silent_failures()
# === /14. LOAD_CAUSE_AUTO_RECOVER ===

# LONG_TEMP_PROC_GUARD: 15분(900s) 이상 CPU 30%+ 단독 점유 임시·점검 파이썬 프로세스 자동 종료
def _guard_long_temp_procs():
    import subprocess, os, signal
    out = subprocess.run(['ps', '-eo', 'pid,etimes,pcpu,args'], capture_output=True, text=True, timeout=60).stdout
    for line in out.splitlines()[1:]:
        parts = line.strip().split(None, 3)
        if len(parts) < 4: continue
        pid_s, et_s, cpu_s, args = parts
        try:
            pid, et, cpu = int(pid_s), int(et_s), float(cpu_s)
        except Exception:
            continue
        if pid == os.getpid() or et < 900 or cpu < 30.0: continue
        # 261224 GATEFIX: 15분+ CPU 30%+ 라도 '이름 있는' hermes/scripts 정규 스크립트는
        #   끄지 않는다(검수·게이트·감사가 중간에 죽던 원인). /tmp 임시 스크립트·인라인 -c 만 종료.
        if 'python' not in args: continue
        if 'hermes-wake' in args or '/.hermes/scripts/' in args: continue
        if '/tmp/' in args or ' -c ' in args:
            allowed = False
            try:
                for line in open(os.path.expanduser('~/.hermes/bottleneck_allow.txt'), encoding='utf-8'):
                    f = line.split()
                    if len(f) >= 2 and f[0] == str(pid) and float(f[1]) > time.time(): allowed = True
            except Exception:
                pass
            if allowed: continue
            try: os.kill(pid, signal.SIGTERM)
            except Exception: pass
try:
    _guard_long_temp_procs()
except Exception:
    pass


# 15. LOW_ACTIVE_WORKERS_GUARD v2: 가용정원 50% 비례 · 원인분기(고부하/dep_unlock/타이머) · 2연속 미회복 시 보고 (0토큰)
def _guard_low_active_workers():
    import os, time, json, subprocess
    from pathlib import Path
    if os.environ.get("LOW_ACTIVE_WORKERS_GUARD", "1") == "0":
        return
    wait_cnt = 0
    prog_cnt = 0
    _qdb = Path.home() / ".hermes/state/queue.db"
    if _qdb.exists():
        try:
            import sqlite3 as _sq
            _c = _sq.connect(f"file:{_qdb}?mode=ro", uri=True, timeout=10)
            _rows = dict(_c.execute("SELECT status, COUNT(*) FROM tickets GROUP BY status").fetchall())
            _c.close()
            wait_cnt = int(_rows.get("대기", 0))
            prog_cnt = int(_rows.get("진행중", 0))
        except Exception:
            wait_cnt = 0
    if wait_cnt < 10:
        return

    # 1) 가용 정원 계산 (활성 타이머/워커 기준 최소 4, 기본 20의 50% 또는 활성 워커 기준)
    cap = 0
    for t in ("hermes-worker.timer", "muse4-worker.timer", "hermes-gemini-worker.timer", "hermes-gemini-worker-2.timer"):
        r = subprocess.run(["systemctl", "--user", "is-active", t], capture_output=True, text=True, timeout=60)
        if r.stdout.strip() == "active":
            cap += 4
    threshold = max(4, cap // 2) if cap > 0 else 6
    state_f = Path.home() / ".hermes/logs/low_workers_guard_state.json"
    state_f.parent.mkdir(parents=True, exist_ok=True)
    if prog_cnt > threshold:
        if state_f.exists():
            state_f.write_text(json.dumps({"streak": 0, "ts": time.time()}))
        return

    # 2) 원인 분기: load5(5분 평균) >= 15.0이면 먼저 #14 폭주/장기점유 정리 1회 후 재측정, 그래도 >= 15.0이면 스킵
    load5 = float(Path("/proc/loadavg").read_text().split()[1])
    if load5 >= 15.0:
        for fn_name in ("_recover_load_causes", "_guard_long_temp_procs"):
            fn = globals().get(fn_name)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass
        load5 = float(Path("/proc/loadavg").read_text().split()[1])
        if load5 >= 15.0:
            return

    now = time.time()
    prev = {}
    if state_f.exists():
        try:
            prev = json.loads(state_f.read_text())
        except Exception:
            prev = {}
    if now - prev.get("ts", 0) < 1200:  # 20분 쿨다운
        return

    # 3) dep_unlock 즉시 1회 실행 + 꺼진 워커 타이머 복구
    dep = Path.home() / ".hermes/scripts/dep_unlock.py"
    if dep.exists():
        subprocess.run(["python3", str(dep)], capture_output=True, timeout=15)
    revived = []
    for t in ("hermes-worker.timer", "muse4-worker.timer", "factory-supervisor.timer"):
        r = subprocess.run(["systemctl", "--user", "is-active", t], capture_output=True, text=True, timeout=60)
        if r.stdout.strip() != "active":
            subprocess.run(["systemctl", "--user", "start", t], capture_output=True, timeout=60)
            revived.append(t)

    streak = int(prev.get("streak", 0)) + 1
    state_f.write_text(json.dumps({"streak": streak, "ts": now, "wait": wait_cnt, "prog": prog_cnt, "threshold": threshold, "revived": revived}))

    # 4) 2연속(20분+) 미회복 시에만 #총괄 보고
    if streak >= 2:
        tb = Path.home() / ".hermes/scripts/team_bus.py"
        if tb.exists():
            msg = f"[이상감지/2연속] 대기 {wait_cnt}건 · 실행중 {prog_cnt}건(기준≤{threshold}) 미회복. dep_unlock+재가동={revived or '없음'}"
            subprocess.run(["python3", str(tb), "publish", "--channel", "총괄", "--from", "self_heal", "--msg", msg], capture_output=True, timeout=60)

try:
    _guard_low_active_workers()
except Exception:
    pass
