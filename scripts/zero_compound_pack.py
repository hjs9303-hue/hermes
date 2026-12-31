#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""zero_compound_pack.py — 0토큰 복리·폐루프·자동조율·자동지원 통합 엔진"""
# 261227-P1-COREKIT-5HELPERS-ATOMIC30: 공용 원자적 쓰기 헬퍼(core_kit atomic_write_text/bytes) · 1초 롤백 ATOMIC_WRITE_V1=0
import os as _aw_os, sys as _aw_sys
_aw_root = _aw_os.path.dirname(_aw_os.path.abspath(__file__))
for _aw_i in range(5):
    if _aw_os.path.isdir(_aw_os.path.join(_aw_root, "zr_modules")):
        break
    _aw_root = _aw_os.path.dirname(_aw_root)
if _aw_root not in _aw_sys.path:
    _aw_sys.path.append(_aw_root)
try:
    from zr_modules.core_kit import atomic_write_text as _atomic_write_text, atomic_write_bytes as _atomic_write_bytes
except Exception:
    def _atomic_write_text(path, text, encoding="utf-8", **kw):
        with open(path, "w", encoding=encoding) as _f:
            _f.write(text)
    def _atomic_write_bytes(path, data, **kw):
        with open(path, "wb") as _f:
            _f.write(data)
import sys as _qdb_sys
if "/home/fred9303/.hermes/scripts" not in _qdb_sys.path:
    _qdb_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import qdb_query
import datetime, hashlib, json, os, re, subprocess, time  # 261224 GATEFIX: 누락 import subprocess
from collections import Counter
from pathlib import Path

HOME = Path("/home/fred9303")
QROOT = HOME / ".hermes/local_queue/백로그_큐"
SHARE = HOME / ".hermes/data/zero_reports"
SHARE.mkdir(parents=True, exist_ok=True)
NAS_SHARE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
DASH = HOME / ".hermes/services/runtime/dashboard"
DASH_DATA = DASH / "data"
WS_DIR = HOME / ".hermes/worker_status"
STATE_HASH = HOME / ".hermes/data/zero_sync_hash.txt"

PATTERNS = [
    ("1. core_lock / PermissionError (0o444 잠금)", r"PermissionError|0o444|core_lock"),
    ("2. JS/Python 문법·주석·이스케이프 오류", r"SyntaxError|Invalid or unexpected token|invalid escape|# Ticket:"),
    ("3. 공백·대소문자·숫자문자열 비교 누락", r"trim\(\)|toLowerCase\(\)|Number\(|String\(|공백.*정규화|문자열.*숫자"),
    ("4. 완료 게이트(DONE_RC 7/8·too_quick 60초) 반려", r"DONE_RC:\s*[78]|구조 축소 게이트|too_quick"),
    ("5. board.lock / NAS I/O D상태 지연·타임아웃", r"board\.lock|TimeoutExpired|D 상태|loadavg|handshake operation timed out"),
    ("6. 타 레인 동일 파일 점유·경합 반납", r"ONE_TICKET_LIMIT|RETURN_LOOP_LOCK|파일 충돌|동시 수정|반납"),
    ("7. 모듈 소스(*_src/) vs 라이브 조립본(*html) 불일치", r"build\.py|live_changed_since_split|드리프트|조립본"),
    ("8. NaN·무한값·null·빈배열 방어 누락", r"Infinity|NaN|undefined|null|TypeError|KeyError"),
    ("9. 상태값·성공/실패 역전 오표기", r"실패로 표시|성공.*실패|오탐|오반려"),
    ("10. SQLite(queue.db) vs 폴더 큐 SSOT 불일치", r"queue\.db|불일치|파일 없음|404"),
    ("11. 워커 유령 잠금(working·0건 / human 20분)", r"worker_status|human|cooldown|20분 무응답"),
    ("12. 대기 상한(50건) 포화 · wait_cap_guard 되돌림", r"wait_cap_guard|대기 상한|50건|대기상한"),
    ("13. 선행 티켓(depends_on) 미완·빈 배열", r"depends_on|blocked_by|선행"),
    ("14. 중복 제목·중복 제안 적체", r"중복|superseded|제안함|병합"),
    ("15. API 한도(429)·타이머 과다 실행", r"429|한도 소진|1min|타이머"),
    ("16. 보안·삭제·비밀·결제 무단 실행 차단", r"비밀|삭제|결제|외부발송|보안"),
]


def gather_zero_token_logs() -> list[tuple[str, str]]:
    docs = []
    for sub in ("완료", "보류", "취소"):
        d = QROOT / sub
        if not d.is_dir():
            continue
        for p in sorted(d.glob("*.md"), key=lambda x: x.stat().st_mtime, reverse=True)[:100]:
            try:
                docs.append((f"{sub}/{p.name}", p.read_text(encoding="utf-8", errors="replace")[:3000]))
            except Exception:
                pass
    for tb in sorted((HOME / ".hermes/data").glob("*team_bus*")):
        if tb.is_file():
            try:
                docs.append((f"bus/{tb.name}", tb.read_text(encoding="utf-8", errors="replace")[-30000:]))
            except Exception:
                pass
    gin = HOME / ".hermes/data/gemini_inbox_cache"
    if gin.is_dir():
        for p in sorted(gin.glob("*.md"), key=lambda x: x.stat().st_mtime, reverse=True)[:8]:
            try:
                docs.append((f"gemini/{p.name}", p.read_text(encoding="utf-8", errors="replace")[:4000]))
            except Exception:
                pass
    return docs


