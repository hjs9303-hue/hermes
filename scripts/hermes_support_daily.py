#!/usr/bin/env python3
"""지원팀(헤르메스) 일일 자동화: (1) 제안함 TOP5 요약 갱신 (2) 운전직 문제은행 암기팁 초안 10개씩 누적"""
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
import json, os, sys, urllib.request
from pathlib import Path
from datetime import datetime

PROXY = "http://127.0.0.1:18081/v1/chat/completions"
MODELS = ["stepfun/step-3.7-flash:free", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning"]
SHARE = Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유")
PROP_DIR = SHARE / "백로그_큐" / "제안함"
TOP5_OUT = SHARE / "제안함_요약_TOP5.md"
BANK_PATH = Path("/home/fred9303/.hermes/services/runtime/dashboard/data/study_question_bank.json")
TIPS_OUT = SHARE / "운전직_암기팁_초안.jsonl"


def _pref_hits(text):
    """261215-87: 반려·취향 필터(공유/취향_필터_최신.md)에 걸리는 낱말."""
    try:
        import sys as _s
        _hd = str(Path(__file__).resolve().parent)
        if _hd not in _s.path:
            _s.path.insert(0, _hd)
        import compound_loop as _cl
        return _cl.filter_hits(text)
    except Exception:
        return []


def _pref_refresh():
    """필터 문서를 하루 1번 갱신(compound_loop 가 오늘 이미 했으면 skip)."""
    try:
        import sys as _s
        _hd = str(Path(__file__).resolve().parent)
        if _hd not in _s.path:
            _s.path.insert(0, _hd)
        import compound_loop as _cl
        d = _cl.preference_filter(verbose=False)
        return "취향_필터_최신.md 갱신(금지선 %d)" % len(d.get("ban_words") or [])
    except Exception as e:
        return "fail(%s)" % type(e).__name__

def _free_helper():
    """support261224: 무료 경로 라우터(free_llm_helper)를 지연 import. 없으면 None."""
    try:
        import sys as _s
        _hd = str(Path(__file__).resolve().parent)
        if _hd not in _s.path:
            _s.path.insert(0, _hd)
        import free_llm_helper as _fh
        return _fh
    except Exception:
        return None


def ask_free_llm(prompt, max_tokens=600):
    for model in MODELS:
        body = {
            "model": model,
            "messages": [{"role": "user", "content": prompt}],
            "max_tokens": max_tokens,
            "temperature": 0.2,
        }
        try:
            req = urllib.request.Request(
                PROXY,
                data=json.dumps(body, ensure_ascii=False).encode("utf-8"),
                headers={"Content-Type": "application/json",
                         **({"x-hermes-agent": os.environ["HERMES_AGENT_NAME"]}
                            if os.environ.get("HERMES_AGENT_NAME") else {})},
            )
            with urllib.request.urlopen(req, timeout=30) as r:
                res = json.loads(r.read().decode("utf-8", "replace"))
            msg = (res.get("choices") or [{}])[0].get("message") or {}
            txt = (msg.get("content") or msg.get("reasoning_content") or "").strip()
            if txt and len(txt) >= 10:
                return txt
        except Exception:
            continue
    return ""

def run_proposal_top5():
    if not PROP_DIR.exists():
        return "no_prop_dir"
    items = []
    for f in sorted(PROP_DIR.glob("*.md"))[:40]:
        first_lines = " ".join(f.read_text(encoding="utf-8", errors="ignore").splitlines()[:8])[:160]
        _hit = _pref_hits(first_lines)
        _tag = (" [취향필터 걸림: %s]" % ", ".join(_hit)) if _hit else ""
        items.append(f"- {f.name}{_tag}: {first_lines}")
    if not items:
        return "empty_proposals"
    # [0-TOKEN-261221] LLM 없이 취향필터 미적중 최신 5건을 한국어 요약으로 즉시 생성
    clean = [it for it in items if "[취향필터 걸림:" not in it]
    picked = (clean or items)[:5]
    ans = "\n".join(f"{idx}. {line[2:]}" for idx, line in enumerate(picked, 1))
    # 261224-SUPPORT: 무료 AI 3줄 요약 보조 연결(실패해도 0원 결과는 그대로) — free_llm_helper 자동 우회
    _sum = ""
    if os.environ.get("SUPPORT_FREE_HELPER", "1") != "0":
        _fh = _free_helper()
        if _fh is not None:
            try:
                _seed = "제안함 상위 제안 목록:\n" + "\n".join(line[2:][:200] for line in picked)
                _sum = (_fh.summarize_3lines(_seed) or "").strip()
            except Exception:
                _sum = ""
    _body = f"# 제안함 요약 TOP 5 (자동 갱신·0원: {datetime.now():%Y-%m-%d %H:%M})\n\n{ans}\n"
    if _sum:
        _body += f"\n## 무료 AI 3줄 요약(보조)\n{_sum}\n"
    _atomic_write_text(TOP5_OUT, _body)
    return f"top5_0token({len(picked)})" + ("+ai" if _sum else "")

def run_study_tips_batch(limit=10):
    if not BANK_PATH.exists():
        return "no_bank"
    data = json.loads(BANK_PATH.read_text(encoding="utf-8"))
    items = data if isinstance(data, list) else (data.get("items") or data.get("questions") or [])
    done_ids = set()
    if TIPS_OUT.exists():
        for ln in TIPS_OUT.read_text(encoding="utf-8", errors="ignore").splitlines():
            try:
                done_ids.add(str(json.loads(ln).get("id")))
            except Exception:
                pass
    added = 0
    with TIPS_OUT.open("a", encoding="utf-8") as out:
        for idx, q in enumerate(items):
            if added >= limit:
                break
            qid = str(q.get("id") or q.get("qid") or idx)
            if qid in done_ids:
                continue
            qtext = str(q.get("q") or q.get("question") or q.get("stem") or q.get("title") or q.get("prompt") or "")[:300]
            if not qtext:
                continue
            ans_txt = str(q.get("answer") or q.get("correct") or q.get("answer_text") or "")[:120]
            prompt = (
                "부산교통공사 운전직(9급) 수험생용 핵심 암기 팁 1~2줄 초안을 작성한다. "
                "반드시 '~이다/~한다' 명료체로만 쓰고, 인사말/감탄사 없이 핵심 구분 포인트만 적는다.\n"
                f"문제: {qtext}\n정답: {ans_txt}"
            )
            # [0-TOKEN-261221] 해설이 있으면 0원 추출, 없으면 무료 보조(free_llm_helper)로 오답 해설 1~2줄
            # 261224-SUPPORT: explain_wrong_item_github → explain_wrong_item 체인(GitHub Models→Cerebras→Groq→OpenRouter)
            _exp = str(q.get("explanation") or q.get("commentary") or "").strip()
            _src = ""
            if _exp:
                tip = _exp[:180]
                _src = "bank"
            elif "--with-llm" in sys.argv:
                tip = ask_free_llm(prompt, 220)
                _src = "proxy" if tip else ""
            elif os.environ.get("SUPPORT_FREE_HELPER", "1") != "0":
                _fh = _free_helper()
                tip = ""
                if _fh is not None:
                    try:
                        tip = _fh.explain_wrong_item(qtext, ans_txt) or ""
                    except Exception:
                        tip = ""
                _src = "free-helper" if tip else ""
            else:
                tip = ""
            if tip:
                _row = {"id": qid, "tip": tip, "ts": datetime.now().isoformat()}
                if _src:
                    _row["src"] = _src
                out.write(json.dumps(_row, ensure_ascii=False) + "\n")
                added += 1
    return f"tips_added({added})"



# TIPS_MILESTONE_HOOK (2026-12-14): 암기 팁 초안 50개 단위로 공부앱 반영 티켓 자동 생성
def check_tips_milestone():
    import subprocess as _sp
    if not TIPS_OUT.exists(): return "no_tips"
    cnt = sum(1 for _ in TIPS_OUT.read_text(encoding="utf-8", errors="ignore").splitlines() if _.strip())
    milestone = (cnt // 100) * 100
    if milestone < 100:
        return f"tips_count({cnt})"
    stamp = Path("/home/fred9303/.hermes/state/tips_milestone.txt")
    last_m = int(stamp.read_text().strip()) if stamp.exists() else 0
    if milestone <= last_m:
        return f"milestone_done({milestone})"
    qb = "/home/fred9303/.hermes/scripts/queue_board.py"
    tid = f"auto_tips_{milestone}"
    title = f"운전직 암기 팁 초안 {milestone}개 문체 다듬어 공부앱 반영"
    desc = f"{TIPS_OUT} 에 누적된 초안 중 최근 50개(총 {cnt}개)를 '~이다/~한다' 명료체로 검수해 공부앱 문제 해설에 반영한다."
    r = _sp.run(["python3", qb, "add", "--allow-machine-id", "--id", tid, "--title", title, "--owner", "any", "--size", "큼", "--priority", "3", "--content", desc], capture_output=True, text=True, timeout=15)
    if r.returncode == 0:
        stamp.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(stamp, str(milestone))
        return f"milestone_created({milestone})"
    return "milestone_err"

# ===== LOOP3_TOP3_BEGIN (2026-12-15, 지우 님 승인 "무지시 자율 루프": 매일 최우선 병목·개선 TOP 3) =====
# 하는 일
#   대기/·제안함/·보류/·최근 실패(팀 기록)를 무토큰으로 훑어 리스크×효과 순 TOP 3를 골라
#   공유/오늘의_추천_TOP3.md 를 매일 갱신한다. 아침 브리핑(my-day-preparation)이 이 파일을 바로 읽는다.
#   LLM을 쓰지 않는다(0원). 숫자에는 [실측] 이름표와 읽은 시각을 붙인다.
import re as _t3_re
from pathlib import Path as _T3Path

_T3_Q = SHARE / "백로그_큐"
_T3_OUT = SHARE / "오늘의_추천_TOP3.md"
_T3_EVENTS = _T3Path("/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl")
_T3_NUMMAP = _T3_Q / "번호매핑.md"
_T3_DB = _T3Path("/home/fred9303/.hermes/investigation_log.db")

# 리스크 낱말 — 사고가 났을 때 지우 님 생활에 바로 닿는 것일수록 높다.
_T3_RISK = {"잠금": 6, "보안": 6, "유실": 6, "삭제": 5, "비밀": 5, "결제": 5, "계좌": 5,
            "토큰": 5, "복구": 5, "인증": 4, "데이터": 4, "실패": 4, "오류": 4, "가짜": 4,
            "병목": 4, "무한": 4, "멈": 3, "깨": 3, "누락": 3, "중복": 3, "한도": 3,
            "지연": 3, "백업": 3, "혼선": 3, "구조": 2, "문서": 1, "속도": 2, "성능": 2}
_T3_EFFECT = ("전체", "모두", "전 팀", "자동", "매일", "루틴", "공통", "복리", "누구나")


def _t3_nummap():
    """내부 번호(261215-62) → 지우 님께 보이는 영구 번호(#669)."""
    m = {}
    try:
        for ln in _T3_NUMMAP.read_text(encoding="utf-8", errors="replace").splitlines():
            g = _t3_re.findall(r"\|\s*(#\d+)\s*\|\s*(2612\d\d-\d+)\s*\|", ln)
            for num, tid in g:
                m[tid] = num
    except OSError:
        pass
    return m


def _t3_meta(text):
    meta = {}
    m = _t3_re.match(r"^---\n(.*?)\n---\n?", text, _t3_re.S)
    if m:
        for ln in m.group(1).splitlines():
            if ":" in ln:
                k, v = ln.split(":", 1)
                meta[k.strip()] = v.strip().strip('"').strip("'")
    return meta


def _t3_words(text):
    hits = [w for w in _T3_RISK if w in text]
    score = sum(_T3_RISK[w] for w in hits)
    score += 2 * sum(1 for w in _T3_EFFECT if w in text)
    return min(score, 16), hits


def _t3_age_h(path):
    try:
        import time as _t
        return max(0.0, (_t.time() - path.stat().st_mtime) / 3600)
    except OSError:
        return 0.0


def _t3_stale_inprogress(hours=3, paths=None):
    """261224-QUEUE-STALE-LOCK-WATCH: 진행중/ 에서 hours 시간 넘게 손 안 댄 티켓 목록 (경보만, 이동·삭제 없음).

    기준 시각: claimed_at → assigned_at → 파일 mtime 순. 0원, 읽기 전용.
    """
    from datetime import datetime as _sdt
    now_a = _sdt.now().astimezone()
    if paths is None:
        paths = list((_T3_Q / "진행중").rglob("*.md"))
    stale = []
    for f in paths:
        if ".bak" in f.name:
            continue
        try:
            head = f.read_text(encoding="utf-8", errors="replace")[:2000]
            m = _t3_meta(head)
            st = f.stat()
        except OSError:
            continue
        ts = None
        for key in ("claimed_at", "assigned_at"):
            v = m.get(key)
            if v:
                try:
                    ts = _sdt.fromisoformat(v)
                    break
                except ValueError:
                    ts = None
        if ts is None:
            ts = _sdt.fromtimestamp(st.st_mtime).astimezone()
        if ts.tzinfo is None:
            ts = ts.replace(tzinfo=now_a.tzinfo)
        age_h = (now_a - ts).total_seconds() / 3600.0
        if age_h > hours:
            stale.append({"age_h": round(age_h, 1), "id": m.get("id") or f.stem,
                          "owner": m.get("owner") or "-",
                          "title": (m.get("title") or f.stem)[:70],
                          "folder": f.parent.name})
    stale.sort(key=lambda x: -x["age_h"])
    return stale


def _t3_recent_fails(hours=24):
    """팀 기록에서 최근 실패·반납·보류 낱말이 나온 티켓을 센다."""
    import json as _j
    from datetime import datetime as _dt, timedelta as _td
    now = _dt.now().astimezone()
    cnt = {}
    try:
        lines = _T3_EVENTS.read_text(encoding="utf-8", errors="replace").splitlines()[-4000:]
    except OSError:
        return cnt
    for ln in lines:
        try:
            ev = _j.loads(ln)
        except Exception:
            continue
        try:
            d = _dt.fromisoformat(str(ev.get("ts") or "").replace("Z", "+00:00"))
            if d.tzinfo is None:
                d = d.replace(tzinfo=now.tzinfo)
        except ValueError:
            continue
        if (now - d) > _td(hours=hours):
            continue
        blob = " ".join(str(ev.get(k) or "") for k in ("status", "summary", "task"))
        if not any(k in blob for k in ("실패", "오류", "반납", "막힘", "보류")):
            continue
        for tid in set(_t3_re.findall(r"(2612\d\d-\d+)", blob)):
            cnt[tid] = cnt.get(tid, 0) + 1
    return cnt


def _t3_qlog_known(tid):
    """이미 조사기록에 있는 일인지(같은 조사 반복 금지)."""
    try:
        import sqlite3 as _sq
        c = _sq.connect("file:%s?mode=ro" % _T3_DB, uri=True)
        row = c.execute("SELECT 1 FROM entries WHERE question LIKE ? LIMIT 1", ("%" + tid + "%",)).fetchone()
        c.close()
        return bool(row)
    except Exception:
        return False


def run_top3():
    from datetime import datetime as _dt
    nummap = _t3_nummap()
    fails = _t3_recent_fails()
    items = []

    def add(kind, path, tid, title, prio, owner, extra=""):
        try:
            body = path.read_text(encoding="utf-8", errors="replace")
        except OSError:
            return
        risk, hits = _t3_words(title + " " + body[:1500])
        age = _t3_age_h(path)
        score = risk * 1.5
        try:
            score += max(0, (5 - int(prio))) * 2
        except (TypeError, ValueError):
            score += 4
        score += min(age, 48) / 12.0
        if "size: 큼" in body or "규모: 큼" in body:
            score += 2
        if owner == "any":
            score += 1
        if kind == "보류":
            score += 6
        elif kind == "제안":
            score += 2
        score += min(fails.get(tid, 0), 2) * 2
        items.append({"kind": kind, "path": path, "tid": tid, "num": nummap.get(tid, ""),
                      "title": title, "prio": prio, "owner": owner, "age": age,
                      "risk": risk, "hits": hits, "fail": fails.get(tid, 0),
                      "score": round(score, 1), "extra": extra})

    # 261224-META-R2: 후보 목록도 queue.db 정본(filename)을 먼저 쓴다. DB가 비면 폴더를 직접 훑는다.
    def _t3_paths(status):
        try:
            import sys as _s
            _sd = "/home/fred9303/.hermes/scripts"
            if _sd not in _s.path:
                _s.path.insert(0, _sd)
            import qdb_query as _qdb
            ps = _qdb.list_paths(_T3_Q, status)
            if ps:
                return ps
        except Exception:
            pass
        return list((_T3_Q / status).rglob("*.md"))

    for f in _t3_paths("대기"):
        if ".bak" in f.name:
            continue
        try:
            head = f.read_text(encoding="utf-8", errors="replace")[:2000]
        except OSError:
            continue
        m = _t3_meta(head)
        add("대기", f, m.get("id") or f.stem.split("_")[0],
            m.get("title") or f.stem, m.get("prio") or "2", m.get("owner") or "any")
    for f in _t3_paths("보류"):
        if ".bak" in f.name:
            continue
        try:
            t = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        m = _t3_meta(t[:2000])
        add("보류", f, m.get("id") or f.stem.split("_")[0],
            m.get("title") or f.stem, m.get("prio") or "2", m.get("owner") or "any",
            extra=m.get("blocked_reason") or "")
    for f in _t3_paths("제안함"):
        if ".bak" in f.name:
            continue
        try:
            t = f.read_text(encoding="utf-8", errors="replace")
        except OSError:
            continue
        head = [ln for ln in t.splitlines() if ln.strip()][:1]
        title = (head[0].lstrip("# ").strip() if head else f.stem)[:90]
        m = _t3_meta(t[:2000])
        add("제안", f, m.get("id") or f.stem.split("_")[0], title,
            m.get("prio") or "3", "결재", extra=f.name)

    items.sort(key=lambda x: -x["score"])
    picked, seen_kind, seen_ids = [], {}, set()
    for it in items:
        _tid = (it.get("tid") or "").strip()
        if _tid and _tid in seen_ids:
            continue  # 261225-TOP3-DEDUPE: 같은 ticket_id 가 한 목록에 두 번 추천되지 않게
        if seen_kind.get(it["kind"], 0) >= 2:
            continue
        picked.append(it)
        if _tid:
            seen_ids.add(_tid)
        seen_kind[it["kind"]] = seen_kind.get(it["kind"], 0) + 1
        if len(picked) == 3:
            break

    now = _dt.now()
    # 261224-META-R2: 숫자 정본은 queue.db(/api/queue-stats 와 같은 출처). 못 읽을 때만 폴더를 직접 센다.
    wait_n = doing_n = hold_n = prop_n = None
    count_src = "폴더 직접 세기"
    try:
        import sys as _s
        _sd = "/home/fred9303/.hermes/scripts"
        if _sd not in _s.path:
            _s.path.insert(0, _sd)
        import qdb_query as _qdb
        _c = _qdb.counts_all()
        if _c:
            wait_n = int(_c.get("대기", 0))
            doing_n = int(_c.get("진행중", 0))
            hold_n = int(_c.get("보류", 0))
            prop_n = int(_c.get("제안함", 0))
            count_src = "queue.db 정본"
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    if wait_n is None:
        wait_n = len([f for f in (_T3_Q / "대기").rglob("*.md") if ".bak" not in f.name])
        doing_n = len([f for f in (_T3_Q / "진행중").rglob("*.md") if ".bak" not in f.name])
        hold_n = len([f for f in (_T3_Q / "보류").rglob("*.md") if ".bak" not in f.name])
        prop_n = len([f for f in (_T3_Q / "제안함").rglob("*.md") if ".bak" not in f.name])
    lines = [
        "# 오늘의 추천 TOP 3 (자동 갱신: %s)" % now.strftime("%Y-%m-%d %H:%M"),
        "",
        "> 대기·보류·제안함·최근 실패를 리스크×효과로 줄 세운 결과입니다. 사람이 읽고 고르면 됩니다.",
        "> 이 파일은 `hermes_support_daily.py` 가 매일 자동으로 다시 씁니다(0원, LLM 미사용).",
        "",
        "[실측] 대기 %d건 · 진행중 %d건 · 보류 %d건 · 제안함 %d건 (%s, %s)"
        % (wait_n, doing_n, hold_n, prop_n, count_src, now.strftime("%H:%M")),
        "",
    ]
    if not picked:
        lines.append("## 오늘은 올릴 것이 없습니다 (대기·보류·제안함이 비어 있음)")
    for i, it in enumerate(picked, 1):
        label = it["num"] or it["tid"]
        lines.append("## %d. %s %s" % (i, label, it["title"][:70]))
        why = []
        if it["kind"] == "대기":
            why.append("대기 %.1f시간" % it["age"])
            why.append("담당 %s" % it["owner"])
        elif it["kind"] == "보류":
            why.append("보류로 막혀 있음")
            if it["extra"]:
                why.append(it["extra"][:40])
        else:
            why.append("결재만 남은 제안")
        if it["hits"]:
            why.append("리스크 낱말: " + "·".join(it["hits"][:4]))
        if it["fail"]:
            why.append("최근 24시간 실패·반납 %d회" % it["fail"])
        lines.append("- 왜: %s (점수 %.1f)" % (" / ".join(why), it["score"]))
        if _t3_qlog_known(it["tid"]):
            lines.append("- 참고: 조사기록(qlog)에 이미 있는 일입니다 — 같은 조사를 다시 하지 말고 기록을 먼저 보세요.")
        if it["kind"] == "제안":
            lines.append("- 다음 한 걸음: 전자결재함에서 이 제안을 승인하면 개발팀 티켓이 됩니다.")
            lines.append("- prompt: \"제안함의 %s 승인하고 티켓으로 올려서 진행해줘\"" % it["extra"][:60])
        else:
            lines.append("- 다음 한 걸음: %s 티켓을 먼저 끝내고 결과 네 줄을 남깁니다." % label)
            lines.append("- prompt: \"%s %s부터 진행해줘\"" % (label, it["title"][:50]))
        lines.append("")
    stale_rows = _t3_stale_inprogress(3, _t3_paths("진행중"))
    if stale_rows:
        lines.append("## ⚠️ 진행중 3시간 초과 정체 %d건 (경보만 — 자동 이동·삭제 안 함)" % len(stale_rows))
        for _sr in stale_rows:
            lines.append("- %s · %s · %.1f시간 · 담당 %s · %s" % (
                _sr["id"], _sr["folder"], _sr["age_h"], _sr["owner"], _sr["title"]))
        lines.append("")
    lines += [
        "---",
        "## 읽는 사람에게",
        "- 위 셋 중 손대고 싶은 것만 `prompt:` 줄을 그대로 눌러 말하면 됩니다.",
        "- 전체 목록과 자세한 근거: `queue_board.py list`, `공유/제안함_요약_TOP5.md`, `공유/00_시스템_지도_마스터.md`.",
        "- `인우/` 와 그 아래 `flag` 는 이 계산에서도 열지 않습니다.",
        "",
    ]
    try:
        _atomic_write_text(_T3_OUT, "\n".join(lines))
    except OSError as e:
        return "top3_write_fail(%s)" % type(e).__name__
    return "top3_ok(%d건 후보 중 3)" % len(items)
# ===== LOOP3_TOP3_END =====


# ===== FREE_LANE_STATUS_BEGIN (2026-12-24 support261224: 지원팀 무료망 상태 리포트) =====
# 하는 일: state/llm_router.json(endpoints 정본)의 무료망에 작은 공개 질문 1개씩 직접 보내
#           (261227 라우터 정본 단일화: 옛 config/free_fallback_endpoints.json 은 읽지 않음 · 롤백 ROUTER_SSOT_ENDPOINTS_V1=0)
#           실제 HTTP 상태·지연을 재어 공유/지원팀_무료망_상태.md 로 남긴다.
#           프록시 /health(0원)와 agent_team_recipes.json 7역할 매핑도 같이 적는다.
#           LLM 토큰은 쓰지 않는다(무료 망 자체를 직접 호출할 뿐).
_FREE_REPORT_OUT = SHARE / "지원팀_무료망_상태.md"
_FREE_REPORT_RECIPES = Path("/home/fred9303/.hermes/config/agent_team_recipes.json")


def _proxy_health_summary():
    """로컬 LLM 프록시 /health 를 3초 안에 읽어 제공자별 요약(없으면 빈 목록)."""
    rows = []
    try:
        import urllib.request as _u
        with _u.urlopen("http://127.0.0.1:18081/health", timeout=3) as r:
            data = json.loads(r.read().decode("utf-8", "replace"))
        for name in ("nvidia", "groq", "fireworks", "cerebras", "github_models"):
            info = data.get(name) if isinstance(data, dict) else None
            if not isinstance(info, dict):
                continue
            rows.append({"provider": name, "enabled": bool(info.get("enabled")),
                         "healthy": bool(info.get("healthy")), "keys": info.get("keys"),
                         "reason": info.get("disabled_reason")})
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return rows


def run_free_lane_report():
    """지원팀 무료망 상태 리포트를 NAS 공유/지원팀_무료망_상태.md 로 갱신한다."""
    now_s = datetime.now().strftime("%Y-%m-%d %H:%M")
    lines = ["# 지원팀 무료망 상태 (자동 갱신: %s)" % now_s, "",
             "> `free_llm_helper.probe_free_endpoints()` 가 공개 질문 1개로 실제 호출 상태를 잰 결과입니다(0토큰, 무료 경로만).",
             "> 200이지만 본문이 비면 실패로 봅니다. `/models` 목록만 200 인 곳은 대화 가능으로 보지 않습니다.", ""]
    fh = _free_helper()
    probed = []
    if fh is not None:
        try:
            probed = fh.probe_free_endpoints() or []
        except Exception:
            probed = []
    active_ok = 0
    active_n = 0
    if probed:
        lines += ["## 1. 무료 엔드포인트 실측", "",
                  "| 엔드포인트 | 상태 | 지연 | 모델 | 비고 |", "|---|---|---|---|---|"]
        for p in probed:
            eid = str(p.get("id") or "")
            if p.get("disabled"):
                lines.append("| %s | 비활성 | - | - | %s |" % (eid, str(p.get("detail") or "")[:110].replace("|", "/")))
                continue
            active_n += 1
            if p.get("ok"):
                active_ok += 1
                st = "정상"
            else:
                st = "실패(%s)" % (p.get("status") or "-")
            ms = p.get("ms") or 0
            md = str(p.get("model") or "")[:60]
            note = str(p.get("detail") or "")[:90].replace("\n", " ").replace("|", "/")
            if p.get("public_data_only"):
                note = (note + " (공개데이터 전용)").strip()
            lines.append("| %s | %s | %sms | %s | %s |" % (eid, st, ms, md, note))
        lines.append("")
    lines += ["[실측] 무료 엔드포인트 정상 %d/%d (기준 시각 %s)" % (active_ok, active_n, now_s), ""]

    ph = _proxy_health_summary()
    if ph:
        lines += ["## 2. LLM 프록시 제공자 상태 (127.0.0.1:18081/health, 0토큰)", "",
                  "| 제공자 | 사용 | 정상 | 키 | 비고 |", "|---|---|---|---|---|"]
        for row in ph:
            lines.append("| %s | %s | %s | %s | %s |" % (
                row["provider"], "켜짐" if row["enabled"] else "꺼짐", "예" if row["healthy"] else "아니오",
                row.get("keys"), str(row.get("reason") or "")[:80].replace("|", "/")))
        lines.append("")

    try:
        recipes = json.loads(_FREE_REPORT_RECIPES.read_text(encoding="utf-8"))
        roles = recipes.get("roles") or []
        if roles:
            lines += ["## 3. 지원팀 7역할 실제 호출 경로 (agent_team_recipes.json)", "",
                      "| 역할 | primary | fallback |", "|---|---|---|"]
            for it in roles:
                route = it.get("n100_route") or {}
                pri = route.get("primary") or {}
                fb = route.get("fallback") or []
                fb_s = ", ".join("%s:%s" % (x.get("endpoint"), x.get("model")) for x in fb[:3] if isinstance(x, dict))
                lines.append("| %s | %s:%s | %s |" % (
                    str(it.get("role") or "").replace("|", "/"), pri.get("endpoint"),
                    str(pri.get("model") or "").replace("|", "/"), fb_s.replace("|", "/")))
            lines.append("")
    except Exception:
        pass

    lines += ["---", "- 부르는 곳: `hermes_support_daily.py`(timer-hub daily `support-daily`)",
              "- 함께 보기: `공유/제안함_요약_TOP5.md`, `공유/오늘의_추천_TOP3.md`, `scripts/free_llm_helper.py --probe`", ""]
    try:
        _atomic_write_text(_FREE_REPORT_OUT, "\n".join(lines))
    except OSError as e:
        return "freelane_write_fail(%s)" % type(e).__name__
    return "freelane_ok(%d/%d)" % (active_ok, active_n)
# ===== FREE_LANE_STATUS_END =====


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    print("SUPPORT_DAILY:", run_proposal_top5(), run_study_tips_batch(3))
    print('TIPS_MILESTONE:', check_tips_milestone())
    print("TOP3:", run_top3())
    print("PREFERENCE:", _pref_refresh())
    print("FREELANE:", run_free_lane_report())
