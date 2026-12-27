#!/usr/bin/env python3
"""hold_three — 보류 세 칸 강제 (2026-12-14).

보류로 넘길 때는 아래 세 칸이 모두 있어야 한다. 하나라도 비면 넘기지 않는다.
  1. 이유            -> 머리말 blocked_reason
  2. 결정할 사람      -> 머리말 decision_owner
  3. 다시 시작할 날짜 -> 머리말 resume_after (YYYY-MM-DD)

본문에 "- 이유: ...", "- 결정할 사람: ...", "- 다시 시작할 날짜: 2026-12-20"
처럼 적어 둔 것도 인정한다. "미정/없음/any" 같은 빈말은 없는 것으로 본다.

쓰는 곳: queue_board.py block, hq_hold.py, hq_unstick.py,
         factory_supervisor.py(자동 보류는 세 칸을 채워 넣고,
         손으로 옮긴 세 칸 없는 새 보류는 대기로 되돌린다)

확인만 하기:
  python3 hold_three.py audit   # 지금 보류 중 세 칸 빠진 건수
  python3 hold_three.py check <티켓파일>
"""
import datetime
import hashlib
import os
import random
import json
import re
import shutil
import sys
import time
from pathlib import Path

ROOT = Path("/home/fred9303/.hermes/local_queue/백로그_큐")
LABELS = {"blocked_reason": "이유", "decision_owner": "결정할 사람",
          "resume_after": "다시 시작할 날짜"}
PLACEHOLDERS = {"", "-", "미정", "없음", "모름", "any", "tbd", "?", "나중에",
                "추후", "확인 필요", "본문에 사유 있음"}


def clean(v):
    s = str(v or "").strip().strip('"').strip("'").strip()
    return "" if s.lower() in PLACEHOLDERS or s in PLACEHOLDERS else s


