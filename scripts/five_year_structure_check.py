#!/usr/bin/env python3
"""5년 구조 다섯 축 + 갈래A 누수 재발 방지 0토큰 점검. 읽기만 한다."""
import os, sys, json, time
S = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유"; Q = S + "/백로그_큐"; H = os.path.expanduser("~/.hermes/scripts")
ST = os.path.expanduser("~/.hermes/state")
def has(p, s=""):
    return os.path.exists(p) and (s in open(p, errors="ignore").read() if s else True)
def last_jsonl(p):
    try:
        lines = [l for l in open(p, errors="ignore").read().splitlines() if l.strip()]
        return json.loads(lines[-1]) if lines else {}
    except Exception:
        return {}
def load_json(p):
    try: return json.load(open(p))
    except Exception: return {}
checks = {
 "BOOT한장": has(S + "/BOOT.md", "5년 구조 다섯 축"),
 "상태하나_거울": has(H + "/queue_db.py"),
 "입구_can_claim": has(H + "/queue_can_claim.py", "def can_claim"),
 "결정장부": os.path.isdir(S + "/결정기록"),
 "성과3단": has(H + "/hourly_closeout_snapshot.py", "최종완료"),
 "AA044대기": any("AA044" in n for n in os.listdir(Q + "/대기")) if os.path.isdir(Q + "/대기") else False,
 # 갈래A (2026-12-21): 제미나이 동기화·지표 정본·공용스킬 누수 재발 방지
 "제미나이원격": has(os.path.expanduser("~/.config/rclone/rclone.conf"), "[gemini_box]"),
 "동기화rc캡처": has(H + "/gemini_box_sync.sh", "RC=$?") and not has(H + "/gemini_box_sync.sh", 'sync rc=$?'),
 "동기화실패알림": has(H + "/gemini_box_sync.sh", "#긴급비상"),
 "mdmd복제없음": not [n for n in os.listdir(S + "/제미나이_함") if n.endswith(".md.md")] if os.path.isdir(S + "/제미나이_함") else False,
 "지표버전시각": last_jsonl(ST + "/structure_metrics.jsonl").get("schema_version") == 2
                and bool(last_jsonl(ST + "/structure_metrics.jsonl").get("ts")),
 "조율지표시각": bool(last_jsonl(ST + "/coord_metrics.jsonl").get("ts")),
 "지표정본": has(H + "/metrics_canon.py", "DESIGN_RATE_BASIS") and os.path.exists(ST + "/metrics_canon.json"),
 "적용률분모단일": "정본" in str(load_json(ST + "/artifact_registry.json").get("apply_basis", "")),
 "BOOT주입전체": load_json(ST + "/boot_lesson_inject.json").get("boot_lines", 0) >= 30,
 "공용스킬목록정합": has(S + "/BOOT.md", "12절") and has(H + "/zero_routines.py", "공용스킬 통합본 목차"),
 "스킬사용기록장치": has(H + "/skill_usage_recorder.py") and bool(
     load_json(os.path.expanduser("~/.hermes/runtime/state/skill_usage.json")).get("skills")),
 "boot_ack절차": has(H + "/boot_ack.py", "ack <이름>"),
}
for k, v in checks.items(): print(k, "OK" if v else "MISSING")
print("대기", len([n for n in os.listdir(Q + "/대기") if n.endswith(".md")]) if os.path.isdir(Q + "/대기") else "?")
# boot_ack 미확인은 위조로 채우지 않고 경고로만 드러낸다(등록은 본인 몫)
try:
    import subprocess
    r = subprocess.run([sys.executable, H + "/boot_ack.py", "list"], capture_output=True, text=True, timeout=30)
    missing = json.loads(r.stdout).get("미확인", []) if r.stdout.strip() else []
    if missing: print("boot_ack 미확인(경고):", ",".join(missing))
except Exception as e:
    print("boot_ack 확인 실패:", e)
sys.exit(0 if all(checks.values()) else 1)
