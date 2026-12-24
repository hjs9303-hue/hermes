#!/usr/bin/env python3
"""3-stage closed-loop for free support LLM pool:
P0: new complaints / stuck tickets
P1: new external summaries (youtube / changedetection)
P2: endless self-improvement well (1: script bug/smell scan, 2: error/log anomaly detect, 3: architecture/part improvement ideas)
"""
import json, glob, os, shutil, sys
from datetime import datetime
sys.path.insert(0, "/home/fred9303/.hermes/scripts")
import free_llm_helper as flh

BASE_COLLAB = "/mnt/nas_10tb/hermes/04_에이전트_협업"
SCRIPTS_DIR = "/home/fred9303/.hermes/scripts"
IDEAS_PATH = "/home/fred9303/.hermes/state/support_improvement_ideas.json"
STATE_PATH = "/home/fred9303/.hermes/state/support_closed_loop_state.json"

def _load_json(p, default):
    try:
        return json.load(open(p, encoding="utf-8")) if os.path.exists(p) else default
    except Exception:
        return default

def _valid(txt):
    return isinstance(txt, str) and len(txt.strip()) >= 15


def sync_nas_to_digest(limit=2):
    inbox = "/home/fred9303/.hermes/data/auto_digest_inbox"
    os.makedirs(inbox, exist_ok=True)
    files = []
    for d in ["/mnt/nas_10tb/hermes/02_투자_자산/브리프", "/mnt/nas_10tb/hermes/02_투자_자산/리서치"]:
        files.extend(glob.glob(f"{d}/*.md"))
    for f in sorted(files, key=os.path.getmtime, reverse=True)[:limit]:
        dst = os.path.join(inbox, "nas_" + os.path.basename(f))
        if not os.path.exists(dst):
            shutil.copy2(f, dst)

def run_tick(batch_limit=3):
    sync_nas_to_digest()
    ideas = _load_json(IDEAS_PATH, [])
    state = _load_json(STATE_PATH, {"processed_p0": [], "processed_p1": [], "scanned_scripts": [], "total_done": 0, "rejected": 0})
    done_this_tick = []

    # P0: 현장 불만함
    for f in sorted(glob.glob(f"{BASE_COLLAB}/공유/불만함/*.md"))[-5:]:
        bn = os.path.basename(f)
        if bn in state["processed_p0"]: continue
        if len(done_this_tick) >= batch_limit: break
        txt = open(f, encoding="utf-8", errors="ignore").read()[:400]
        ans = flh.summarize_3lines("불만함 핵심 원인 및 해결책 1~2줄:\n" + txt)
        if _valid(ans):
            state["processed_p0"].append(bn)
            done_this_tick.append({"tier": "P0", "id": bn, "summary": ans[:80]})
        else:
            state["rejected"] += 1

    # P1: 최신 유튜브 대본
    for f in sorted(glob.glob("/home/fred9303/.hermes/data/youtube_archive/**/*.txt", recursive=True), key=os.path.getmtime, reverse=True)[:10]:
        bn = os.path.basename(f)
        if bn in state["processed_p1"]: continue
        if len(done_this_tick) >= batch_limit: break
        txt = open(f, encoding="utf-8", errors="ignore").read()[:600]
        ans = flh.summarize_3lines("유튜브 대본에서 시스템/투자에 써먹을 아이디어 2줄:\n" + txt, public_data=True)
        if _valid(ans):
            state["processed_p1"].append(bn)
            done_this_tick.append({"tier": "P1", "id": bn, "summary": ans[:80]})
        else:
            state["rejected"] += 1

    # P2: 마르지 않는 우물 — 스크립트 정적 검사·잠재 버그 탐지·개선안 발굴
    if len(done_this_tick) < batch_limit:
        scripts = sorted(glob.glob(f"{SCRIPTS_DIR}/*.py"))
        scanned = set(state.get("scanned_scripts", []))
        if len(scanned) >= len(scripts):
            scanned = set()  # 한 바퀴 다 돌면 처음부터 재탐지 순환
        for sp in scripts:
            bn = os.path.basename(sp)
            if bn in scanned: continue
            if len(done_this_tick) >= batch_limit: break
            code = open(sp, encoding="utf-8", errors="ignore").read()[:1400]
            prompt = (
                f"파일: {bn}\n"
                "[엄격 필터] 주석/네이밍/포맷 같은 사소한 지적은 절대 금지. 아래 4가지 중 명확한 증거가 있을 때만 [버그/낭비/중복/체감개선] 태그를 붙여 2줄로 답하고, 없으면 정확히 NO_ISSUE 만 출력하라.\n"
                "1) 실제 런타임 크래시·무한대기·파일충돌 버그 2) 유료/불필요 토큰 낭비 3) 이미 있는 공용허브(free_llm_helper/Redis/DuckDB) 미사용 중복 4) 속도·안정성 2배 이상 개선\n"
                f"코드:\n{code}"
            )
            ans = flh.summarize_3lines(prompt)
            scanned.add(bn)
            if _valid(ans) and "NO_ISSUE" not in ans.upper():
                ideas.append({"at": datetime.now().strftime("%Y-%m-%d %H:%M"), "target": bn, "finding": ans})
                done_this_tick.append({"tier": "P2_AUDIT", "id": bn, "summary": ans[:90]})
            elif _valid(ans):
                done_this_tick.append({"tier": "P2_CLEAN", "id": bn, "summary": "NO_ISSUE"})
            else:
                state["rejected"] += 1
        state["scanned_scripts"] = list(scanned)[-600:]

    state["total_done"] = state.get("total_done", 0) + len(done_this_tick)
    state["last_tick"] = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
    state["last_batch"] = done_this_tick
    state["ideas_count"] = len(ideas)
    state["processed_p0"] = state["processed_p0"][-200:]
    state["processed_p1"] = state["processed_p1"][-500:]
    ideas = ideas[-200:]

    with open(IDEAS_PATH, "w", encoding="utf-8") as f:
        json.dump(ideas, f, ensure_ascii=False, indent=2)
    with open(STATE_PATH, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)
    print(json.dumps({"tick_done": len(done_this_tick), "ideas_count": len(ideas), "batch": done_this_tick}, ensure_ascii=False))

if __name__ == "__main__":
    run_tick()
