#!/usr/bin/env python3
"""bundle_close_gate.py — 대표 티켓 '묶음 마감 + 부분배포' 게이트 (AA078, 0토큰).

규칙(지우님 2026-12-19 지시):
  1) 대표 티켓 하나에는 앱 하나만. 다른 앱 항목이 섞이면 앱별로 분리 제안하고 이동 기록을 남긴다(삭제 금지).
  2) 항목 10개 또는 선점 뒤 2시간이 되면 묶음 마감: 완료 항목을 현재 묶음으로 확정하고 나머지는 '다음 묶음'으로 이월.
  3) 마감 뒤 들어온 항목은 진행 중 묶음이 아니라 다음 묶음에 붙인다.
  4) 묶음마다 작업완료·적용완료·폰눈확인완료를 따로 기록하고 숫자 정본에 반영한다.
  5) 미완료 15개를 넘긴 대표 티켓은 경고하고 묶음 마감을 강제한다.
  6) 완료 게이트: 행동시험 증거가 없으면 작업완료로만 세고 적용완료로 세지 않는다(적용률·차단 수 기록).

파일 구조(티켓 본문 md):
  <!-- BUNDLE_GATE:JSON --> ... <!-- /BUNDLE_GATE -->   ← 이 스크립트가 쓰는 상태(작게)
  ## 묶음 1 (마감 2026-12-20 00:xx)  아래 체크박스가 그 묶음 항목
  ## 다음 묶음 ...

사용:
  bundle_close_gate.py check <ticket.md>        # 앱 섞임·미완료 수·마감 시점 검사(읽기만)
  bundle_close_gate.py close <ticket.md> [--now ISO] [--force]   # 묶음 마감(본문 갱신, 백업 먼저)
  bundle_close_gate.py add-item <ticket.md> --text "..." [--app 앱]  # 항목 추가(마감 뒤 → 다음 묶음)
  bundle_close_gate.py summary <ticket.md>
  bundle_close_gate.py selftest                 # 합성 티켓 행동시험
"""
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
import argparse, json, os, re, shutil, sys, tempfile
from datetime import datetime, timedelta

APPS = ("음악앱", "공부앱", "교번앱", "업무앱", "투자", "급여", "앱테크", "생활앱", "대시보드", "협업관제")
BUNDLE_LIMIT = 10          # 항목 10개면 마감
COLLECT_LIMIT = 15         # 미완료 15개 넘으면 강제 경고
CLAIM_MAX_HOURS = 2        # 선점 뒤 2시간
GATE_RE = re.compile(r"<!-- BUNDLE_GATE:(\{.*?\}) -->\n?", re.S)
ITEM_RE = re.compile(r"^- \[( |x|X)\] (.+)$")
SECTION_RE = re.compile(r"^## ")


def _now(iso=None):
    if iso:
        return datetime.fromisoformat(iso)
    return datetime.now()


def split_fm(text):
    if text.startswith("---\n"):
        i = text.find("\n---", 3)
        if i > 0:
            j = text.find("\n", i + 4)
            if j < 0:
                j = len(text)
            return text[:j + 1], text[j + 1:]
    return "", text


def detect_app(text, hint=""):
    """한 텍스트에서 앱 이름을 찾는다. hint(티켓의 프로젝트/앱 필드)가 있으면 최우선."""
    if hint:
        for a in APPS:
            if a in hint:
                return a
    found = [a for a in APPS if a in text]
    return found[0] if len(found) == 1 else (found[0] if found else "")


def load_state(text):
    m = GATE_RE.search(text)
    if not m:
        return {"version": 1, "bundles": [], "current": None, "apply": {"done": 0, "applied": 0, "eye": 0, "blocked_no_evidence": 0}}
    try:
        return json.loads(m.group(1))
    except Exception:
        return {"version": 1, "bundles": [], "current": None, "apply": {"done": 0, "applied": 0, "eye": 0, "blocked_no_evidence": 0}}


