#!/usr/bin/env python3
# 261221 muse_4: 완료 증거 검사 + 구조 지표 (무토큰)
# 수리(2026-12-21 큐 폐루프): 진행중/완료는 담당자·분류 하위폴더에 있어 glob("*.md")로는
# 진행중이 항상 0으로 나오는 거짓 정상이었다. rglob + completed_at 기준 24h로 교체.
# 증거 연계율은 파일명뿐 아니라 증거 본문의 티켓 id까지 스캔해 색인을 남긴다.
import json, os, pathlib, re, subprocess, sys, time
from datetime import datetime, timezone, timedelta
KST = timezone(timedelta(hours=9))
Q = pathlib.Path.home() / ".hermes/local_queue/백로그_큐"
HOME = pathlib.Path.home()
EVID = ["증거", "검증", "확인 방법", "PASS", "통과", "rc=0", "rc0"]
def tickets(folder):
    d = Q / folder
    if not d.is_dir(): return []
    ps = d.rglob("*.md") if folder in ("진행중", "완료") else d.glob("*.md")
    return sorted(p for p in ps if ".bak" not in p.name)
def field(txt, k):
    m = re.search(rf'(?m)^{k}:\s*"?([^"\n]*)"?\s*$', txt[:2500])
    return m.group(1).strip() if m else ""
def title_of(p, txt):
    return (field(txt, "title") or p.stem).strip()
def main():
    alert = "--alert" in sys.argv
    now = datetime.now(KST); day_ago = now - timedelta(days=1)
    done = tickets("완료"); wait = tickets("대기"); prog = tickets("진행중")
    hold = tickets("보류"); prop = tickets("제안함")
    recent, no_evid, done_ids = [], [], set()
    for p in done:
        try: head = p.read_text(encoding="utf-8", errors="ignore")[:2500]
        except OSError: continue
        if field(head, "id"): done_ids.add(field(head, "id"))
        ca = field(head, "completed_at") or field(head, "verified_at")
        try:
            dt = datetime.fromisoformat(ca.replace("Z", "+00:00"))
            if dt.tzinfo is None: dt = dt.replace(tzinfo=KST)
            is_recent = dt >= day_ago
        except Exception:
            is_recent = p.stat().st_mtime >= time.time() - 86400
        if not is_recent: continue
        try: txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError: continue
        recent.append(p)
        has = any(k in txt for k in EVID) and "검사 없음" not in txt
        unchecked = len(re.findall(r'- \[ \]', txt))
        if not has or (unchecked >= 3 and "후속 분리" not in txt):
            no_evid.append({"file": p.name, "title": title_of(p, txt)[:60], "unchecked": unchecked})
    # 중복 제목(활성 풀)
    seen, dup = {}, 0
    for folder, lst in (("진행중", prog), ("대기", wait)):
        for p in lst:
            try: t = re.sub(r'\s+', '', title_of(p, p.read_text(encoding="utf-8", errors="ignore")[:2500]))
            except OSError: continue
            if t in seen: dup += 1
            seen[t] = folder
    returns = 0
    for p in wait + prog:
        try:
            if "반납" in p.read_text(encoding="utf-8", errors="ignore")[-3000:]: returns += 1
        except OSError: pass
    # ready 불일치: 보류인데 ready=true
    hold_ready_bad = 0
    for p in hold:
        try:
            if field(p.read_text(encoding="utf-8", errors="ignore")[:2500], "ready") == "true":
                hold_ready_bad += 1
        except OSError: pass
    # 증거 연계: 증거 파일명 + 본문 id 스캔 -> 색인 저장
    link = {}
    evdir = Q / "증거"
    if evdir.is_dir():
        for p in evdir.rglob("*"):
            if not p.is_file() or p.suffix not in (".md", ".txt", ".json", ".log"): continue
            found = {i for i in done_ids if i and i in p.name}
            try: txt = p.read_text(encoding="utf-8", errors="ignore")[:20000]
            except OSError: txt = ""
            found |= {i for i in re.findall(r'\b\d{6}-[A-Za-z0-9]+\b|\bAA\d{3}\b', txt) if i in done_ids}
            for i in found: link.setdefault(i, []).append(p.name)
    idx = HOME / ".hermes/state/evidence_link_index.json"
    idx.write_text(json.dumps({"ts": now.isoformat(timespec="seconds"),
        "완료id수": len(done_ids), "연계완료수": len(link),
        "연계율": round(len(link)/len(done_ids), 3) if done_ids else 0,
        "links": link}, ensure_ascii=False), encoding="utf-8")
    ack_p = HOME / ".hermes/state/boot_ack.json"
    ack = json.loads(ack_p.read_text()) if ack_p.exists() else []
    owners = set()
    for p in prog:
        try: owners.add(field(p.read_text(encoding="utf-8", errors="ignore")[:2500], "owner") or p.parent.name)
        except OSError: pass
    unknown = sorted(owners - set(ack) - {"any", ""})
    # 지표 sanity: 하위폴더 실측과 top glob가 다르면 경고 필드 (거짓 정상 재발 감지)
    top_prog = len(list((Q/"진행중").glob("*.md"))) if (Q/"진행중").is_dir() else 0
    m = {"ts": now.isoformat(timespec="seconds"),
         "load1": round(os.getloadavg()[0], 2), "대기": len(wait), "진행중": len(prog),
         "보류": len(hold), "제안함": len(prop),
         "완료24h": len(recent), "증거없는완료24h": len(no_evid),
         "증거없는비율": round(len(no_evid)/len(recent), 3) if recent else 0,
         "증거연계율": round(len(link)/len(done_ids), 3) if done_ids else 0,
         "보류ready불일치": hold_ready_bad,
         "중복제목활성": dup, "반납흔적": returns, "BOOT미확인담당": unknown,
         "지표경고": "진행중 top-glob %d != 실측 %d" % (top_prog, len(prog)) if top_prog != len(prog) else ""}
    out = HOME / ".hermes/state/structure_metrics.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("a", encoding="utf-8") as f: f.write(json.dumps(m, ensure_ascii=False) + "\n")
    print(json.dumps(m, ensure_ascii=False))
    for x in no_evid[:10]: print("증거부족:", x["file"], "미체크", x["unchecked"])
    if alert and (no_evid or unknown or hold_ready_bad):
        msg = (f"[muse_4 표본검수] 최근24h 완료 {len(recent)}건 중 증거 부족 {len(no_evid)}건"
               f" ({m['증거없는비율']:.0%}), 증거연계율 {m['증거연계율']:.0%}, 보류ready불일치 {hold_ready_bad},"
               f" 중복제목 {dup}, 반납흔적 {returns}, 대기 {len(wait)}, 진행중 {len(prog)}."
               + (f" BOOT 미확인 담당: {', '.join(unknown)}" if unknown else ""))
        subprocess.run([sys.executable, str(HOME/".hermes/scripts/team_bus.py"), "send", "#총괄", msg,
                        "--from", "muse_4"], capture_output=True, text=True, timeout=60)
        print("알림 발송")
if __name__ == "__main__":
    main()