def build_prevention_checklist_and_log_digest() -> str:
    docs = gather_zero_token_logs()
    counts = Counter()
    recent_alerts = []
    for src, txt in docs:
        for label, pat in PATTERNS:
            if re.search(pat, txt):
                counts[label] += 1
        if src.startswith("bus/"):
            for ln in txt.splitlines()[-30:]:
                if any(k in ln for k in ("완료", "실패", "오류", "보류", "차단")):
                    recent_alerts.append(ln[:140])

    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = [
        f"# N100 0토큰 자동누적 예방 체크리스트 ({now} 기준)",
        "",
        f"티켓·사내연락망·제미나이 자문 로그 {len(docs)}건을 0토큰으로 스캔해 16종 검수 패턴을 집계했습니다.",
        "",
    ]
    matched_types = 0
    for label, cnt in counts.most_common():
        if cnt >= 2:
            matched_types += 1
            lines.append(f"- **{label}**: {cnt}건 감지 → 작업·완료 전 사전 확인")
    _atomic_write_text(SHARE / "00_자동누적_예방체크리스트.md", "\n".join(lines) + "\n")

    sum_lines = [
        f"# N100 0토큰 대화록·로그 핵심 요약 ({now})",
        "",
        f"- **스캔 소스**: 티켓·team_bus·제미나이_함 총 {len(docs)}건",
        f"- **상위 감지 패턴 5**: " + ", ".join(f"{k.split('.')[1].strip()}({v})" for k, v in counts.most_common(5)),
        "",
        "## 최근 사내연락망 주요 줄 (최대 10줄)",
    ]
    for al in recent_alerts[-10:]:
        sum_lines.append(f"- {al}")
    _atomic_write_text(SHARE / "00_대화록_핵심요약_최신.md", "\n".join(sum_lines) + "\n")
    return f"docs={len(docs)},rules={matched_types}/16"



def reclaim_expired_leases() -> str:
    """만료된 지 30분 이상 지난 진행중 티켓을 안전하게 대기/로 회수"""
    cutoff = (datetime.datetime.now() - datetime.timedelta(minutes=30)).isoformat(timespec="seconds")
    reclaimed = []
    for p in sorted((QROOT / "진행중").glob("*/*.md")):
        if "_아카이브" in p.parts:
            continue
        try:
            txt = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        m = re.search(r'^lease_until:\s*["\']?([^"\'\n]+)', txt[:1000], re.M)
        if not m:
            continue
        lu = m.group(1).strip()
        if lu and lu < cutoff:
            new_txt = re.sub(r'^(owner:\s*).*$', r'\g<1>"any"', txt, count=1, flags=re.M)
            new_txt = re.sub(r'^claimed_by:.*\n?', '', new_txt, flags=re.M)
            new_txt = re.sub(r'^lease_until:.*\n?', '', new_txt, flags=re.M)
            dst = QROOT / "대기" / p.name
            if not dst.exists():
                _atomic_write_text(dst, new_txt)
                p.unlink()
                reclaimed.append(p.name[:24])
    return f"reclaim={len(reclaimed)}"


def auto_promote_and_dedup_hold() -> str:
    """보류함 중복/스테일 아카이브(삭제 0) + 대기 상한(50) 빈자리 자동 승격"""
    hold_dir = QROOT / "보류"
    arch_dir = hold_dir / "_아카이브"
    arch_dir.mkdir(parents=True, exist_ok=True)
    done_ids = set()
    for dp in (QROOT / "완료").glob("*.md"):
        m = re.search(r'^id:\s*["\']?([^\s"\']+)', dp.read_text(encoding="utf-8", errors="replace")[:500], re.M)
        if m:
            done_ids.add(m.group(1))

    archived = 0
    promoted = 0
    wait_cnt = qdb_query.count_status("대기", QROOT)
    room = max(0, min(5, 50 - wait_cnt))

    for p in sorted(hold_dir.glob("*.md")):
        try:
            txt = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        head = txt[:800]
        m_id = re.search(r'^id:\s*["\']?([^\s"\']+)', head, re.M)
        tid = m_id.group(1) if m_id else ""
        if ".stale_" in p.name or (tid and tid in done_ids):
            p.rename(arch_dir / p.name)
            archived += 1
            continue
        if promoted < room and ("대기상한_자동" in txt or "wait_cap_guard" in txt) and re.search(r'^ready:\s*["\']?true', head, re.M):
            dst = QROOT / "대기" / p.name
            if not dst.exists():
                p.rename(dst)
                promoted += 1

    return f"hold(arch={archived},prom={promoted})"


def auto_coordinate_queue() -> str:
    """0토큰 자동조율: 양방향 워커 상태 동기화(idle+티켓→working / working+0건→idle) + 만료 리스 감지"""
    synced_working = []
    synced_idle = []
    if WS_DIR.is_dir():
        for jf in sorted(WS_DIR.glob("*.json")):
            w = jf.stem
            try:
                d = json.loads(jf.read_text(encoding="utf-8"))
            except Exception:
                continue
            st = d.get("status")
            if st == "human":
                continue
            inprog = sorted((QROOT / "진행중" / w).glob("*.md")) if (QROOT / "진행중" / w).is_dir() else []
            if st == "idle" and inprog:
                d["status"] = "working"
                d["ticket"] = inprog[0].stem
                d["updated_at"] = datetime.datetime.now().isoformat(timespec="seconds")
                d["coordinated_by"] = "zero_compound_pack"
                _atomic_write_text(jf, json.dumps(d, ensure_ascii=False, indent=2))
                synced_working.append(w)
            elif st == "working" and not inprog:
                d["status"] = "idle"
                d["ticket"] = None
                d["updated_at"] = datetime.datetime.now().isoformat(timespec="seconds")
                d["coordinated_by"] = "zero_compound_pack"
                _atomic_write_text(jf, json.dumps(d, ensure_ascii=False, indent=2))
                synced_idle.append(w)

    now_iso = datetime.datetime.now().isoformat(timespec="seconds")
    expired_leases = []
    for p in sorted((QROOT / "진행중").glob("*/*.md")):
        if "_아카이브" in p.parts:
            continue
        txt = p.read_text(encoding="utf-8", errors="replace")[:1000]
        m = re.search(r'^lease_until:\s*["\']?([^"\'\n]+)', txt, re.M)
        if m and m.group(1).strip() < now_iso:
            expired_leases.append(f"{p.parent.name}/{p.name}")

    return f"coord(->work={len(synced_working)},->idle={len(synced_idle)},exp={len(expired_leases)})"