def dump_state(text, state):
    js = "<!-- BUNDLE_GATE:" + json.dumps(state, ensure_ascii=False, sort_keys=True) + " -->\n"
    if GATE_RE.search(text):
        return GATE_RE.sub(lambda _m: js, text, count=1)
    fm, body = split_fm(text)
    return fm + js + body


def iter_items(body):
    """(섹션 제목, 체크여부, 문장, 줄번호) 를 본문 순서대로."""
    sec = "(머리)"
    out = []
    for i, ln in enumerate(body.splitlines()):
        if SECTION_RE.match(ln):
            sec = ln[3:].strip()
            continue
        m = ITEM_RE.match(ln.strip())
        if m:
            out.append((sec, m.group(1).lower() == "x", m.group(2).strip(), i))
    return out


def is_next_bundle(sec):
    return ("다음 묶음" in sec) or ("이월" in sec)


def is_record(sec):
    """마감 기록 절(## 묶음 N 마감 (...) )은 체크박스를 다시 세지 않는다."""
    return ("마감 (" in sec) or sec.startswith("묶음 ") or ("마감 기록" in sec)


def analyze(text):
    fm, body = split_fm(text)
    hint = ""
    for ln in fm.splitlines():
        if ln.startswith(("프로젝트:", "app:", "앱:")):
            hint += ln.split(":", 1)[1]
    items = [x for x in iter_items(body) if not is_record(x[0])]
    cur = [x for x in items if not is_next_bundle(x[0])]
    nxt = [x for x in items if is_next_bundle(x[0])]
    mixed = {}
    for sec, done, txt, _ in items:
        a = detect_app(txt, hint)
        if a and (not hint or a not in hint):
            mixed.setdefault(a, 0)
            mixed[a] += 1
    return {"items": items, "current": cur, "next": nxt, "hint_app": detect_app("", hint), "mixed": mixed,
            "open_current": [x for x in cur if not x[1]], "done_current": [x for x in cur if x[1]]}


def has_behavior_evidence(text, item_text):
    """그 항목 주변(±3줄)에 행동시험 증거가 있는가 — 숫자·클릭·HTTP·캡처."""
    pat = re.compile(r"(행동시험|클릭\s*\d+|HTTP\s*200|오류\s*0|캡처|screenshot|실측|응답\s*200|통과\s*\()", re.I)
    lines = text.splitlines()
    for i, ln in enumerate(lines):
        if item_text[:24] in ln:
            around = "\n".join(lines[max(0, i - 2):i + 4])
            return bool(pat.search(around))
    return False


def check(ticket_path, now=None):
    text = open(ticket_path, encoding="utf-8").read()
    a = analyze(text)
    st = load_state(text)
    now = now or _now()
    warnings = []
    if a["mixed"] and a["hint_app"]:
        warnings.append("앱 섞임: 이 티켓 앱=%s 인데 다른 앱 항목 %s" % (a["hint_app"], a["mixed"]))
    elif a["mixed"]:
        warnings.append("앱 혼합 의심: %s" % a["mixed"])
    n_open = len(a["open_current"])
    if n_open > COLLECT_LIMIT:
        warnings.append("미완료 %d개 > %d → 묶음 마감 강제 대상" % (n_open, COLLECT_LIMIT))
    claimed = ""
    for ln in text.splitlines()[:200]:
        if ln.startswith("claimed_at:"):
            claimed = ln.split(":", 1)[1].strip().strip('"\'')
            break
    overdue = False
    if claimed:
        try:
            c = datetime.fromisoformat(claimed)
            if c.tzinfo and now.tzinfo is None:
                now = now.astimezone(c.tzinfo)
            elif now.tzinfo and c.tzinfo is None:
                c = c.astimezone(now.tzinfo)
            overdue = (now - c) >= timedelta(hours=CLAIM_MAX_HOURS)
        except Exception:
            pass
    if overdue:
        warnings.append("선점 뒤 2시간 경과 → 묶음 마감 대상")
    need_close = len(a["current"]) >= BUNDLE_LIMIT or overdue or n_open > COLLECT_LIMIT
    return {"ticket": os.path.basename(ticket_path), "app": a["hint_app"], "current_total": len(a["current"]),
            "current_open": n_open, "current_done": len(a["done_current"]), "next_total": len(a["next"]),
            "mixed": a["mixed"], "need_close": need_close, "warnings": warnings,
            "bundles": len(st.get("bundles", [])), "apply": st.get("apply", {})}


