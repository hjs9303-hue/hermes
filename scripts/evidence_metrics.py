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
    no_ts_done = 0; skill_ref_24h = 0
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
            # 갈래A: mtime 폴백 금지(파일 이동만으로 완료24h가 부풀던 누수).
            # 시각 없는 완료는 따로 세어 드러낸다.
            no_ts_done += 1
            is_recent = False
        if not is_recent: continue
        try: txt = p.read_text(encoding="utf-8", errors="ignore")
        except OSError: continue
        recent.append(p)
        if "사용 스킬" in txt or "00_공용스킬_통합" in txt: skill_ref_24h += 1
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
    idx.write_text(json.dumps({"schema_version": 2, "source": "evidence_metrics",
        "ts": now.isoformat(timespec="seconds"),
        "완료id수": len(done_ids), "연계완료수": len(link),
        "연계율": round(len(link)/len(done_ids), 3) if done_ids else 0,
        "links": link}, ensure_ascii=False), encoding="utf-8")
    ack_p = HOME / ".hermes/state/boot_ack.json"
    _ack_raw = json.loads(ack_p.read_text()) if ack_p.exists() else []
    ack = list(_ack_raw.get("acks", {}).keys()) if isinstance(_ack_raw, dict) else list(_ack_raw)
    owners = set()
    for p in prog:
        try: owners.add(field(p.read_text(encoding="utf-8", errors="ignore")[:2500], "owner") or p.parent.name)
        except OSError: pass
    inactive = set()
    try:
        _tj = json.loads((HOME / ".hermes/registry/teams.json").read_text(encoding="utf-8"))
        inactive = set(_tj.get("retired", [])) | set(_tj.get("unavailable", [])) | set(_tj.get("teams", {}).get("휴면", []))
    except Exception:
        pass
    unknown = sorted(owners - set(ack) - inactive - {"any", ""})
    # 지표 경고 조건(갈래A): 실제로 조치 필요한 것만. top-glob 차이는 하위폴더
    # 구조상 정상이라 경고에서 뺐다(상시 경고는 경고를 무시하게 만든다).
    warns = []
    if recent and len(no_evid) / len(recent) > 0.2: warns.append("증거없는비율>20%")
    if unknown: warns.append("BOOT미확인담당 " + ",".join(unknown))
    if hold_ready_bad: warns.append(f"보류ready불일치 {hold_ready_bad}")
    prev_done24 = None
    _sm = HOME / ".hermes/state/structure_metrics.jsonl"
    if _sm.exists():
        try:
            _lines = [l for l in _sm.read_text(errors="ignore").splitlines() if l.strip()]
            prev_done24 = json.loads(_lines[-1]).get("완료24h")
        except Exception: pass
    if prev_done24 and abs(len(recent) - prev_done24) > 100 and \
            (len(recent) > prev_done24 * 3 or prev_done24 > max(len(recent), 1) * 3):
        warns.append(f"완료24h 급변 {prev_done24}->{len(recent)}")
    m = {"schema_version": 2, "source": "evidence_metrics",
         "ts": now.isoformat(timespec="seconds"),
         "완료24h기준": "completed_at|verified_at (mtime 폴백 없음)",
         "시각없는완료": no_ts_done, "공용스킬참조24h": skill_ref_24h,
         "load1": round(os.getloadavg()[1], 2),  # 261225 LEGACY-RELIC: load5 정본
         "대기": len(wait), "진행중": len(prog),
         "보류": len(hold), "제안함": len(prop),
         "완료24h": len(recent), "증거없는완료24h": len(no_evid),
         "증거없는비율": round(len(no_evid)/len(recent), 3) if recent else 0,
         "증거연계율": round(len(link)/len(done_ids), 3) if done_ids else 0,
         "보류ready불일치": hold_ready_bad,
         "중복제목활성": dup, "반납흔적": returns, "BOOT미확인담당": unknown,
         "증거보관처": {"정본_백로그큐_증거": len(list((Q/'증거').rglob('*'))) if (Q/'증거').is_dir() else 0,
                        "옛_공유_증거": len(list(pathlib.Path('/mnt/nas_10tb/hermes/04_에이전트_협업/공유/증거').rglob('*'))) if pathlib.Path('/mnt/nas_10tb/hermes/04_에이전트_협업/공유/증거').is_dir() else 0,
                        "옛_hermes_evidence": len(list((HOME/'.hermes/evidence').rglob('*'))) if (HOME/'.hermes/evidence').is_dir() else 0,
                        "안내": "새 증거는 백로그_큐/증거/에만. 옛 두 곳은 읽기 전용 안내 파일 참조"},
         "지표경고": "; ".join(warns)}
    out = HOME / ".hermes/state/structure_metrics.jsonl"
    out.parent.mkdir(parents=True, exist_ok=True)
    with out.open("a", encoding="utf-8") as f: f.write(json.dumps(m, ensure_ascii=False) + "\n")
    print(json.dumps(m, ensure_ascii=False))
    for x in no_evid[:10]: print("증거부족:", x["file"], "미체크", x["unchecked"])
    if alert and (no_evid or unknown or hold_ready_bad or m["지표경고"]):
        msg = (f"[muse_4 표본검수] 최근24h 완료 {len(recent)}건 중 증거 부족 {len(no_evid)}건"
               f" ({m['증거없는비율']:.0%}), 증거연계율 {m['증거연계율']:.0%}, 보류ready불일치 {hold_ready_bad},"
               f" 중복제목 {dup}, 반납흔적 {returns}, 대기 {len(wait)}, 진행중 {len(prog)}."
               + (f" BOOT 미확인 담당: {', '.join(unknown)}" if unknown else "")
               + (f" 지표경고: {m['지표경고']}" if m["지표경고"] else ""))
        subprocess.run([sys.executable, str(HOME/".hermes/scripts/team_bus.py"), "send", "#총괄", msg,
                        "--from", "muse_4"], capture_output=True, text=True, timeout=60)
        print("알림 발송")
if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
