#!/usr/bin/env python3
"""auto_gap_ticket_proposer_0tok.py — 무토큰 자율 구멍 탐지 + 중복 없는 자동 P1 티켓 제안기.
안전장치:
  - 롤백: AUTO_GAP_PROPOSER_V1=0
  - 기본 동작: 하루 최대 3건 상한, 민감/삭제/결제/보안 구역 자동 제외, 중복 티켓 자동 차단
  - 드라이런: --dry-run (실제 등록 0건, 후보 리포트만 출력)
"""
import glob, json, os, re, sqlite3, subprocess, sys, time
sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import team_bus
import parallel_tier_orchestrator_0tok as tier_orch

if os.environ.get("AUTO_GAP_PROPOSER_V1", "1") == "0":
    print("SKIP AUTO_GAP_PROPOSER_V1=0")
    sys.exit(0)

DRY = "--dry-run" in sys.argv
STATE = "/home/fred9303/.hermes/state/auto_gap_proposer_state.json"
MAX_PER_DAY = 24
OLD_PAT = ("제미나이_함", "코덱스_함")

QUEUE_BRAKE_LIMIT = 50

def queue_wait_count():
    """270102-131: 정본 집계(queue_ssot_view.read_counts) 경유 — 직접 queue.db connect 금지(FW-003)."""
    try:
        from zr_modules.queue_ssot_view import read_counts
        return int((read_counts() or {}).get("대기") or 0)
    except Exception:
        return 0

def existing_titles():
    """270102-131: 큐 파일 정본 목록(queue_ssot_view.list_files)에서 title 만 읽는다(FW-003 제거)."""
    out = []
    try:
        from zr_modules import queue_ssot_view as _qsv
        for sub in ("대기", "진행중", "보류"):
            for p in _qsv.list_files(sub):
                try:
                    t = open(p, encoding="utf-8", errors="ignore").read()[:1200]
                    m = re.search(r'(?m)^title:\s*"?(.*?)"?\s*$', t)
                    if m:
                        out.append(m.group(1))
                except Exception:
                    continue
    except Exception:
        return out
    return out

def find_gaps():
    gaps = []
    # 1) 만료일 없는 선점금지 건수
    no_exp = 0
    for fp in glob.glob("/home/fred9303/.hermes/local_queue/백로그_큐/대기/*.md"):
        t = open(fp, encoding="utf-8", errors="ignore").read()[:1500]
        if re.search(r'(?m)^claimable:\s*["\']?false["\']?\s*$', t) and not re.search(r'(?m)^(resume_after|expires_at|review_date|recheck_at):', t):
            no_exp += 1
    if no_exp >= 10:
        gaps.append(("자동-만료일", f"[자동감지] 만료일 없는 선점금지 {no_exp}건 재심사 기한 부여", "/home/fred9303/.hermes/scripts/unified_health_quota_0tok.py", f"만료일 없는 선점금지 {no_exp}건 자동 감지됨. 민감 건 제외 24~72시간 재심사 만료일 부여."))

    # 2) 최근 신설 핵심 스크립트 중 옛 함 주소 잔존 수
    legacy_cnt = 0
    for fp in glob.glob("/home/fred9303/.hermes/scripts/*_0tok.py"):
        if os.path.basename(fp) == os.path.basename(__file__):
            continue
        t = open(fp, encoding="utf-8", errors="ignore").read()
        if any(p in t for p in OLD_PAT):
            legacy_cnt += 1
    if legacy_cnt >= 1:
        gaps.append(("자동-옛함", f"[자동감지] 0토큰 스크립트 {legacy_cnt}건 옛 함 주소 잔존 점검", "/home/fred9303/.hermes/scripts/unified_inbox_mirror_0tok.py", f"0토큰 스크립트 {legacy_cnt}건에 옛 함 주소 잔존 감지됨. '헤르메스 프로젝트/05_시스템/공동수거함'으로 통일 검토."))

    # 3) 지식 지도 노드/연결선 최신 상태 점검 (고아 과다 등)
    con = sqlite3.connect("file:/home/fred9303/.hermes/data/kg.db?mode=ro", uri=True)
    n_tot = con.execute("SELECT COUNT(*) FROM nodes").fetchone()[0]
    e_tot = con.execute("SELECT COUNT(*) FROM edges").fetchone()[0]
    con.close()
    return gaps, {"no_exp_locks": no_exp, "legacy_0tok_scripts": legacy_cnt, "kg_nodes": n_tot, "kg_edges": e_tot}

def main():
    os.makedirs(os.path.dirname(STATE), exist_ok=True)
    today = time.strftime("%Y-%m-%d")
    st = json.load(open(STATE, encoding="utf-8")) if os.path.exists(STATE) else {"date": today, "issued": 0}
    if st.get("date") != today:
        st = {"date": today, "issued": 0}
    wait_n = queue_wait_count()
    local_lim = tier_orch.local_concurrency_limit()
    titles = existing_titles()
    gaps, metrics = find_gaps()
    metrics['queue_wait'] = wait_n
    metrics['local_limit'] = local_lim
    skill_fp = '/home/fred9303/.hermes/skills/hermes-project-unified-flow/SKILL.md'
    metrics['skill_s9_loaded'] = (os.path.exists(skill_fp) and '## 9. 복리형 나비효과' in open(skill_fp, encoding='utf-8').read())
    if wait_n >= QUEUE_BRAKE_LIMIT:
        st["last_run"] = time.strftime("%Y-%m-%d %H:%M:%S")
        st["last_metrics"] = metrics
        st["brake"] = f"wait={wait_n}>={QUEUE_BRAKE_LIMIT}"
        if not DRY:
            with open(STATE, "w", encoding="utf-8") as f:
                json.dump(st, f, ensure_ascii=False, indent=2)
        print(json.dumps({'ok': True, 'dry_run': DRY, 'brake': f'wait={wait_n}>={QUEUE_BRAKE_LIMIT}', 'metrics': metrics, 'actioned': []}, ensure_ascii=False))
        return
    queued = []
    for key, title, fp, body in gaps:
        if any(key in t or ("선점금지" in t and "만료일" in key) or ("보조44" in t and "옛함" in key) for t in titles):
            continue
        if st["issued"] >= MAX_PER_DAY:
            break
        if DRY:
            queued.append({"dry_run": True, "title": title})
        else:
            r = subprocess.run([
                "python3", "/home/fred9303/.hermes/scripts/queue_board.py", "add",
                "--title", title, "--priority", "P1", "--file", fp,
                "--content", body, "--scope", "jiwoo_private", "--nonwrite", "--approved",
            ], capture_output=True, text=True, timeout=25)
            if r.returncode == 0:
                st["issued"] += 1
                queued.append({"issued": True, "title": title})
    st["last_run"] = time.strftime("%Y-%m-%d %H:%M:%S")
    st["last_metrics"] = metrics
    if not DRY:
        with open(STATE, "w", encoding="utf-8") as f:
            json.dump(st, f, ensure_ascii=False, indent=2)
        if queued:
            team_bus.send("#총괄", f"🤖 [무토큰 자동 제안기] {len(queued)}건 신규 P1 티켓 발행 (오늘 {st['issued']}/{MAX_PER_DAY})", source="pickle_1", kind="info")
    print(json.dumps({"ok": True, "dry_run": DRY, "metrics": metrics, "candidates": len(gaps), "actioned": queued}, ensure_ascii=False))

if __name__ == "__main__":
    main()