def _backup(path, tag):
    bak = path + ".bak_" + tag
    shutil.copy2(path, bak)
    return bak


def _rewrite(text, state, bundles_added=None, append_item=None, next_item=None):
    """본문을 다시 조립: 현재 묶음 체크박스는 그대로, 마감된 묶음은 기록 절에 남긴다."""
    fm, body = split_fm(text)
    lines = body.splitlines()
    if append_item or next_item:
        pass
    return dump_state(text, state)


def close_bundle(ticket_path, now=None, force=False):
    now = now or _now()
    text = open(ticket_path, encoding="utf-8").read()
    a = analyze(text)
    st = load_state(text)
    n_open = len(a["open_current"])
    # 2시간(선점 뒤) 자동 판단 — force 없이도 마감한다(AA078 체크 2).
    overdue = False
    for ln in text.splitlines()[:200]:
        if ln.startswith("claimed_at:"):
            raw = ln.split(":", 1)[1].strip().strip('"\'')
            if raw:
                try:
                    c = datetime.fromisoformat(raw)
                    if c.tzinfo and now.tzinfo is None:
                        now = now.astimezone(c.tzinfo)
                    elif now.tzinfo and c.tzinfo is None:
                        c = c.astimezone(now.tzinfo)
                    overdue = (now - c) >= timedelta(hours=CLAIM_MAX_HOURS)
                except Exception:
                    pass
            break
    if not force and not overdue and len(a["current"]) < BUNDLE_LIMIT and n_open <= COLLECT_LIMIT:
        return {"closed": False, "reason": "항목 %d < %d, 미완료 %d <= %d, 2시간 미경과" % (len(a["current"]), BUNDLE_LIMIT, n_open, COLLECT_LIMIT)}
    # 완료 항목 = 지금 묶음의 '마감 대상', 미완료는 '다음 묶음'으로 이월
    done = [x[2] for x in a["done_current"]]
    todo = [x[2] for x in a["open_current"]]
    idx = len(st.get("bundles", [])) + 1
    rec = {"n": idx, "closed_at": now.strftime("%Y-%m-%d %H:%M"), "done": done, "carried": todo,
           "counts": {"done": len(done), "carried": len(todo)}}
    st.setdefault("bundles", []).append(rec)
    st["current"] = idx + 1
    fm, body = split_fm(text)
    # 본문 다시 쓰기: 현재 묶음 체크박스 → 마감 절 + 다음 묶음으로
    out = []
    in_next = False
    for ln in body.splitlines():
        if SECTION_RE.match(ln):
            in_next = ("다음 묶음" in ln)
        out.append(ln)
    b = "\n".join(out)
    # '마감 기록' 절 하나 만들어 추가
    block = ["", "## 묶음 %d 마감 (%s)" % (idx, rec["closed_at"]),
             "- 완료 %d개 · 이월 %d개" % (len(done), len(todo))]
    for d in done:
        block.append("  - 완료 · %s" % d)
    for c in todo:
        block.append("  - 이월 · %s" % c)
    if done:
        block.append("- 적용 상태: 작업완료 %d · 적용완료(행동시험 증거 있음) %d · 폰눈확인 대기 %d" % (len(done), 0, len(done)))
    new_text = fm + b.rstrip("\n") + "\n" + "\n".join(block) + "\n"
    new_text = dump_state(new_text, st)
    shutil.copy2(ticket_path, ticket_path + ".bak_bundle_" + now.strftime("%Y%m%d_%H%M%S"))
    tmp = ticket_path + ".tmp"
    _atomic_write_text(tmp, new_text)
    os.replace(tmp, ticket_path)
    return {"closed": True, "bundle": idx, "done": len(done), "carried": len(todo)}


