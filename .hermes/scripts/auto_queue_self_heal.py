#!/usr/bin/env python3
"""N100 5분 정리 주기용 0토큰 무인 큐 자동 치유 (2026-12-18)."""
import json
import re
import shutil
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

BASE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐")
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
        r"^(?:[-*]\s*)?(?:\*\*)?(hold_reason|blocked_reason|gate_reason|거절\s*이유|반납\s*사유|실패\s*모양|다시\s*쓸\s*것|주의)(?:\*\*)?\s*[:：]\s*(.+)$",
        re.M,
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
            label = m.group(1).strip()
            val = re.sub(r"\s+", " ", m.group(2)).strip().strip('"\'')
            if not val or val in ("없음", "-", "none", "null") or len(val) < 4:
                continue
            line = f"[{src_kind}/{tid}] {label}: {val[:110]}"
            norm = val[:40]
            if norm not in seen:
                seen.add(norm)
                cautions.append(line)
                break
    return cautions[:limit]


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

# 261220-161: 입구 인자 빈틈 — --help/오타 인자가 본문 치유(티켓 이동·알림·잠금 해제)를 돌리지 않게 먼저 가른다
_TEST_FLAGS = ("--test-caution", "--test-pattern", "--test-mesh")
_ARGV = sys.argv[1:]
if _ARGV and not any(_t in _ARGV for _t in _TEST_FLAGS):
    if any(_a in ("-h", "--help") for _a in _ARGV):
        print("사용법: auto_queue_self_heal.py [-h|--help] [--test-caution [파일] | --test-pattern [문구] [파일] | --test-mesh [파일]]")
        print("  인자 없이 실행하면 큐 자동 치유 본문이 돕니다(정기 5분 회차).")
        sys.exit(0)
    print("알 수 없는 인자: " + " ".join(_ARGV), file=sys.stderr)
    print("사용법은 --help 를 보세요. (오타 인자로 치유 본문을 돌리지 않습니다)", file=sys.stderr)
    sys.exit(2)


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
    for f in sorted(HOLD.glob("*.md")):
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
        _mesh_lines, _mesh_glob = mesh_context_lines(tf, pj, t)
        _pat = recommend_patterns(t, tf)
        _pat_txt = ", ".join(_pat) if _pat else "없음"
        ctx_blk = f"\n\n## 사전 문맥 (0토큰 자동 조립)\n- 대상파일 상태: {tf_stat}\n- 추천 스킬: {', '.join(_rec_sk) if _rec_sk else '기본'}\n- 추천 보조도구: {' -> '.join(_tools)}\n- 관련 조사지도: {', '.join(_imap_hits) if _imap_hits else '없음'}\n- 주요 함수: {' | '.join(_fn_list) if _fn_list else '없음'}\n- 관련 최근 완료: {', '.join(rel_done) if rel_done else '없음'}\n- 과거 실패·반납 주의(2줄): {_caution_txt}\n- 추천 코딩 패턴(30선): {_pat_txt}\n"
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
    # 6. 14일 지난 오래된 .bak* 임시 백업 정리 (0토큰)
    _cut14 = time.time() - 14 * 86400
    _bak_cleaned = 0
    for _bd in (Path.home() / ".hermes/scripts", Path.home() / ".hermes/services/runtime/dashboard"):
        if _bd.exists():
            for _bf in _bd.glob("*.bak*"):
                if _bf.is_file() and _bf.stat().st_mtime < _cut14:
                    try:
                        _bf.chmod(0o644)
                        _bf.unlink()
                        _bak_cleaned += 1
                    except Exception:
                        pass
    print(f"OLD_BAK_CLEANED={_bak_cleaned}")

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
        _inprog = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/진행중")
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
        for _f in (BASE / "대기").glob("*.md"):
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
def _auto_recover_load_and_silent_failures():
    import os, subprocess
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
    # B) if load1 >= 5.0 -> kill duplicate .hermes/scripts/*.py (keep oldest)
    try:
        load1 = float(Path("/proc/loadavg").read_text().split()[0])
        if load1 >= 5.0:
            ps = subprocess.run(["ps", "-eo", "pid,args"], capture_output=True, text=True, timeout=5).stdout.splitlines()
            by_script = defaultdict(list)
            for row in ps:
                parts = row.strip().split(None, 1)
                if len(parts) == 2 and parts[0].isdigit():
                    pid, cmd = int(parts[0]), parts[1]
                    if pid == os.getpid():
                        continue
                    for tok in cmd.split():
                        if "/.hermes/scripts/" in tok and tok.endswith(".py"):
                            by_script[tok].append(pid)
                            break
            for script, pids in by_script.items():
                if len(pids) > 1:
                    pids.sort()
                    for kp in pids[1:]:
                        subprocess.run(["kill", str(kp)], capture_output=True, timeout=3)
                    actions.append(f"dedup:{Path(script).name}x{len(pids)-1}")
    except Exception:
        pass
    if actions:
        print("AUTO_RECOVER:", ",".join(actions))
    return actions