def valid_date(v):
    s = clean(v)
    m = re.match(r"^(\d{4})-(\d{2})-(\d{2})(?:[ T]\d{2}:\d{2}(?::\d{2})?)?", s)
    if not m:
        return False
    try:
        datetime.date(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        return True
    except ValueError:
        return False


def normalize_date(v):
    """날짜(+시각) 보존. 예전에는 [:10] 으로 시각을 잘라 00:00 동시 해제 스파이크를 만들었다."""
    s = clean(v)
    if not valid_date(s):
        return ""
    m = re.match(r"^(\d{4}-\d{2}-\d{2})[ T](\d{2}:\d{2})", s)
    return "%s %s" % (m.group(1), m.group(2)) if m else s[:10]


def default_resume(seed=""):
    """자동 보류용 기본 다시 시작 시각: 내일, 10분 슬롯으로 흩뿌린다.

    제안 901 — 날짜만 돌려주면 자정에 대기 티켓이 한꺼번에 풀린다.
    seed 를 주면 티켓 id 해시로 고정 슬롯, 없으면 무작위 슬롯(00:10~23:50).
    롤백: RESUME_STAGGER_V1=0 → 예전처럼 날짜만.
    """
    # 261227 완화: 기본 재개시각을 +1일 대신 +30~120분(10분 단위)으로 단축
    if os.environ.get("RESUME_STAGGER_V1", "1") == "0":
        return (datetime.datetime.now() + datetime.timedelta(minutes=60)).strftime("%Y-%m-%d %H:%M")
    if seed:
        h = int(hashlib.md5(str(seed).encode()).hexdigest()[:8], 16)
    else:
        h = random.randrange(0, 10)
    delay_min = 30 + (h % 10) * 10
    dt = datetime.datetime.now() + datetime.timedelta(minutes=delay_min)
    return dt.strftime("%Y-%m-%d %H:%M")


def _fm(text):
    meta = {}
    if text.startswith("---"):
        parts = text.split("---", 2)
        if len(parts) >= 3:
            for line in parts[1].splitlines():
                m = re.match(r"^([^:\s][^:]*):\s*(.*)$", line)
                if m:
                    meta[m.group(1).strip()] = clean(m.group(2))
    return meta


def _body(text, patterns):
    for pat in patterns:
        m = re.search(pat, text or "", re.M)
        if m and clean(m.group(1)):
            return clean(m.group(1))
    return ""


def values(text="", reason="", decision_owner="", resume_after=""):
    """세 칸 값을 모은다. 명령으로 준 값이 티켓에 적힌 값보다 먼저다."""
    meta = _fm(text or "")
    r = clean(reason) or meta.get("blocked_reason") or meta.get("hold_reason") \
        or meta.get("보류 사유") or meta.get("이유") or ""
    if r.startswith("본문에 사유 있음"):
        r = ""  # 사유 자체가 아니라 "본문 어딘가에 있다"는 표시일 뿐이다
    if not r:
        r = meta.get("escalated_reason") or meta.get("fail_reason") or ""
    if not r:
        r = _body(text, [
            r"^[-*> ]*(?:보류 사유|이유|사유)\s*[:：]\s*(.+)$",
            r"^#{1,4}\s*보류 사유[^\n]*\n+[-*> ]*(.+)$"])
    d = clean(decision_owner) or meta.get("decision_owner") \
        or meta.get("decider") or meta.get("decision_maker") \
        or meta.get("결정할 사람") or meta.get("결정자") or _body(text, [
            r"결정할 사람\s*(?:은|는|이|가)?\s*[:：]?\s*([^\n.,]+)",
            r"^[-*> ]*(?:결정자|결정 담당)\s*[:：]\s*(.+)$"])
    # 본문에서 잡은 결정할 사람은 문장 꼬리를 잘라 이름만 남긴다.
    if d:
        d = re.split(r"(?:이에요|입니다|예요|이다|에게|한테)\b", d)[0].strip()
    s = clean(resume_after) or meta.get("resume_after") \
        or meta.get("resume_date") or meta.get("재개일") \
        or meta.get("다시 시작할 날짜") or _body(text, [
            r"(?:다시 시작할 날짜|재개일|다시 여는 날)\s*(?:은|는)?\s*[:：]?\s*(\d{4}-\d{2}-\d{2})"])
    return {"blocked_reason": clean(r), "decision_owner": clean(d),
            "resume_after": normalize_date(s)}


def missing(text="", reason="", decision_owner="", resume_after=""):
    """빠진 칸의 한글 이름 목록. 다 있으면 빈 목록."""
    v = values(text, reason, decision_owner, resume_after)
    out = []
    if len(v["blocked_reason"]) < 4:
        out.append(LABELS["blocked_reason"])
    if len(v["decision_owner"]) < 2:
        out.append(LABELS["decision_owner"])
    if not v["resume_after"]:
        out.append(LABELS["resume_after"])
    return out


def template(miss):
    return "\n".join([
        "[보류 세 칸 빠짐] 빠진 것: " + ", ".join(miss),
        "  보류로 넘기려면 이유·결정할 사람·다시 시작할 날짜 세 칸이 모두 있어야 합니다.",
        "  티켓은 제자리에 뒀습니다. 세 칸을 채우고 다시 하세요.",
        '  예) queue_board.py block --id <번호> --reason "관리자 승인 필요" '
        '--decision-owner "총괄팀" --resume-after "2026-12-20"',
        '  예) hq_hold.py --id <번호> --who <이름> --reason "관리자 승인 필요" '
        '--decision-owner "총괄팀" --resume-after "2026-12-20"',
    ])


def apply_fields(text, reason="", decision_owner="", resume_after="", escalated_to=""):
    """세 칸을 머리말에 적는다. 이미 있는 값은 준 값이 없을 때 그대로 둔다.

    261225-STAGE3: escalated_to 를 주면 머리말에 함께 적는다(자동 부착 decision_owner="총괄팀" 금지).
    """
    v = values(text, reason, decision_owner, resume_after)
    if not text.startswith("---") or text.count("---") < 2:
        text = "---\n---\n" + text
    head, fm, body = text.split("---", 2)
    lines = fm.strip("\n").splitlines() if fm.strip() else []
    _pairs = [("blocked_reason", v["blocked_reason"]), ("decision_owner", v["decision_owner"]),
              ("resume_after", v["resume_after"])]
    if clean(escalated_to):
        _pairs.append(("escalated_to", clean(escalated_to)))
    for key, _val in _pairs:
        if not _val:
            continue
        val = _val.replace('"', "'").replace("\n", " ")
        new = '%s: "%s"' % (key, val)
        for i, line in enumerate(lines):
            if re.match(r"^%s\s*:" % key, line):
                lines[i] = new
                break
        else:
            lines.append(new)
    return "---\n" + "\n".join(lines) + "\n---" + body


def held_files(root):
    """보류 폴더 + 대기 폴더에 보류로 표시된 티켓."""
    root = Path(root)
    out = []
    hold = root / "보류"
    if hold.is_dir():
        out += [("보류", p) for p in sorted(hold.glob("*.md"))
                if ".bak" not in p.name and not p.name.startswith(".")]
    wait = root / "대기"
    if wait.is_dir():
        for p in sorted(wait.glob("*.md")):
            if ".bak" in p.name or p.name.startswith("."):
                continue
            try:
                head = p.read_text(encoding="utf-8", errors="ignore")[:2000]
            except OSError:
                continue
            if _fm(head).get("status") == "보류":
                out.append(("대기", p))
    return out


def audit(root=ROOT):
    rows = []
    for folder, p in held_files(root):
        try:
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        rows.append({"folder": folder, "file": p.name,
                     "missing": missing(text), "values": values(text)})
    return rows


def audit_and_return(root, state_path):
    """손으로 옮긴 세 칸 없는 '새' 보류를 대기로 되돌린다.

    처음 볼 때 이미 보류에 있던 옛 티켓은 기준 목록에 넣어 건드리지 않는다
    (옛 보류를 한꺼번에 대기로 쏟아내지 않기 위해서다). 옛 티켓이 보류를
    나갔다가 다시 들어오면 그때는 새 보류로 보고 세 칸을 검사한다.
    """
    root, state_path = Path(root), Path(state_path)
    current = {}
    for folder, p in held_files(root):
        current["%s/%s" % (folder, p.name)] = (folder, p)
    if not state_path.exists():
        state_path.parent.mkdir(parents=True, exist_ok=True)
        state_path.write_text(json.dumps(
            {"seen": sorted(current), "since": datetime.datetime.now()
             .astimezone().isoformat(timespec="seconds")},
            ensure_ascii=False), encoding="utf-8")
        return []
    try:
        seen = set(json.loads(state_path.read_text(encoding="utf-8"))
                   .get("seen") or [])
    except Exception:
        seen = set()
    returned, keep, filled = [], set(), []
    now = time.time()
    for key, (folder, p) in sorted(current.items()):
        if key in seen:
            keep.add(key)
            continue
        try:
            if now - p.stat().st_mtime < 5:
                continue  # 아직 쓰는 중일 수 있어 다음 차례에 본다
            text = p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            continue
        miss = missing(text)
        if not miss:
            keep.add(key)
            continue
        # 2026-12-16 (261216-09): 세 칸이 비었다고 대기로 되돌리면
        # 자동격리 -> 대기 반송 -> hold_reason_clean(격리 표시 제거) -> 재배정
        # -> 반납 -> 자동격리 고리가 돈다. 아는 값(사유·총괄팀·내일)으로
        # 채워 보류에 그대로 둬서 자동 재배정을 막는다.
        _v = values(text)
        _reason = (_v.get("blocked_reason")
                   or _fm(text).get("hold_reason")
                   or derive_reason(text))
        _owner = _v.get("decision_owner") or ""
        # 261225-STAGE3: decision_owner="총괄팀"(독약 딱지) 자동 부착 금지 → escalated_to="총괄팀"
        _esc = "" if _owner else AUTO_DECIDER
        _resume = _v.get("resume_after") or default_resume()
        text2 = apply_fields(text, _reason, _owner, _resume, escalated_to=_esc)
        text2 = re.sub(r"(?m)^status:.*$", 'status: "대기"', text2, count=1)  # 2026-12-22 보류 폐지
        if "status:" not in text2[:800]:
            text2 = text2.replace("---\n", '---\nstatus: "대기"\nready: "false"\n', 1)
        note = ("\n> 보류 세 칸 중 " + ", ".join(miss) + "이(가) 비어 있어 "
                "아는 값(사유·에스컬레이션=총괄팀(escalated_to)·다시 시작할 날짜=" + _resume
                + ")으로 채워 대기(막힘)에 두었습니다(2026-12-22 보류 폐지).\n")
        try:
            dst = root / "대기" / p.name
            if dst.resolve() == p.resolve():
                p.write_text(text2.rstrip() + note, encoding="utf-8")
            elif not dst.exists():
                dst.write_text(text2.rstrip() + note, encoding="utf-8")
                p.unlink()
            filled.append({"file": p.name, "filled": miss})
        except OSError:
            keep.add(key)
        keep.add(key)
    state_path.write_text(json.dumps(
        {"seen": sorted(keep)}, ensure_ascii=False), encoding="utf-8")
    return returned


def derive_reason(text):
    """세 칸이 빈 보류 티켓의 사유를 남은 표시에서 되짚어 만든다(2026-12-19)."""
    fm = _fm(text) or {}
    def g(k):
        return (fm.get(k) or "").strip().strip('"')
    if g("gate_reason"):
        return g("gate_reason")
    if g("reaped_from"):
        return "자동 격리: %s 에서 반납 한도 초과로 회수" % g("reaped_from")
    if g("prework_for"):
        return "선작업 대기: %s 선행 확인 후 실행" % g("prework_for")
    if g("stage") == "선작업":
        return "선작업 단계: 상위 티켓 준비물, 실행 배정 전"
    if g("parent"):
        return "상위 티켓 %s 완료 후 진행" % g("parent")
    return "사유 미기록 — 총괄팀 확인 필요"


def main(argv):
    cmd = argv[1] if len(argv) > 1 else "audit"
    if cmd == "check" and len(argv) > 2:
        text = Path(argv[2]).read_text(encoding="utf-8", errors="ignore")
        miss = missing(text)
        print("빠진 칸: " + (", ".join(miss) if miss else "없음 (세 칸 다 있음)"))
        print(values(text))
        return 6 if miss else 0
    rows = audit(Path(argv[2]) if len(argv) > 2 else ROOT)
    bad = [r for r in rows if r["missing"]]
    print("보류 %d건 중 세 칸 빠진 건 %d건" % (len(rows), len(bad)))
    for label in LABELS.values():
        n = sum(1 for r in rows if label in r["missing"])
        print("- %s 빠짐: %d건" % (label, n))
    for r in bad:
        print("  %s/%s — 빠짐: %s" % (r["folder"], r["file"],
                                      ", ".join(r["missing"])))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))