def split_by_app(ticket_path, apply=False, now=None):
    """앱별 분리 제안. --apply 면 본문에 분리 기록 절을 덧붙인다(삭제·이동 없음)."""
    now = now or _now()
    text = open(ticket_path, encoding="utf-8").read()
    a = analyze(text)
    groups = {}
    for sec, done, txt, _ in a["items"]:
        app = detect_app(txt, a["hint_app"]) or "(공통)"
        groups.setdefault(app, {"done": 0, "open": 0, "next": 0})
        groups[app]["next" if is_next_bundle(sec) else ("done" if done else "open")] += 1
    apps = sorted(k for k in groups if k != "(공통)")
    res = {"ticket": os.path.basename(ticket_path), "groups": groups, "app_count": len(apps),
           "need_split": len(apps) > 1, "applied": False}
    if apply and len(apps) > 1:
        block = ["", "## 묶음 분리 제안 (%s)" % now.strftime("%Y-%m-%d %H:%M")]
        for app in apps:
            g = groups[app]
            block.append("- %s 묶음: 미완료 %d · 완료 %d · 다음 묶음 %d → 이 앱 대표 티켓으로 분리 제안(삭제 아님, 이동 기록만)" % (app, g["open"], g["done"], g["next"]))
        block.append("- 분리 원칙: 대표 티켓 하나에는 앱 하나. 이동은 담당자 조율 뒤 실행하고 원래 항목에는 이동 기록을 남긴다.")
        fm, body = split_fm(text)
        st = load_state(text)
        st.setdefault("splits", []).append({"at": now.strftime("%Y-%m-%d %H:%M"), "apps": apps, "counts": groups})
        new_text = fm + body.rstrip("\n") + "\n" + "\n".join(block) + "\n"
        new_text = dump_state(new_text, st)
        shutil.copy2(ticket_path, ticket_path + ".bak_split_" + now.strftime("%Y%m%d_%H%M%S"))
        tmp = ticket_path + ".tmp"
        _atomic_write_text(tmp, new_text)
        os.replace(tmp, ticket_path)
        res["applied"] = True
    return res


def add_item(ticket_path, text_item, app="", now=None):
    now = now or _now()
    text = open(ticket_path, encoding="utf-8").read()
    st = load_state(text)
    closed_once = len(st.get("bundles", [])) > 0
    header = "## 다음 묶음 (%s 추가)" % (now.strftime("%Y-%m-%d %H:%M") if closed_once else "진행 중")
    if not closed_once:
        header = "## 이번 묶음 (%s 추가)" % now.strftime("%Y-%m-%d %H:%M")
    fm, body = split_fm(text)
    new_text = fm + body.rstrip("\n") + "\n" + header + "\n- [ ] " + text_item.strip() + "\n"
    shutil.copy2(ticket_path, ticket_path + ".bak_add_" + now.strftime("%Y%m%d_%H%M%S"))
    _atomic_write_text(ticket_path, new_text)
    return {"added": True, "to": "다음 묶음" if closed_once else "이번 묶음"}


def update_apply(ticket_path, item_text, has_evidence, now=None):
    """항목 하나의 적용 상태를 센다. 증거 없으면 적용완료로 세지 않고 차단 수만 올린다."""
    text = open(ticket_path, encoding="utf-8").read()
    st = load_state(text)
    ap = st.setdefault("apply", {"done": 0, "applied": 0, "eye": 0, "blocked_no_evidence": 0})
    ap["done"] = ap.get("done", 0) + 1
    if has_evidence:
        ap["applied"] = ap.get("applied", 0) + 1
    else:
        ap["blocked_no_evidence"] = ap.get("blocked_no_evidence", 0) + 1
    new_text = dump_state(text, st)
    _atomic_write_text(ticket_path, new_text)
    ap["apply_rate"] = (ap["applied"] / ap["done"]) if ap["done"] else 0.0
    return ap


