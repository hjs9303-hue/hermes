#!/usr/bin/env python3
"""자율 발굴 루프 (261216-59) — 하루 두 번, 무지시로 개선 후보를 찾아 교차검토 후 티켓화.

흐름
  1) 신호 모으기: 큐 숫자(improvement_scan) + 최근 실패/교훈(qlog) + 보류·제안함 적체.
  2) 4분면 분류: 긴급중요 · 중요여유 · 긴급단순 · 나중에.
  3) 후보 문장 쓰기(무토큰 규칙). 제안함 기존 제목과 유사도로 중복 제거.
  4) AI 2인 교차검토: 로컬 LLM 프록시(127.0.0.1:18081)의 서로 다른 모델 2개에게
     "이 후보가 지금 티켓으로 만들 만한가?" 를 각각 묻고 **둘 다 찬성**일 때만 통과.
  5) 안전선 검사: 돈·삭제·보안·큰구조·외부발송 낱말이 있으면 자동 티켓 금지 → 제안함에만 남김.
  6) 통과한 것은 queue_board.py add --approved 로 티켓을 만들고, 1줄 요약을
     ~/.hermes/state/auto_discovery_last.json 에 남기고 브리지 /events 로 한 줄 알린다.

쓰는 법
  python3 auto_discovery_loop.py --dry-run     # 아무것도 쓰지 않고 판정만 출력
  python3 auto_discovery_loop.py               # 실제 실행(회차당 자동 티켓 최대 2건)
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import time
import urllib.request
from datetime import datetime, timedelta, timezone

HOME = os.path.expanduser("~")
HERMES = os.path.join(HOME, ".hermes")
SHARE = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
QUEUE = os.path.join(SHARE, "백로그_큐")
PROPOSALS = os.path.join(QUEUE, "제안함")
STATE = os.path.join(HERMES, "state", "auto_discovery_last.json")
DASH_JSON = os.path.join(HERMES, "services", "runtime", "dashboard", "auto_discovery_status.json")
SEEN = os.path.join(HERMES, "state", "auto_discovery_seen.json")
SCAN = os.path.join(SHARE, "improvement_scan.py")
QBOARD = os.path.join(HERMES, "scripts", "queue_board.py")
LLM = "http://127.0.0.1:18081/v1/chat/completions"
MODELS = ("nvidia/nemotron-3-ultra-550b-a55b", "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning")
BR = "http://127.0.0.1:8090/events"
KST = timezone(timedelta(hours=9))

MAX_AUTO_TICKETS = 1          # 회차당 자동 티켓 상한
DEDUP_JACCARD = 0.50          # 제안함 제목과 이보다 비슷하면 이미 있는 후보

# 자동 티켓 금지 낱말(돈·삭제·보안·큰 구조·외부 발송)
DANGER = re.compile(
    r"(삭제|지우(?!님)|돈|결제|과금|유료|구독|환불|송금|이체|비밀번호|토큰|키\s*발급|"
    r"인증|권한|방화벽|포트\s*개방|외부\s*발송|메일\s*발송|문자\s*발송|"
    r"DB\s*스키마|마이그레이션|전체\s*이관|아키텍처\s*재설계|서비스\s*신설)")

STOP = set("그리고 그러나 하지만 이거 저거 이것 무엇 어디 언제 왜 어떻게 우리 지금 그냥 좀 더 잘 안 못 "
           "파일 앱 티켓 기록 문제 확인 방법 결과 과정 원인".split())


def now_str():
    return datetime.now(KST).isoformat(timespec="seconds")


def toks(s):
    # 숫자는 매 회차 바뀌므로 지운다(같은 후보가 '35개'→'36개'로 새 글처럼 보이던 중복 원인)
    s2 = re.sub(r"\d+", "", (s or "").lower())
    ws = re.findall(r"[가-힣]{2,}|[A-Za-z_][A-Za-z0-9_.]{2,}", s2)
    return {w for w in ws if w not in STOP}


def jac(a, b):
    if not a or not b:
        return 0.0
    return len(a & b) / len(a | b)


def run_scan():
    """improvement_scan.py 를 돌려 숫자 신호를 받는다(무토큰)."""
    try:
        r = subprocess.run([sys.executable, SCAN], capture_output=True, text=True, timeout=40)
        return json.loads((r.stdout or "").strip().splitlines()[-1])
    except Exception:
        return {}


def proposal_titles():
    """제안함 파일의 frontmatter title 을 읽어 제목 토큰을 돌려준다(파일이름만 보면 중복을 못 잡는다)."""
    out = []
    try:
        for n in os.listdir(PROPOSALS):
            if not n.endswith(".md"):
                continue
            title = n[:-3].replace("_", " ")
            try:
                with open(os.path.join(PROPOSALS, n), encoding="utf-8", errors="ignore") as f:
                    head = f.read(1200)
                m = re.search(r'^title:\s*"?([^"\n]+)', head, re.M)
                if m:
                    title = m.group(1)
            except OSError as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
            out.append((n[:-3], toks(title)))
    except OSError as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return out


def existing_auto_ticket_titles():
    """대기·진행중에 이미 있는 자율발굴 티켓 제목(중복 생성 방지)."""
    out = []
    for sub in ("대기", "진행중"):
        base = os.path.join(QUEUE, sub)
        for root, _dirs, files in os.walk(base):
            for n in files:
                if not n.endswith(".md"):
                    continue
                title = n[:-3].replace("_", " ")
                out.append(toks(title))
    return out


def recent_lessons(days=3, limit=40):
    """조사기록(qlog)에서 최근 5-Why 실패·함정을 읽는다(있으면)."""
    try:
        import sqlite3
        db = os.path.join(HERMES, "investigation_log.db")
        if not os.path.exists(db):
            return []
        c = sqlite3.connect(db, timeout=10)
        cut = (datetime.now(KST) - timedelta(days=days)).strftime("%Y-%m-%d")
        rows = c.execute(
            "SELECT id, question FROM entries WHERE created >= ? AND COALESCE(status,'')!='dup' "
            "ORDER BY uses DESC, id DESC LIMIT ?", (cut, limit)).fetchall()
        return [r[1] for r in rows]
    except Exception:
        return []


def build_candidates(scan, lessons):
    """숫자 신호 → 4분면 후보(규칙 기반, 토큰 0)."""
    cands = []
    q = scan.get("대기", 0)
    hold = scan.get("보류", 0)
    hold_ready = scan.get("보류_ready_true", 0)
    prop = scan.get("제안함", 0)
    doing = scan.get("진행중", 0)
    empty = scan.get("진행중_빈폴더", 0)
    struct = scan.get("대기_구조", 0)

    if empty >= 15:
        cands.append(dict(quad="긴급중요", score=90,
                          title="진행중 빈 폴더 %d개 정리 — 폴더만 남아 회수·집계가 흔들린다" % empty,
                          why="진행중 폴더 중 %d개가 티켓 0건(빈 폴더)이다. 폴더 수가 부풀어 회수·집계가 흔들린다." % empty,
                          act="진행중/*/ 빈 폴더에 README 한 줄(빈 폴더 안내)을 남기거나 queue_board normalize 로 정리"))
    if hold_ready >= 50:
        cands.append(dict(quad="중요여유", score=70,
                          title="보류 %d건 중 ready=true %d건 — 다시 볼 날짜 지난 것부터 대기로" % (hold, hold_ready),
                          why="보류 %d건 중 %d건이 ready=true다. resume_after 가 지난 것은 대기로 돌려야 큐가 돈다." % (hold, hold_ready),
                          act="resume_after 지난 보류만 대기로 되돌리는 한 줄(지우님 지시 2026-12-14 규칙 그대로)"))
    if q >= 45 and struct >= 10:
        cands.append(dict(quad="긴급단순", score=60,
                          title="대기 %d건 중 구조 티켓 %d건 — 대표 1건으로 묶어 줄이기" % (q, struct),
                          why="대기 %d건 중 %d건이 협업관제_큐구조다. 같은 파일을 다투는 티켓이 많다." % (q, struct),
                          act="같은 files: 를 가진 구조 티켓을 대표 1건으로 합친다(티켓 merge 규칙)"))
    if prop >= 25:
        cands.append(dict(quad="나중에", score=40,
                          title="제안함 %d건 적체 — 오래된 것부터 오늘 하루 3건만 검토" % prop,
                          why="제안함 %d건이 쌓였다. 한 번에 다 보지 말고 가장 오래된 3건만." % prop,
                          act="제안함 가장 오래된 3건의 찬반 근거를 한 줄씩 적어 총괄팀에 넘김"))
    return cands


def llm_review(model, cand):
    """AI 교차검토 한 명분. 찬성/반대와 이유 한 줄."""
    prompt = (
        "너는 부산교통공사 근무표앱·공무 자동화를 만드는 팀의 검토자다.\n"
        "아래 개선 후보를 지금 티켓으로 만들 가치가 있는지 냉정하게 판단해라.\n"
        "규칙: 돈·삭제·보안·큰 구조 변경이면 반대. 근거가 숫자(건수)로 보이면 찬성.\n"
        "반드시 첫 줄에 '찬성' 또는 '반대' 한 낱말, 둘째 줄에 이유 30자 이내.\n\n"
        "제목: %s\n근거: %s\n할 일: %s\n4분면: %s\n" % (
            cand["title"], cand["why"], cand["act"], cand["quad"]))
    body = json.dumps({
        "model": model,
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 700,
        "temperature": 0.1,
    }, ensure_ascii=False).encode("utf-8")
    req = urllib.request.Request(LLM, data=body, headers={"Content-Type": "application/json", "x-hermes-agent": "auto_discovery_loop"})
    try:
        with urllib.request.urlopen(req, timeout=45) as r:
            res = json.loads(r.read().decode("utf-8", "replace"))
        msg = ((res.get("choices") or [{}])[0].get("message") or {})
        txt = (msg.get("content") or "").strip()
        if not txt:
            # 추론 모델은 content 가 비고 reasoning_content 에만 답이 올 때가 있다
            rc = (msg.get("reasoning_content") or "").strip()
            m2 = re.findall(r"(찬성|반대)", rc)
            if m2:
                txt = m2[-1]
            else:
                txt = ""
        yes = txt.lstrip().startswith("찬성")
        return {"model": model, "ok": True, "vote": "찬성" if yes else "반대",
                "note": txt.replace("\n", " ")[:80]}
    except Exception as e:
        return {"model": model, "ok": False, "vote": "", "note": str(e)[:60]}



# === [ZERO_PREFILTER_V1] LLM 교차검토 전 0원 사전 필터 (kr3 2026-12-22) ===
ZERO_PREFILTER_V1 = os.environ.get("ZERO_PREFILTER_V1", "1") not in ("0", "false", "False", "off", "")
ZERO_PREFILTER_JACCARD = 0.35   # 0.50(중복 스킵)보다 느슨: 비슷한 것도 LLM 안 보냄


def zero_prefilter(cand, seen_titles):
    """LLM 호출 전 0원 사전 필터. 사유 문자열 반환('' 이면 LLM 보낼 만함)."""
    if not ZERO_PREFILTER_V1:
        return ""
    t = toks(cand.get("title", ""))
    if len(t) < 3:
        return "제목 토큰 3개 미만(신호 약함)"
    for n, tt in seen_titles:
        if tt and jac(t, tt) >= ZERO_PREFILTER_JACCARD:
            return "이미 제안함·대기에 비슷한 제목(%s, %.2f)" % (n or "-", jac(t, tt))
    if not re.search(r"\d", cand.get("title", "") + cand.get("why", "")):
        return "숫자 근거 없음"
    return ""
# === /ZERO_PREFILTER_V1 ===

def write_proposal(cand, review):
    """제안함에 후보를 남긴다(항상). 파일 이름에 날짜·해시."""
    os.makedirs(PROPOSALS, exist_ok=True)
    h = hashlib.sha1(cand["title"].encode("utf-8")).hexdigest()[:8]
    fn = "%s_자율발굴_%s_%s.md" % (datetime.now(KST).strftime("%Y-%m-%d"), cand["quad"], h)
    path = os.path.join(PROPOSALS, fn)
    if os.path.exists(path):
        return path
    rv = " / ".join("%s:%s(%s)" % (r["model"].split("/")[-1], r["vote"] or "응답없음", r["note"]) for r in review)
    txt = (
        "---\nid: auto-discovery-%s\nowner: \"any\"\nprio: 2\nstatus: 제안\ntitle: \"%s\"\n"
        "ready: false\nsource: auto_discovery\ncreated: \"%s\"\n---\n\n"
        "# 자율 발굴 후보 (%s · %s)\n\n"
        "- **왜**: %s\n- **할 일**: %s\n- **AI 2인 교차검토**: %s\n- **안전선**: %s\n"
    ) % (h, cand["title"].replace('"', "'"), now_str(), cand["quad"], now_str(),
         cand["why"], cand["act"], rv,
         "위험 낱말 있음 → 자동 티켓 안 함(제안함에만)" if cand.get("danger") else "통과(돈·삭제·보안·큰구조 아님)")
    with open(path, "w", encoding="utf-8") as f:
        f.write(txt)
    return path


def make_ticket(cand):
    r = subprocess.run([sys.executable, QBOARD, "add", "--title", cand["title"][:90],
                        "--priority", "2", "--size", "작음", "--owner", "any",
                        "--source", "auto_discovery", "--approved",
                        "--content", "%s\n\n- 왜: %s\n- 할 일: %s\n- AI 2인 교차검토 통과" % (
                            cand["title"], cand["why"], cand["act"])],
                       capture_output=True, text=True, timeout=60)
    return (r.stdout or r.stderr or "").strip()[-200:]


def notify(text):
    try:
        sys.path.insert(0, os.path.join(HERMES, "scripts"))
        from hermes_secrets import bridge_token
        tk = bridge_token()
        if not tk:
            return False
        ev = {"agent": "auto_discovery", "task": "자율 발굴 루프", "status": "note",
              "summary": text[:400]}
        req = urllib.request.Request(BR, data=json.dumps(ev, ensure_ascii=False).encode(),
                                     headers={"Authorization": "Bearer " + tk,
                                              "Content-Type": "application/json"},
                                     method="POST")
        urllib.request.urlopen(req, timeout=15).read()
        return True
    except Exception:
        return False


def main():
    # [0-TOKEN-GATE-261221] 제안함 >= 20건이면 LLM 교차검토 생략(0토큰)
    import glob as _g, sys as _s
    if '--force' not in _s.argv:
        _cnt = len(_g.glob('/home/fred9303/.hermes/local_queue/백로그_큐/제안함/*.md'))
        if _cnt >= 20:
            print(f'[0-token gate] 제안함 {_cnt}건 >= 20건이므로 LLM 발굴 생략')
            return 0
    ap = argparse.ArgumentParser()
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-llm", action="store_true")
    a = ap.parse_args()

    scan = run_scan()
    lessons = recent_lessons()
    cands = build_candidates(scan, lessons)
    seen_titles = proposal_titles() + [(None, t) for t in existing_auto_ticket_titles()]

    if not cands:
        out = {"ok": True, "ts": now_str(), "candidates": 0, "note": "신호 임계값 미달 — 할 일 없음",
               "scan": scan}
        print(json.dumps(out, ensure_ascii=False))
        if not a.dry_run:
            out["line"] = "자율 발굴 %s · 후보 0 (신호 임계값 미달)" % datetime.now(KST).strftime("%m-%d %H:%M")
            save_state(out)
        return 0

    # 중복 제거 + 위험 낱말 표시
    fresh = []
    merged = []
    for c in cands:
        t = toks(c["title"])
        dup = [(n, tt) for n, tt in seen_titles if jac(t, tt) >= DEDUP_JACCARD]
        if dup:
            # 261219-289 (keyring_2 2026-12-19): 같은 제안이면 새 파일을 만들지 않고
            # 기존 제안 파일 끝에 근거를 덧붙인다(제안함 파일 수가 늘지 않게).
            n0 = dup[0][0]
            if n0 and not a.dry_run:
                try:
                    pp = os.path.join(PROPOSALS, n0 if n0.endswith(".md") else n0 + ".md")
                    if os.path.exists(pp):
                        with open(pp, "a", encoding="utf-8") as _f:
                            _f.write("\n- **겹치는 자율발굴 덧붙임 (%s)**: %s / 왜: %s\n"
                                     % (now_str(), c["title"][:120], c.get("why", "")[:200]))
                        merged.append(n0)
                except OSError as _io_exc:
                    print(f"[io_warn] {_io_exc}", file=sys.stderr)
            continue
        c["danger"] = bool(DANGER.search(c["title"] + " " + c["why"] + " " + c["act"]))
        fresh.append(c)

    decisions = []
    made = 0
    # 교차검토는 모델 2개를 동시에 돌린다(느린 순차 호출 방지)
    from concurrent.futures import ThreadPoolExecutor
    pool = ThreadPoolExecutor(max_workers=6)
    for c in fresh[:3]:
        review = []
        _zwhy = "" if a.no_llm else zero_prefilter(c, seen_titles)
        if _zwhy:
            c["zero_prefilter"] = _zwhy
        if not a.no_llm and not _zwhy:
            futs = [pool.submit(llm_review, m, c) for m in MODELS]
            review = [f.result() for f in futs]
        agree = (not a.no_llm) and (not _zwhy) and all(r.get("vote") == "찬성" for r in review) and len(review) == 2
        c["agree"] = agree
        c["review"] = review
        path = None
        if not a.dry_run:
            path = write_proposal(c, review)
        ticket = None
        if agree and not c["danger"] and made < MAX_AUTO_TICKETS and not a.dry_run:
            ticket = make_ticket(c)
            made += 1
        decisions.append({"title": c["title"][:80], "quad": c["quad"],
                          "agree": agree, "danger": c["danger"],
                          "zero_prefilter": c.get("zero_prefilter", ""),
                          "review": review, "proposal": path, "ticket": ticket})

    pool.shutdown(wait=False)
    out = {"ok": True, "ts": now_str(), "candidates": len(cands), "fresh": len(fresh),
           "merged": len(merged), "auto_tickets": made, "decisions": decisions, "scan": scan}
    print(json.dumps(out, ensure_ascii=False, indent=1))

    if not a.dry_run:
        line = "자율 발굴 %s · 후보 %d · 통과 %d · 자동티켓 %d%s" % (
            datetime.now(KST).strftime("%m-%d %H:%M"), len(cands),
            sum(1 for d in decisions if d["agree"]), made,
            (" · " + decisions[0]["title"][:40]) if decisions else "")
        save_state({"ts": out["ts"], "line": line, "auto_tickets": made,
                    "decisions": [{k: d[k] for k in ("title", "quad", "agree", "danger")} for d in decisions]})
        notify(line)
    return 0


def save_state(obj):
    try:
        os.makedirs(os.path.dirname(STATE), exist_ok=True)
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(obj, f, ensure_ascii=False)
        # 대시보드 협업 관제 홈에 1줄로 보일 자료(정적 json)
        with open(DASH_JSON, "w", encoding="utf-8") as f:
            json.dump({"ts": obj.get("ts") or now_str(), "line": obj.get("line") or "",
                       "auto_tickets": obj.get("auto_tickets", 0),
                       "candidates": obj.get("candidates", 0)}, f, ensure_ascii=False)
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    sys.exit(main())