if __name__ == "__main__":
    _auto_recover_load_and_silent_failures()
# === /14. LOAD_CAUSE_AUTO_RECOVER ===

# LONG_TEMP_PROC_GUARD: 15분(900s) 이상 CPU 30%+ 단독 점유 임시·점검 파이썬 프로세스 자동 종료
def _guard_long_temp_procs():
    import subprocess, os, signal
    out = subprocess.run(['ps', '-eo', 'pid,etimes,pcpu,args'], capture_output=True, text=True).stdout
    for line in out.splitlines()[1:]:
        parts = line.strip().split(None, 3)
        if len(parts) < 4: continue
        pid_s, et_s, cpu_s, args = parts
        try:
            pid, et, cpu = int(pid_s), int(et_s), float(cpu_s)
        except Exception:
            continue
        if pid == os.getpid() or et < 900 or cpu < 30.0: continue
        if 'python' in args and any(k in args for k in ('/tmp/', ' -c ', 'check', 'audit', 'inspect')) and 'hermes-wake' not in args:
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
    bq = Path.home() / ".hermes/local_queue/백로그_큐"
    wait_cnt = len(list((bq / "대기").glob("*.md"))) if (bq / "대기").exists() else 0
    prog_cnt = len(list((bq / "진행중").glob("*.md"))) if (bq / "진행중").exists() else 0
    _qdb = Path.home() / ".hermes/state/queue.db"
    if _qdb.exists():
        try:
            import sqlite3 as _sq
            _c = _sq.connect(str(_qdb), timeout=2)
            _rows = dict(_c.execute("SELECT status, COUNT(*) FROM tickets GROUP BY status").fetchall())
            _c.close()
            wait_cnt = max(wait_cnt, int(_rows.get("대기", 0)))
            prog_cnt = max(prog_cnt, int(_rows.get("진행중", 0)))
        except Exception:
            pass
    if wait_cnt < 10:
        return

    # 1) 가용 정원 계산 (활성 타이머/워커 기준 최소 4, 기본 20의 50% 또는 활성 워커 기준)
    cap = 0
    for t in ("hermes-worker.timer", "muse4-worker.timer", "hermes-gemini-worker.timer", "hermes-gemini-worker-2.timer"):
        r = subprocess.run(["systemctl", "--user", "is-active", t], capture_output=True, text=True)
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
        r = subprocess.run(["systemctl", "--user", "is-active", t], capture_output=True, text=True)
        if r.stdout.strip() != "active":
            subprocess.run(["systemctl", "--user", "start", t], capture_output=True)
            revived.append(t)

    streak = int(prev.get("streak", 0)) + 1
    state_f.write_text(json.dumps({"streak": streak, "ts": now, "wait": wait_cnt, "prog": prog_cnt, "threshold": threshold, "revived": revived}))

    # 4) 2연속(20분+) 미회복 시에만 #총괄 보고
    if streak >= 2:
        tb = Path.home() / ".hermes/scripts/team_bus.py"
        if tb.exists():
            msg = f"[이상감지/2연속] 대기 {wait_cnt}건 · 실행중 {prog_cnt}건(기준≤{threshold}) 미회복. dep_unlock+재가동={revived or '없음'}"
            subprocess.run(["python3", str(tb), "publish", "--channel", "총괄", "--from", "self_heal", "--msg", msg], capture_output=True)

try:
    _guard_low_active_workers()
except Exception:
    pass
