#!/usr/bin/env python3
"""BUILD10 열 조각이 실제로 있는지 한 번에 확인하는 0토큰 점검."""
import os, glob
S = os.path.expanduser("~/.hermes/scripts")
Q = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐"
PIECES = [
 ("패치 붙이기", ["safe_edit.py", "safe_parallel_merge.py"]),
 ("파일 순서 잠금", ["core_lock.py", "redis_lock_cache.py", "queue_lock_sweep.py"]),
 ("완료 증거 자동 채우기", ["evidence_label_check.py", "zero_claim_pack.py"]),
 ("가벼운 일 자동 분류", ["tier_classify.py"]),
 ("중복 티켓 찾기", ["zero_structure_merge_map.py"]),
 ("알림 묶음", ["notify_dedup.py", "notify_ev.py"]),
 ("화면 한 번에 확인", ["app_deep_qa.py", "quick_test.py", "verify_check.py"]),
 ("미확인 칸 목록", ["zero_rule_audit.py"]),
 ("스캔본 글자 읽기 대기열", ["nas_ocr_pipeline_v3.py", "ocr_parallel.py"]),
 ("상황판 따로 보기와 앱 설치", []),
]
def main():
    ready = 0
    for name, files in PIECES:
        have = [f for f in files if os.path.exists(os.path.join(S, f))]
        extra = ""
        if name.startswith("상황판"):
            extra = "대기 티켓 261219-DASH" if glob.glob(Q + "/대기/*DASH*") else "티켓 없음"
        ok = bool(have)
        ready += ok
        print(f"{name}: {chr(51080) if ok else chr(50630)} {have} {extra}".strip())
    print(f"준비된 조각 {ready}/10")
if __name__ == "__main__":
    main()
