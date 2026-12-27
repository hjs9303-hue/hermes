#!/usr/bin/env python3
"""폴더 보기 전환 조건(guard settled_before==0 연속30) 감시 — 2026-12-24 구조개선1 보강.

옛 동작: 1회 공지 후 DONE 파일로 영구 종료. 조건이 다시 깨져도, 전환이 안 돼도
아무도 몰랐다(실측 2026-12-24: 공지 12-22, 이후 zero_streak 0으로 붕괴, 감시자 사망).
새 동작:
- 매 실행마다 최신 guard 이력의 streak를 출력한다(로그로 추적 가능).
- 조건 미달이면 공지 표시를 지워, 다음 달성 때 다시 공지한다.
- 조건 달성 시 1회 공지 + 증거 + 전환 티켓이 없으면 자동 생성(구조개선최우선).
  정본 역전 자체는 티켓에서 판정한다(조건 충족 전 강행 금지).
"""
import json, os, subprocess, sys
from pathlib import Path
# 261224-FOLDERVIEW1 1단계 잔여: 격리 HOME 워커도 실물 HERMES_HOME 을 읽게 한다(Path.home() 직접참조 5→0).
HERMES = Path(os.environ.get("HERMES_HOME") or (Path.home() / ".hermes"))
H = HERMES / "state/queue_bypass_history.jsonl"
DONE = HERMES / "state/folder_view_ready_announced"
Q = HERMES / "local_queue/백로그_큐"

def latest():
    if not H.exists():
        return None
    for line in reversed(H.read_text(encoding="utf-8", errors="ignore").splitlines()[-5:]):
        try:
            return json.loads(line)
        except Exception:
            continue
    return None

def ticket_exists():
    for lane in ("대기", "진행중", "완료"):
        d = Q / lane
        if d.is_dir() and any("폴더보기전환" in p.name or "FOLDERVIEW" in p.name for p in d.rglob("*.md")):
            return True
    return False

def main():
    d = latest()
    if not d:
        print("no guard history"); return 0
    streak = d.get("zero_streak", 0)
    if not d.get("folder_view_ready"):
        if DONE.exists():
            DONE.unlink()  # 조건 붕괴 → 다음 달성 때 재공지
            print(f"not ready streak={streak} (공지 표시 해제, 재감시)")
        else:
            print(f"not ready streak={streak}")
        return 0
    if DONE.exists():
        print(f"ready streak={streak} already announced"); return 0
    msg = (f"[구조개선1] 폴더 보기 전환 조건 재달성: guard settled_before==0 연속 {streak}회 "
           f"({d.get('ts')}). 정본 역전 판정 티켓으로 진행하세요. 조건 충족 전 강행 금지 원칙 유지.")
    subprocess.run([sys.executable, str(HERMES / "scripts/team_bus.py"),
                    "send", "#총괄", msg, "--from", "muse_4", "--kind", "wake"],
                   check=False, timeout=60)
    ev = Q / "증거/261219-270_폴더보기전환조건달성_재공지.md"
    try:
        ev.write_text("# 폴더 보기 전환 조건 달성(재공지)\n\n- " + msg + "\n", encoding="utf-8")
    except Exception:
        pass
    if not ticket_exists():
        try:
            subprocess.run([sys.executable, str(HERMES / "scripts/queue_board.py"),
                            "add", "--id", "261224-FOLDERVIEW1", "--allow-machine-id", "--approved",
                            "--priority", "1", "--owner", "any", "--source", "muse_4",
                            "--title", "[구조개선최우선] 폴더보기전환 정본 역전 판정과 실행",
                            "--content", msg + " 전환 범위: 폴더 정본→DB 정본+폴더 보기. "
                            "전환 전 mismatch 0 재확인, 롤백 경로, 소비자 전수 확인 필수."],
                           check=False, timeout=100)
        except Exception as e:
            print("ticket add failed", e)
    DONE.write_text(str(d.get("ts", "")), encoding="utf-8")
    print("ANNOUNCED", streak)
    return 0

if __name__ == "__main__":
    sys.exit(main())
