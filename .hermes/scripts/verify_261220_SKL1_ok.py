#!/usr/bin/env python3
"""261220-SKL1 검증: skill_map.json 배치, --match 0원 입구차단/최대2개/폴백, 기존 route·selftest 무손상."""
import json, os, subprocess, sys

SHARE = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/스킬"
ROUTER = os.path.join(SHARE, "skill_router.py")
LOCAL = os.path.expanduser("~/.hermes/scripts/skill_router.py")
MAP = os.path.join(SHARE, "skill_map.json")
fails = []
def chk(n, c, d=""):
    print(("OK  " if c else "FAIL"), n, (d or "")[:160])
    if not c: fails.append(n)

d = json.load(open(MAP, encoding="utf-8"))
chk("map core_15=15", len(d["core_15"]) == 15)
chk("map recipes_10=10", len(d["recipes_10"]) == 10)
chk("map skills exist", all(os.path.isdir(os.path.join(SHARE, c["skill"])) for c in d["core_15"]))

def match(q):
    r = subprocess.run([sys.executable, ROUTER, "--match", "--json", q], capture_output=True, text=True, timeout=20)
    j = json.loads(r.stdout or "{}")
    return j, r.returncode

for q, want in [("queue_board.py BOARD_BUSY 정체 회수", "queue-auto-triage"),
                ("390px 가로스크롤 다크모드 화면", "design-system"),
                ("OCR 법령 NCS 610제", "study-material"),
                ("교번 120일 비번 shift", "busan-shift-context")]:
    j, rc = match(q)
    names = [s["name"] for s in j.get("skills", [])]
    chk("match→" + want + " (" + q[:14] + ")", want in names and j["count"] <= 2 and rc == 0, str(names))

j, rc = match("zzzz qqqq 아무것도 안 맞는 말")
chk("무매칭 폴백 2개", j.get("fallback") is True and [s["name"] for s in j["skills"]] == ["output-3step", "free-token-guard"], str(j.get("skills")))

j, rc = match("ready: false 티켓")
chk("입구차단 ready:false rc3", j.get("blocked") is True and rc == 3, str(j.get("blocked_reason")))
j, rc = match("dup_of 261220-123")
chk("입구차단 dup_of", j.get("blocked") is True)
j, rc = match("인우/flag 열어봐")
chk("입구차단 인우/ flag", j.get("blocked") is True, str(j.get("blocked_reason")))

r = subprocess.run([sys.executable, LOCAL, "--match", "--json", "queue_board BOARD_BUSY"], capture_output=True, text=True, timeout=20)
try:
    jl = json.loads(r.stdout or "{}")
except Exception:
    jl = {}
chk("로컬 라우터 --match 위임", jl.get("count", 0) >= 1, (r.stdout or "")[:120])

r = subprocess.run([sys.executable, ROUTER, "대시보드 화면 검수"], capture_output=True, text=True, timeout=20)
chk("기존 route() 출력 유지", r.returncode == 0 and "SKILL.md" in r.stdout, (r.stdout or "")[:100])
r = subprocess.run([sys.executable, ROUTER, "--selftest"], capture_output=True, text=True, timeout=60)
chk("기존 --selftest", r.returncode == 0, (r.stdout or "").strip().splitlines()[-1] if r.stdout else "")

arch = os.path.join(SHARE, "archive", "skills_261220")
baks = [n for n in os.listdir(SHARE) if ".bak" in n]
chk("공유/스킬 .bak 0 (archive 이동)", len(baks) == 0 and len(os.listdir(arch)) >= 10, str(len(os.listdir(arch))))
chk("삭제 0건(archive 크기>=12)", len(os.listdir(arch)) >= 12)
idx = open(os.path.expanduser("~/.hermes/skills/INDEX.md"), encoding="utf-8").read()
chk("INDEX.md skill_map 포인터", "skill_map.json" in idx)

print("VERDICT", "OK" if not fails else "FAIL:" + ",".join(fails))
sys.exit(0 if not fails else 1)
