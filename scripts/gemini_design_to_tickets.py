#!/usr/bin/env python3
# 261221 muse_4: 제미나이 설계 문서 중 가치 있는 것만 검토 티켓으로 자동 적재 (무토큰)
import json, pathlib, subprocess, sys
BOX = pathlib.Path("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/헤르메스 프로젝트/05_시스템/공동수거함")
SEEN = pathlib.Path.home() / ".hermes/state/gemini_design_seen.json"
KEYS = ["차단", "게이트", "자동화", "검수", "복구", "폐루프", "반복", "실패", "속도", "병목"]
def main():
    seen = json.loads(SEEN.read_text()) if SEEN.exists() else []
    cands = []
    for f in sorted(BOX.glob("*.md")):
        if f.name.endswith(".md.md"): continue  # 갈래A: 복제본 중복 티켓 방지
        if f.name in seen or f.stat().st_size < 3000:
            continue
        score = sum(2 for k in KEYS if k in f.name)
        if score >= 2:
            cands.append((score, f))
    cands.sort(reverse=True)
    made = 0
    for score, f in cands[:3]:
        title = f"제미나이 설계 검토·적용: {f.name.replace('.md.md','').replace('.md','')[:60]}"
        content = (f"출처 문서: 공유/제미나이_함/{f.name}\n"
                   "총괄팀이 가치를 검토해 적용할 항목만 실행 티켓으로 쪼갠다. "
                   "설계 완료와 적용 완료를 구분하고, 이미 구현된 것은 증거로 닫는다.")
        import random, time
        r = None
        try:
            for _try in range(3):
                r = subprocess.run([sys.executable, str(pathlib.Path.home()/".hermes/scripts/queue_board.py"),
                                    "add", "--title", title, "--owner", "pickle_2",
                                    "--content", content, "--source", "gemini_design",
                                    "--size", "M", "--verify-cmd", "true", "--recipe", "custom", "--assign-reason", "총괄 검토"], capture_output=True, text=True, timeout=120)
                if r.returncode != 75:
                    break
                time.sleep(random.uniform(1.5, 4.0))
        except Exception as e:
            print("티켓 생성 예외 — seen 처리 안 함:", f.name, type(e).__name__, str(e)[:160]); continue
        print(title, r.returncode, (r.stdout or r.stderr)[-200:])
        # 261221 muse_4: 실패해도 seen 처리해 설계문서가 유실되던 것 수리. 성공할 때만 seen.
        if r.returncode == 0:
            seen.append(f.name); made += 1
        else:
            print("티켓 생성 실패 — seen 처리 안 함, 다음 회차 재시도:", f.name)
    SEEN.parent.mkdir(parents=True, exist_ok=True)
    SEEN.write_text(json.dumps(seen, ensure_ascii=False))
    print(f"결과: 후보 {len(cands)} 티켓 {made}")
if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