def auto_support_workers() -> str:
    """0토큰 자동지원: 대기/ ready=true 티켓에 대상 파일 실물 줄수·잠금·모듈조립 사전 힌트 자동 첨부 (회당 최대 5건)
    + ROLE_SPLIT_V1(기본 1): 아직 [역할 분담] 안내가 없는 ready=true 티켓에 [역할 분담 · 지원/실행/총괄] 블록 부착(멱등, 회당 최대 25건)"""
    supported = 0
    role_tagged = 0
    role_split_on = os.environ.get("ROLE_SPLIT_V1", "1") != "0"
    role_cap = 25
    wait_dir = QROOT / "대기"
    if not wait_dir.is_dir():
        return "supp=0"

    for p in sorted(wait_dir.glob("*.md")):
        if supported >= 5 and (not role_split_on or role_tagged >= role_cap):
            break
        try:
            txt = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        m_fm = re.match(r'^---\n(.*?)\n---', txt[:6000], re.S)
        fm = m_fm.group(1) if m_fm else txt[:1200]
        if not re.search(r'^ready:\s*["\']?true', fm, re.M):
            continue

        m_tf = re.search(r'^(?:target_file|files):\s*["\']?([^"\'\n]+)', fm, re.M)
        raw = m_tf.group(1).split(",")[0].strip() if m_tf else ""
        changed = False

        if supported < 5 and "## 🛡️ 0토큰 자동지원" not in txt and raw and raw != "[]":
            cand = Path(raw) if raw.startswith("/") else None
            if cand is None or not cand.exists():
                for base in (HOME / ".hermes/scripts", DASH, DASH / "routes"):
                    if (base / Path(raw).name).is_file():
                        cand = base / Path(raw).name
                        break

            hints = []
            if cand and cand.is_file():
                mode = oct(cand.stat().st_mode & 0o777)
                lines_cnt = len(cand.read_text(encoding="utf-8", errors="replace").splitlines())
                hints.append(f"실물 `{cand.name}` ({lines_cnt}줄, 권한 {mode})")
                if mode == "0o444":
                    hints.append("0o444 잠금 파일 → 수정 전 `core_lock.py unlock` 또는 권한 해제 필수")
                if "_src" in str(cand) or cand.suffix in (".js", ".html"):
                    hints.append("앱 파일 → `build.py --write --check` 및 `:8082` 200 확인")
            else:
                hints.append(f"대상 `{raw}` 경로 사전 확인 필요")

            txt = txt + "\n\n## 🛡️ 0토큰 자동지원\n- " + " · ".join(hints) + "\n"
            supported += 1
            changed = True

        if role_split_on and role_tagged < role_cap and "[역할 분담" not in txt:
            files_hint = ""
            if m_tf:
                fl = ", ".join(x.strip() for x in m_tf.group(1).split(",") if x.strip())
                if fl and fl != "[]":
                    files_hint = f" — 대상: `{fl[:120]}`"
            role_note = (
                "\n\n## 🤝 [역할 분담 · 지원/실행/총괄]\n"
                "- 🔧 지원팀 할 일: 사전 실측·로그/파일 상태·테스트 준비 (본 파일 미수정)\n"
                f"- ⚡ 실행팀 할 일: 실제 파일 수정·빌드·검증 (단독 파일 점유{files_hint})\n"
                "- 🧭 총괄팀 할 일: 최종 마감(`done`)·선후행 티켓 연결\n"
                "- 🤝 협업 구분: 지원/검증 보완 가능 · 본 파일 동시수정 금지\n"
                "- 🔁 반송·보류·실패 시: 표면 사유만 적지 말고 5-Why(왜 막혔는가 → 근본 구조 원인 → 구조 개선 제안) 1줄 필수\n"
            )
            txt = txt + role_note
            role_tagged += 1
            changed = True

        if changed:
            _atomic_write_text(p, txt)

    if role_split_on:
        return f"supp={supported},role={role_tagged}"
    return f"supp={supported},role=off"



