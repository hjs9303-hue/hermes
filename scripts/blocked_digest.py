#!/usr/bin/env python3
"""막힌 대기 티켓을 사유별로 묶어 총괄팀에 한 줄로 넘긴다.

사용:  blocked_digest.py            # 미리보기만
       blocked_digest.py --send     # 총괄팀에 알림 발송
"""
import glob, os, re, sys, subprocess, collections, time

B = os.path.expanduser("~/.hermes/local_queue/백로그_큐")
D = os.path.join(B, "대기")
NOTIFY = os.path.expanduser("~/.hermes/scripts/notify_ev.py")


def fm(head, k):
    m = re.search(r'(?m)^%s:\s*"?(.*?)"?\s*$' % k, head)
    return m.group(1).strip() if m else ""


def scan():
    items = []
    for p in sorted(glob.glob(os.path.join(D, "*.md"))):
        t = open(p, encoding="utf-8", errors="replace").read()
        head = t.split("---")[1] if t.startswith("---") else ""
        m = re.search(r"(?m)^id:\s*\"?([0-9A-Za-z\-]+)", head)
        tid = m.group(1) if m else os.path.basename(p).replace("auto_", "").split("_")[0]
        meta = {k: fm(head, k) for k in ("owner", "ready", "blocked_reason", "depends_on",
                                        "resume_after", "decision_owner", "gate_reason")}
        meta["id"] = tid
        meta["file"] = os.path.basename(p)
        items.append(meta)
    return items


def classify(m):
    if m["decision_owner"]:
        return "결정대기"
    if m["depends_on"]:
        return "선행대기"
    if m["resume_after"]:
        return "시각대기"
    br = m["blocked_reason"] or m["gate_reason"]
    if br:
        if "파일 잠금" in br or "동일 파일 충돌" in br:
            return "파일충돌"
        return "사유있음"
    if m["owner"] and m["owner"] != "any":
        return "다른담당"
    if m["ready"] == "false":
        return "미기록"
    return "잡기"


def main():
    send = "--send" in sys.argv
    items = scan()
    g = collections.defaultdict(list)
    for m in items:
        g[classify(m)].append(m)
    order = ["결정대기", "사유있음", "미기록", "파일충돌", "선행대기", "시각대기", "다른담당", "잡기"]
    counts = " · ".join("%s %d" % (k, len(g[k])) for k in order if g.get(k))

    ask = g.get("결정대기", []) + g.get("사유있음", []) + g.get("미기록", []) + g.get("파일충돌", [])
    lines = []
    for m in ask[:8]:
        r = (m["blocked_reason"] or m["gate_reason"] or m["decision_owner"] or "사유 미기록")[:44]
        lines.append("%s %s" % (m["id"], r))
    body = "대기 %d건 막힘: %s" % (len(items), counts)
    if lines:
        body += " | 풀어 주세요: " + " ; ".join(lines)
    if len(ask) > 8:
        body += " ; …외 %d" % (len(ask) - 8)
    print(body[:1200])
    if send and ask:
        r = subprocess.run([sys.executable, NOTIFY, "note", "총괄팀", body[:1500],
                            "--source", "keyring_2"], capture_output=True, text=True)
        print("send rc", r.returncode, (r.stdout or "")[-200:], (r.stderr or "")[-200:])
    return 0


if __name__ == "__main__":
    sys.exit(main())