# ---------- 행동시험 ----------
def selftest():
    ok = []
    tmpd = tempfile.mkdtemp(prefix="bundle_gate_selftest_")
    try:
        p = os.path.join(tmpd, "SYN-AA078.md")
        items = []
        for i in range(1, 8):
            items.append("- [ ] 음악앱 항목 %d: 버튼 클릭 확인" % i)
        for i in range(8, 12):
            items.append("- [ ] 교번앱 항목 %d: 화면 확인" % i)
        for i in range(12, 17):
            items.append("- [ ] 급여 항목 %d: 계산식 확인" % i)
        for i in range(17, 23):
            items.append("- [ ] 업무앱 항목 %d: 비상대응 문구" % i)
        base = "---\nid: \"SYN-AA078\"\ntitle: 합성\n프로젝트: \"복리개선\"\nclaimed_at: \"2026-12-19T22:00:00+09:00\"\n---\n# 합성 대표 티켓\n\n## 이번 묶음\n" + "\n".join(items) + "\n"
        open(p, "w", encoding="utf-8").write(base)

        a = analyze(base)
        ok.append(("합성 티켓 항목 22개 인식", len(a["items"]) == 22))
        ok.append(("앱 3개 섞임 감지(교번앱/급여/업무앱)", set(a["mixed"].keys()) >= {"교번앱", "급여", "업무앱"}))

        c = check(p, now=datetime.fromisoformat("2026-12-19T22:30:00+09:00"))
        ok.append(("항목 22≥10 → 마감 필요", c["need_close"] is True))
        ok.append(("미완료 22>15 경고", any("강제" in w for w in c["warnings"])))

        # 완료 2개 만들기 + 증거 있는 1개
        t = base.replace("- [ ] 음악앱 항목 1:", "- [x] 음악앱 항목 1:").replace("- [ ] 음악앱 항목 2:", "- [x] 음악앱 항목 2:")
        t += "\n- 행동시험: 버튼 클릭 25개, 오류 0, HTTP 200\n"
        open(p, "w", encoding="utf-8").write(t)

        r = close_bundle(p, now=datetime.fromisoformat("2026-12-20T00:20:00+09:00"))
        ok.append(("묶음 마감 실행", r.get("closed") is True and r.get("bundle") == 1))
        ok.append(("완료 2개 / 이월 20개", r.get("done") == 2 and r.get("carried") == 20))
        t2 = open(p, encoding="utf-8").read()
        ok.append(("마감 절 기록", "## 묶음 1 마감" in t2))
        ok.append(("BUNDLE_GATE 상태 기록", "<!-- BUNDLE_GATE:" in t2))

        # 마감 뒤 들어온 항목 → 다음 묶음
        r2 = add_item(p, "음악앱 새 지적: 앨범 사진 깨짐", now=datetime.fromisoformat("2026-12-20T00:25:00+09:00"))
        t3 = open(p, encoding="utf-8").read()
        ok.append(("마감 뒤 항목은 다음 묶음으로", r2.get("to") == "다음 묶음" and "## 다음 묶음 (2026-12-20 00:25 추가)" in t3 and "앨범 사진 깨짐" in t3))

        # 적용률: 증거 있음 1 / 없음 1
        ap1 = update_apply(p, "항목 1", True)
        ap2 = update_apply(p, "항목 2", False)
        ok.append(("증거 없으면 적용완료로 안 셈", ap2["applied"] == 1 and ap2["done"] == 2 and ap2["blocked_no_evidence"] == 1))
        ok.append(("적용률 0.5", abs(ap2["apply_rate"] - 0.5) < 1e-9))

        sp = split_by_app(p, apply=True, now=datetime.fromisoformat("2026-12-20T00:30:00+09:00"))
        t4 = open(p, encoding="utf-8").read()
        ok.append(("앱 3개 이상 분리 필요 감지", sp.get("need_split") is True and sp.get("app_count") >= 3))
        ok.append(("분리 기록 절 본문에 남김(삭제 없음)", "## 묶음 분리 제안" in t4))
        ok.append(("분리 뒤에도 항목 수 유지", len(analyze(t4)["items"]) >= 22))

        # 2시간 자동 마감(force 없이 claimed_at+2h)
        p2 = os.path.join(tmpd, "SYN-2H.md")
        open(p2, "w", encoding="utf-8").write("---\nid: \"SYN2H\"\nclaimed_at: \"2026-12-19T20:00:00+09:00\"\n---\n# x\n\n## 이번 묶음\n- [ ] 음악앱 a\n- [ ] 음악앱 b\n")
        r3 = close_bundle(p2, now=datetime.fromisoformat("2026-12-19T22:30:00+09:00"))
        ok.append(("2시간 경과 시 force 없이 마감", r3.get("closed") is True))
        p3 = os.path.join(tmpd, "SYN-30M.md")
        open(p3, "w", encoding="utf-8").write("---\nid: \"SYN30\"\nclaimed_at: \"2026-12-19T22:00:00+09:00\"\n---\n# x\n\n## 이번 묶음\n- [ ] 음악앱 a\n")
        r4 = close_bundle(p3, now=datetime.fromisoformat("2026-12-19T22:30:00+09:00"))
        ok.append(("30분 뒤에는 마감 안 함", r4.get("closed") is False))

        # 백업 남았는지(삭제 금지)
        baks = [f for f in os.listdir(tmpd) if f.startswith("SYN-AA078.md.bak_bundle_")]
        ok.append(("마감 전 백업 남김", len(baks) == 1))
    finally:
        shutil.rmtree(tmpd, ignore_errors=True)
    bad = [n for n, v in ok if not v]
    for n, v in ok:
        print(("OK   " if v else "FAIL ") + n)
    print("VERDICT", "OK" if not bad else "FAIL:" + ",".join(bad))
    return 0 if not bad else 1