def auto_dynamic_dispatch() -> str:
    """0토큰 동적배치: 부하 여유 시 노는 자율 일꾼에게 대기(owner=any) 티켓을 충돌 없이 최대 6건 사전 배정"""
    try:
        import dynamic_load_limit as _dll
        import load_gate as _lg_zcp
        l1 = float(_lg_zcp.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
        lim = _dll.get_load_limit(15.0)
        if l1 >= lim * 0.85:
            return f"dyn=skip_load({l1:.1f}/{lim:.1f})"
        max_assign = 6 if l1 < lim * 0.55 else 3
    except Exception:
        max_assign = 3

    skip_workers = {"pickle_3", "pickle_3_app", "총괄팀", "coord_duty", "stale_ticket_watch", "gemini_web", "hermes"}
    idle_pool = []
    if WS_DIR.is_dir():
        for jf in sorted(WS_DIR.glob("*.json")):
            w = jf.stem
            if w in skip_workers:
                continue
            try:
                d = json.loads(jf.read_text(encoding="utf-8"))
            except Exception:
                continue
            if d.get("status") != "idle":
                continue
            inprog = list((QROOT / "진행중" / w).glob("*.md")) if (QROOT / "진행중" / w).is_dir() else []
            if not inprog:
                idle_pool.append(w)

    if not idle_pool:
        return "dyn=0(no_idle)"

    active_files = set()
    for p in (QROOT / "진행중").glob("*/*.md"):
        if "_아카이브" in p.parts:
            continue
        txt = p.read_text(encoding="utf-8", errors="replace")[:1000]
        m = re.search(r'^(?:target_file|files):\s*["\']?([^"\'\n]+)', txt, re.M)
        if m:
            for f in m.group(1).split(","):
                fn = Path(f.strip()).name
                if fn:
                    active_files.add(fn)

    assigned = []
    idx = 0
    for p in qdb_query.list_paths(QROOT, "대기"):
        if len(assigned) >= min(max_assign, len(idle_pool)):
            break
        try:
            txt = p.read_text(encoding="utf-8", errors="replace")
        except Exception:
            continue
        head = txt[:900]
        if not re.search(r'^ready:\s*["\']?true', head, re.M):
            continue
        m_own = re.search(r'^owner:\s*["\']?([^\s"\']+)', head, re.M)
        if m_own and m_own.group(1) != "any":
            continue
        m_tf = re.search(r'^(?:target_file|files):\s*["\']?([^"\'\n]+)', head, re.M)
        tname = Path(m_tf.group(1).split(",")[0].strip()).name if m_tf else ""
        if tname and tname in active_files:
            continue

        target_w = idle_pool[idx % len(idle_pool)]
        idx += 1
        if m_own:
            new_txt = re.sub(r'^(owner:\s*)["\']?any["\']?', rf'\g<1>"{target_w}"', txt, count=1, flags=re.M)
        else:
            new_txt = txt.replace("---\n", f"---\nowner: \"{target_w}\"\n", 1)
        _atomic_write_text(p, new_txt)
        if tname:
            active_files.add(tname)
        assigned.append(f"{p.stem[:14]}->{target_w}")

    return f"dyn={len(assigned)}({','.join(assigned[:4])})"


def sync_gemini_status_if_changed() -> str:
    snap_json = HOME / ".hermes/data/zero_status_latest.json"
    snap_md = SHARE / "N100_무토큰_상태구조_스냅샷.md"
    if not snap_json.is_file() or not snap_md.is_file():
        return "no_snap"
    try:
        d = json.loads(snap_json.read_text(encoding="utf-8"))
    except Exception:
        return "bad_snap"
    core = json.dumps({
        "folders": d.get("folders"),
        "wait_ready_false": d.get("wait_ready_false"),
        "inprog_lease_missing": d.get("inprog_lease_missing"),
        "conflicts": len(d.get("file_conflicts") or {}),
    }, sort_keys=True, ensure_ascii=False)
    h = hashlib.sha1(core.encode("utf-8")).hexdigest()[:12]
    prev = STATE_HASH.read_text(encoding="utf-8").strip() if STATE_HASH.is_file() else ""
    outbox_file = SHARE / "N100_상태스냅샷_최신.md"
    if h == prev and outbox_file.is_file() and (time.time() - outbox_file.stat().st_mtime < 3600):
        return "unchanged"
    _atomic_write_text(outbox_file, snap_md.read_text(encoding="utf-8"))
    _atomic_write_text(STATE_HASH, h)
    return f"synced:{h}"



def measure_all_live_zero_token() -> str:
    """0토큰 정기실측: 지식그래프(investigation_log.db), :8082 5개 라우트, 타이머, 부하를 매 10분 실측 저장"""
    import sqlite3, subprocess, urllib.request
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")

    routes = {}
    for rt in ("/", "/music-app", "/study-app", "/collab", "/invest"):
        try:
            routes[rt] = urllib.request.urlopen(f"http://127.0.0.1:8082{rt}", timeout=2).status
        except Exception as e:
            routes[rt] = str(e)[:20]

    kg_info = {}
    dbp = HOME / ".hermes/investigation_log.db"
    if dbp.is_file():
        try:
            con = sqlite3.connect(f"file:{dbp}?mode=ro", uri=True, timeout=15)
            tabs = [r[0] for r in con.execute("SELECT name FROM sqlite_master WHERE type='table'").fetchall()]
            for t in tabs:
                kg_info[t] = con.execute(f'SELECT COUNT(*) FROM "{t}"').fetchone()[0]
            con.close()
            kg_info["age_min"] = round((time.time() - dbp.stat().st_mtime) / 60.0, 1)
        except Exception as e:
            kg_info["err"] = str(e)[:40]

    r_tm = subprocess.run(
        ["systemctl", "--user", "show", "knowledge-index-build.timer", "-p", "ActiveState,Result"],
        capture_output=True, text=True, timeout=3
    )
    tm_state = " ".join(r_tm.stdout.strip().splitlines())

    import load_gate as _lg_zcp2
    l1 = float(_lg_zcp2.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
    report = {
        "time": now,
        "load1": round(l1, 2),
        "routes_8082": routes,
        "kg_db": kg_info,
        "kg_timer": tm_state,
    }
    (HOME / ".hermes/data/zero_live_measure_latest.json").write_text(
        json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    ok_rt = sum(1 for v in routes.values() if v == 200)
    (SHARE / "00_무토큰_정기실측_최신.md").write_text(
        f"# N100 0토큰 정기실측 ({now})\n\n"
        f"- **부하(load1)**: {l1:.2f}\n"
        f"- **:8082 앱 라우트**: {ok_rt}/5 정상 ({routes})\n"
        f"- **지식그래프 DB**: {kg_info}\n"
        f"- **지식인덱스 타이머**: {tm_state}\n",
        encoding="utf-8",
    )
    return f"live(8082={ok_rt}/5,kg={kg_info},tm={tm_state})"



def build_cross_domain_kg_hub() -> str:
    """2번 동반성장: 공부·투자·뉴스/유튜브·백로그 키워드를 0토큰 공통 지식허브로 연결"""
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    sources = []
    for p in sorted(DASH_DATA.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:12]:
        sources.append((p.name, round(p.stat().st_size / 1024, 1)))
    hub = {
        "updated": now,
        "domains": ["study", "invest", "news_youtube", "backlog_qa"],
        "recent_data_files": sources,
    }
    (HOME / ".hermes/data/zero_kg_hub_latest.json").write_text(
        json.dumps(hub, ensure_ascii=False, indent=2), encoding="utf-8"
    )
    lines = [f"# 0토큰 분야간 지식연결 허브 ({now})", ""]
    for name, kb in sources[:8]:
        lines.append(f"- `{name}` ({kb} KB)")
    _atomic_write_text(SHARE / "00_지식그래프_연결허브.md", "\n".join(lines) + "\n")
    return f"hub={len(sources)}"


def check_family_apps_common_qa() -> str:
    """3번 동반성장: 가족 웹앱 4종(공부·음악·교번·앱테크) 공통 UI·안전 검수표 0토큰 자동 점검"""
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    apps = [
        ("공부앱", DASH / "study.html"),
        ("음악앱", DASH / "music.html"),
        ("교번앱", DASH / "shift.html"),
        ("앱테크", DASH / "aptech.html"),
    ]
    results = []
    ok_cnt = 0
    for label, fp in apps:
        if not fp.is_file():
            results.append(f"- **{label}**: 파일 없음")
            continue
        txt = fp.read_text(encoding="utf-8", errors="replace")
        issues = []
        if "# Ticket:" in txt:
            issues.append("파이썬주석혼입")
        if "viewport" not in txt[:3000].lower():
            issues.append("viewport누락")
        if txt.count("<script") != txt.count("</script>"):
            issues.append("script태그불일치")
        if not issues:
            ok_cnt += 1
            results.append(f"- **{label}** (`{fp.name}`): 통과")
        else:
            results.append(f"- **{label}** (`{fp.name}`): 주의({','.join(issues)})")

    (SHARE / "00_가족앱4종_공통검수_최신.md").write_text(
        f"# 가족 웹앱 4종 공통 0토큰 검수 ({now})\n\n" + "\n".join(results) + "\n",
        encoding="utf-8",
    )
    return f"apps_qa={ok_cnt}/4"


def build_morning_life_digest() -> str:
    now = datetime.datetime.now().strftime("%Y-%m-%d %H:%M")
    t10_line = "미생성"
    t10_path = DASH_DATA / "study_today10.json"
    if t10_path.is_file():
        try:
            t10 = json.loads(t10_path.read_text(encoding="utf-8"))
            t10_line = f"{t10.get('date','?')} · {t10.get('total',0)}문제 (복습 {t10.get('review',0)})"
        except Exception:
            pass
    bk_line = "기록 없음"
    bk_path = HOME / ".hermes/data/backup_restore_tests.json"
    if bk_path.is_file():
        try:
            bk = json.loads(bk_path.read_text(encoding="utf-8"))
            items = bk if isinstance(bk, list) else bk.get("results") or bk.get("items") or []
            ok_cnt = sum(1 for x in items if isinstance(x, dict) and x.get("ok") is True)
            bk_line = f"{ok_cnt}/{len(items)}종 통과" if items else "확인 필요"
        except Exception:
            pass
    inv_line = "최신 파일 없음"
    for cand in sorted(DASH_DATA.glob("*invest*.json"), key=lambda x: x.stat().st_mtime, reverse=True)[:1]:
        inv_line = f"{cand.name} ({datetime.datetime.fromtimestamp(cand.stat().st_mtime).strftime('%m-%d %H:%M')})"

    (SHARE / "00_아침_생활합본_최신.md").write_text("\n".join([
        f"# 0토큰 아침 생활 합본 ({now})",
        "",
        f"- **공부방 오늘의 10문제**: {t10_line}",
        f"- **백업·복원 드릴**: {bk_line}",
        f"- **투자 데이터**: {inv_line}",
        "",
    ]), encoding="utf-8")
    return "digest_ok"



# ===== 261221-5WHY-DIAG1 : 0토큰 5-Why 클러스터 자동진단 =====
AUTO_DIAG_5WHY_V1 = int(os.environ.get("AUTO_DIAG_5WHY_V1", "1") or 0)  # 261221-BATON-5WHY1 기본 ON, =0 즉시 OFF
DIAG_LOAD_SOFT = 12.0
DIAG_LOAD_HARD = 15.0
DIAG_STATE = HOME / ".hermes/state/five_why_draft_cooldown.json"
DIAG_MIN_CLUSTER = 3
DIAG_DRAFT_PER_DAY = 2
DIAG_COOLDOWN_DAYS = 7
STATE_GATE_FLAG = "STATE_GATE_V1"


def _state_gate_on(env=None):
    """STATE_GATE_V1 기본 0(기존 7일 쿨다운 보존). =1이면 날짜 대기 제거·상태/표본 기반 재진단."""
    src = os.environ if env is None else env
    if str(src.get("ENV", "1")).strip() == "0":
        return False
    return str(src.get(STATE_GATE_FLAG, "0")).strip().lower() in ("1", "true", "on", "yes")


def should_rediagnose_cluster(
    cnt, prev_entry, now_dt, *, sample="", resolved=False,
    min_cluster=DIAG_MIN_CLUSTER, cooldown_days=DIAG_COOLDOWN_DAYS, env=None,
):
    """표본·상태 기반 재진단 게이트(STATE_GATE_V1=0 시 기존 7일 쿨다운 그대로)."""
    if int(cnt or 0) < int(min_cluster):
        return False, "BELOW_MIN_CLUSTER"
    if not _state_gate_on(env):
        cutoff = (now_dt - datetime.timedelta(days=cooldown_days)).isoformat(timespec="seconds")
        last_ts = prev_entry.get("ts", "") if isinstance(prev_entry, dict) else str(prev_entry or "")
        if last_ts and last_ts > cutoff:
            return False, "COOLDOWN_7D_ACTIVE"
        return True, "LEGACY_COOLDOWN_OK"
    if resolved:
        return False, "STATE_RESOLVED"
    if not prev_entry:
        return True, "STATE_NEW_CLUSTER"
    if isinstance(prev_entry, dict):
        prev_cnt = int(prev_entry.get("count", 0) or 0)
        prev_sample = str(prev_entry.get("sample", "") or "")
        if int(cnt) > prev_cnt or (sample and prev_sample and sample != prev_sample):
            return True, "STATE_GREW_OR_NEW_SAMPLE"
        return False, "STATE_UNCHANGED_NO_REDIAG"
    return True, "STATE_UPGRADED_FROM_LEGACY"


def _diag_head_fields(txt):
    """머리말(--- ... ---)에서 files/target_file/hold_reason/blocked_reason 추출"""
    head = txt[:8000]
    m = re.search(r"\A---\s*\n(.*?)\n---", head, re.S)
    body = m.group(1) if m else head

    def pick(*keys):
        for k in keys:
            mm = re.search(r"^%s:\s*[\"']?(.*?)[\"']?\s*$" % re.escape(k), body, re.M)
            if mm and mm.group(1).strip():
                return mm.group(1).strip()
        return ""

    files = pick("files", "target_file")
    f0 = ""
    if files:
        f0 = re.split(r"[,;]", files)[0].strip()
        f0 = os.path.basename(f0)
    reason = pick("hold_reason", "blocked_reason", "reason")
    return f0, reason


def build_five_why_auto_diagnosis(apply_draft=True) -> str:
    """보류·취소 티켓을 0토큰으로 훑어 (패턴, 파일, 사유) 3회+ 반복 클러스터를 뽑고
    5-Why 진단 문서와 제안함 초안을 만든다. 외부 호출 0건."""
    try:
        import load_gate as _lg_zcp3
        l1 = float(_lg_zcp3.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
    except Exception:
        l1 = 0.0
    if l1 >= DIAG_LOAD_HARD:
        return "diag=skip(load_hard=%.1f)" % l1
    soft = l1 >= DIAG_LOAD_SOFT

    clusters = Counter()
    samples = {}
    scanned = 0
    no_reason = 0
    no_reason_list = []
    role_stage_guess = Counter()
    for sub in ("보류", "취소"):
        d = QROOT / sub
        if not d.is_dir():
            continue
        for p in d.glob("*.md"):
            scanned += 1
            try:
                txt = p.read_text(encoding="utf-8", errors="replace")[:8000]
            except Exception:
                continue
            f0, reason = _diag_head_fields(txt)
            if not reason:
                no_reason += 1
                mm = re.search(r"^id:\s*[\"']?(.*?)[\"']?\s*$", txt[:8000], re.M)
                no_reason_list.append((p.stem[:60], (mm.group(1) if mm else "") or p.stem[:24]))
            hits = [label for label, pat in PATTERNS if re.search(pat, txt)]
            if not hits:
                hits = ["0. 패턴 미분류"]
            for label in hits:
                key = (label, f0 or "(파일미기재)", reason or "(사유미기록)")
                clusters[key] += 1
                if key not in samples:
                    samples[key] = p.name
            # role_stage 소급 추정: stage/성격으로 지원·실행·총괄 배분
            if re.search(r"^stage:\s*[\"']?선작업", txt, re.M) or "선작업" in txt[:800]:
                role_stage_guess["지원"] += 1
            elif re.search(r"검수|게이트|마감|총괄", txt[:800]):
                role_stage_guess["총괄"] += 1
            else:
                role_stage_guess["실행"] += 1

    strong = [(k, v) for k, v in clusters.items() if v >= DIAG_MIN_CLUSTER]
    # 파일명이 있는(실행 가능한) 클러스터를 먼저, 그 안에서 반복 많은 순
    strong.sort(key=lambda kv: (kv[0][1] == "(파일미기재)", -kv[1]))
    if soft:
        strong = strong[:10]

    now = datetime.datetime.now()
    now_s = now.strftime("%Y-%m-%d %H:%M")
    lines = [
        "# N100 0토큰 5-Why 자동진단 (%s)" % now_s,
        "",
        "- 스캔: 보류·취소 티켓 %d건 (사유 미기록 %d건)" % (scanned, no_reason),
        "- 클러스터 기준: (패턴, 파일, 사유) 동일 조합 %d회 이상" % DIAG_MIN_CLUSTER,
        "- 부하: load1=%.2f%s" % (l1, " (소프트 스로틀: 상위 10개만)" if soft else ""),
        "- role_stage 추정 분포: " + ", ".join("%s=%d" % (k, v) for k, v in role_stage_guess.most_common()),
        "",
        "## 반복 클러스터 %d종" % len(strong),
    ]
    for (label, f0, reason), cnt in strong[:20]:
        lines += [
            "",
            "### %s · `%s` · %s — %d회" % (label, f0, reason, cnt),
            "- Why1: 같은 자리에서 같은 실패가 %d번 반복됐다." % cnt,
            "- Why2: 사유가 `%s` 로 고정돼 있어 원인이 아니라 증상만 남았다." % reason,
            "- Why3: 실패 원인을 사후에 손으로 찾고 있어 패턴 축적이 안 됐다.",
            "- Why4: 3회 이상 반복을 자동으로 묶어 진단하는 루틴이 없었다.",
            "- Why5: 자동진단·초안 발행 고리가 비어 있어 같은 반송이 계속 새 티켓으로만 쌓였다.",
            "- 대표 티켓: `%s`" % samples.get((label, f0, reason), ""),
        ]
    if not strong:
        lines.append("- 없음 (3회 이상 반복 조합 없음)")

    # 보류 사유 미기록 티켓 초안 (최대 20건)
    lines += ["", "## 사유 미기록 티켓 초안 (%d건 중 최대 20건)" % no_reason]
    if no_reason_list:
        for nm, tid in no_reason_list[:20]:
            lines.append("- `%s` (`%s`) → 사유 한 줄 보강 후 재판정" % (tid, nm))
    else:
        lines.append("- 없음")

    SHARE.mkdir(parents=True, exist_ok=True)
    _atomic_write_text(SHARE / "00_5why_자동진단_최신.md", "\n".join(lines) + "\n")
    payload = {
        "updated": now_s,
        "scanned": scanned,
        "no_reason": no_reason,
        "load1": round(l1, 2),
        "soft_throttled": soft,
        "role_stage_guess": dict(role_stage_guess),
        "clusters": [
            {"pattern": k[0], "file": k[1], "reason": k[2], "count": v, "sample": samples.get(k, "")}
            for k, v in strong[:50]
        ],
    }
    (SHARE / "00_5why_자동진단_최신.json").write_text(
        json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")

    drafted = 0
    if apply_draft and strong:
        try:
            st = json.loads(DIAG_STATE.read_text(encoding="utf-8"))
        except Exception:
            st = {}
        sent = st.get("sent", {})
        today = now.strftime("%Y-%m-%d")
        day_cnt = st.get("day", {}).get(today, 0)
        cutoff = (now - datetime.timedelta(days=DIAG_COOLDOWN_DAYS)).isoformat(timespec="seconds")
        prop_dir = NAS_SHARE / "백로그_큐/제안함"
        for (label, f0, reason), cnt in strong:
            if drafted >= DIAG_DRAFT_PER_DAY or day_cnt >= DIAG_DRAFT_PER_DAY:
                break
            h = hashlib.sha1(("%s|%s|%s" % (label, f0, reason)).encode()).hexdigest()[:16]
            last = sent.get(h, "")
            _ok_diag, _ = should_rediagnose_cluster(
                cnt, last, now, sample=samples.get((label, f0, reason), ""),
            )
            if not _ok_diag:
                continue
            if not prop_dir.is_dir():
                break
            fn = "%s_keyring_3_5why_자동진단_%s.md" % (today, h)
            body = [
                "---", "id: \"5why-auto-%s\"" % h, "owner: \"any\"", "priority: 4",
                "status: \"대기\"", "size: \"작음\"", "source: \"zero_compound_pack.build_five_why_auto_diagnosis\"",
                "created: \"%s\"" % now.isoformat(timespec="seconds"),
                "title: \"[5Why 자동진단] %s · %s · %d회 반복\"" % (label, f0, cnt),
                "---", "",
                "# 5-Why 자동진단 초안", "",
                "- 패턴: %s" % label, "- 파일: `%s`" % f0, "- 사유: %s" % reason,
                "- 반복: %d회" % cnt, "- 대표 티켓: `%s`" % samples.get((label, f0, reason), ""),
                "", "## 제안", "- 위 조합이 %d회 반복됐습니다. 게이트·방어 코드 한 곳만 고치면 같은 반송이 줄어듭니다." % cnt,
                "- 상세: `00_5why_자동진단_최신.md`", "",
            ]
            try:
                _atomic_write_text(prop_dir / fn, "\n".join(body) + "\n")
                sent[h] = (
                    {"ts": now.isoformat(timespec="seconds"), "count": cnt,
                     "sample": samples.get((label, f0, reason), "")}
                    if _state_gate_on() else now.isoformat(timespec="seconds")
                )
                drafted += 1
                day_cnt += 1
            except Exception:
                break
        st["sent"] = sent
        st.setdefault("day", {})[today] = day_cnt
        try:
            DIAG_STATE.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write_text(DIAG_STATE, json.dumps(st, ensure_ascii=False, indent=2))
        except Exception:
            pass

    return "diag=clusters=%d,scanned=%d,draft=%d%s" % (
        len(strong), scanned, drafted, ",soft" if soft else "")


def backfill_role_stage(apply=False) -> str:
    """머리말에 role_stage 가 없는 티켓에 추정값을 1회 소급. 기본은 dry-run."""
    changed = 0
    scanned = 0
    for sub in ("대기", "보류", "취소"):
        d = QROOT / sub
        if not d.is_dir():
            continue
        for p in d.glob("*.md"):
            try:
                txt = p.read_text(encoding="utf-8", errors="replace")
            except Exception:
                continue
            scanned += 1
            m = re.search(r"\A---\s*\n(.*?)\n---", txt[:8000], re.S)
            if not m:
                continue
            if re.search(r"^role_stage:", m.group(1), re.M):
                continue
            head_txt = txt[:800]
            if re.search(r"^stage:\s*[\"']?선작업", head_txt, re.M) or "선작업" in head_txt:
                rs = "지원"
            elif re.search(r"검수|게이트|마감|총괄", head_txt):
                rs = "총괄"
            else:
                rs = "실행"
            changed += 1
            if apply:
                new_txt = txt[:m.start(1)] + "role_stage: \"%s\"\n" % rs + m.group(1) + txt[m.end(1):]
                try:
                    _atomic_write_text(p, new_txt)
                except Exception:
                    pass
    return "role_stage=%d/%d%s" % (changed, scanned, "" if apply else " (dry-run)")



if __name__ == "__main__":
    import atexit as _zr_atexit, sys as _zr_sys
    if "/home/fred9303/.hermes/scripts" not in _zr_sys.path:
        _zr_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import record_collector_run as _record_collector_run
    _zr_atexit.register(_record_collector_run, 'zero_compound_pack', 1, True)
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    import sys as _sys
    if "--backfill-role-stage" in _sys.argv:
        _apply = "--apply" in _sys.argv
        print(backfill_role_stage(apply=_apply))
        raise SystemExit(0)
    r1 = build_prevention_checklist_and_log_digest()
    if AUTO_DIAG_5WHY_V1:
        try:
            r_diag = build_five_why_auto_diagnosis()
        except Exception as _de:
            r_diag = "diag:err=%s" % type(_de).__name__
    else:
        r_diag = "diag=off"
    r_rec = reclaim_expired_leases()
    r_hold = auto_promote_and_dedup_hold()
    r2 = auto_coordinate_queue()
    r3 = auto_support_workers()
    r_dyn = auto_dynamic_dispatch()
    r4 = sync_gemini_status_if_changed()
    r5 = build_morning_life_digest()
    r_hub = build_cross_domain_kg_hub()
    r_apps = check_family_apps_common_qa()
    r_live = measure_all_live_zero_token()
    try:
        import load_gate as _lg_zcp4
        if float(_lg_zcp4.check(persist=False).get("load1") or 0.0) < 10.0:  # 261227 load_gate 정본
            subprocess.run(["python3", str(HOME / ".hermes/scripts/zero_invest_ocr_batch.py")], timeout=12, capture_output=True)
    except Exception:
        pass
    # 261221-INV-PRICES1: 차트 오버레이 사전계산 1심볼 라운드로빈 (10분 체인 · 261229 기본 ON · 롤백 CHART_PRECOMPUTE_V1=0)
    r_ovl = "ovl=off"
    try:
        _chart_pre_on = str(os.environ.get("CHART_PRECOMPUTE_V1", "1")).strip().lower() in ("1", "true", "on", "yes")
        if _chart_pre_on:
            import subprocess as _sp
            _ov_env = dict(os.environ)
            _ov_env["CHART_PRECOMPUTE_V1"] = "1" if _chart_pre_on else "0"
            _ov = _sp.run(["python3", str(HOME / ".hermes/scripts/investment/invest_overlay_build.py")],
                          env=_ov_env, timeout=25, capture_output=True, text=True)
            r_ovl = "ovl:" + (_ov.stdout or _ov.stderr or "")[:120].replace("\n", " ")
    except Exception as _oe:
        r_ovl = "ovl:err=%s" % type(_oe).__name__
    # 261221-INV-COCKPIT-SNAP: 투자앱 조종석 스냅샷 0토큰 사전계산 (10분 체인, 기본 ON)
    r_ckpt = "ckpt=off"
    try:
        if str(os.environ.get("INVEST_COCKPIT_V1", "1")).strip().lower() in ("1", "true", "on", "yes"):
            import subprocess as _sp3
            _ck = _sp3.run(["python3", str(HOME / ".hermes/scripts/invest_cockpit_build.py")],
                           timeout=20, capture_output=True, text=True)
            r_ckpt = "ckpt:" + ((_ck.stdout or _ck.stderr or "").strip() or "rc=%d" % _ck.returncode)[:120].replace("\n", " ")
    except Exception as _ce:
        r_ckpt = "ckpt:err=%s" % type(_ce).__name__
    try:
        import zero_inv_core3 as _zic
        _inv3 = _zic.run_routine(apply=True, notify_cmd="n100-notify")
        r_inv3 = "inv3:" + str(_inv3.get("summary") or "")[:90]
    except Exception as _e:
        r_inv3 = "inv3:err=%s" % type(_e).__name__
    # 261221-TB-ISO1: 공부/투자 4중 격리 검증 (load1<=12, rc7 이면 failures 기록)
    r_iso = "iso=skip"
    try:
        import load_gate as _lg_zcp5
        if float(_lg_zcp5.check(persist=False).get("load1") or 0.0) <= 12.0:  # 261227 load_gate 정본
            import subprocess as _sp2
            _iso = _sp2.run(["python3", str(HOME / ".hermes/scripts/textbook_isolation_check.py")], timeout=20, capture_output=True, text=True)
            r_iso = "iso_rc=%d" % _iso.returncode
    except Exception as _ie:
        r_iso = "iso:err=%s" % type(_ie).__name__
    print(f"COMPOUND_OK | {r1} | {r_diag} | {r_rec} | {r_hold} | {r2} | {r3} | {r_dyn} | {r4} | {r5} | {r_hub} | {r_apps} | {r_live} | {r_inv3} | {r_ovl} | {r_ckpt} | {r_iso}")