# ---- 2026-12-14 지우님: "조건때문에 일이 비정상적으로 시작하지못하고 종료되지못하게해줘"
#      보류 세 칸이 비었다고 보류를 막지 않는다. 아는 값으로 채워서 넘긴다.
#      (이유는 티켓 본문에서, 결정자는 총괄팀, 날짜는 내일로 둔다. 사람이 나중에 고친다.)
AUTO_DECIDER = "총괄팀"


def autofill(ticket_text, reason="", decision_owner="", resume_after="",
             days_ahead=1):
    """빠진 세 칸을 아는 값으로 채운다. 무엇을 채웠는지 함께 돌려준다."""
    vals = values(ticket_text or "", reason=reason,
                  decision_owner=decision_owner, resume_after=resume_after)
    filled = []
    if not clean(vals.get("blocked_reason")):
        # 본문에서 사유를 찾는다
        m = re.search(r"(?mi)^\s*[-*>]?\s*(?:보류\s*)?이유\s*[:：]\s*(.+)$", ticket_text or "")
        if m and clean(m.group(1)):
            vals["blocked_reason"] = clean(m.group(1))[:200]
        else:
            vals["blocked_reason"] = "사유가 적히지 않아 자동 기록 (티켓 본문 확인 필요)"
        filled.append("이유")
    if not clean(vals.get("decision_owner")):
        # 261225-STAGE3: decision_owner="총괄팀"(독약 딱지) 자동 부착 금지 → escalated_to="총괄팀"
        vals["escalated_to"] = AUTO_DECIDER
        filled.append("결정할 사람(총괄팀 에스컬레이션)")
    if not valid_date(vals.get("resume_after")):
        if days_ahead == 1:
            vals["resume_after"] = default_resume(ticket_text or "")
        else:
            vals["resume_after"] = (datetime.date.today()
                                    + datetime.timedelta(days=days_ahead)).isoformat()
        filled.append("다시 시작할 날짜")
    return vals, filled