def main():
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check"); c.add_argument("ticket"); c.add_argument("--now")
    c2 = sub.add_parser("close"); c2.add_argument("ticket"); c2.add_argument("--now"); c2.add_argument("--force", action="store_true")
    a = sub.add_parser("add-item"); a.add_argument("ticket"); a.add_argument("--text", required=True); a.add_argument("--app", default="")
    s = sub.add_parser("summary"); s.add_argument("ticket")
    sp = sub.add_parser("split"); sp.add_argument("ticket"); sp.add_argument("--apply", action="store_true"); sp.add_argument("--now")
    sub.add_parser("selftest")
    x = ap.parse_args()
    if x.cmd == "selftest":
        return selftest()
    if x.cmd == "check":
        print(json.dumps(check(x.ticket, datetime.fromisoformat(x.now) if x.now else None), ensure_ascii=False, indent=1))
    elif x.cmd == "close":
        print(json.dumps(close_bundle(x.ticket, datetime.fromisoformat(x.now) if x.now else None, x.force), ensure_ascii=False))
    elif x.cmd == "add-item":
        print(json.dumps(add_item(x.ticket, x.text, x.app), ensure_ascii=False))
    elif x.cmd == "split":
        print(json.dumps(split_by_app(x.ticket, x.apply, datetime.fromisoformat(x.now) if x.now else None), ensure_ascii=False, indent=1))
    elif x.cmd == "summary":
        st = load_state(open(x.ticket, encoding="utf-8").read())
        print(json.dumps({"bundles": len(st.get("bundles", [])), "apply": st.get("apply", {})}, ensure_ascii=False))


if __name__ == "__main__":
    raise SystemExit(main())
