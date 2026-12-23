#!/usr/bin/env python3
"""261221-1948B 검증: 깨진 사업시각 표기가 알림을 다음 날로 밀지 않는지."""
import os, re, subprocess, json, tempfile, sys

D = os.path.expanduser("~/.hermes/services/runtime/dashboard")
SRC = os.path.join(D, "shift_src/modules/66-dia.js")
LIVE = os.path.join(D, "shift.html")
fails, oks = [], []
def ok(m): oks.append(m)
def bad(m): fails.append(m)

src = open(SRC, encoding="utf-8", errors="replace").read()
live = open(LIVE, encoding="utf-8", errors="replace").read()

# 1) _diaMin 이 실제로 25:70·문자를 거부하는가 (node 로 그대로 실행)
fn = re.search(r"function _diaMin\(v\)\{.*?\}\n", src)
if not fn:
    bad("_diaMin 정의를 못 찾음")
    minsrc = ""
else:
    minsrc = fn.group(0)

if minsrc:
    test = minsrc + """
const cases = [["25:70",null],["abc",null],["",null],[null,null],["00:00",0],["09:04",544],["23:59",1439],["24:00",null],["12:60",null],["9:04",544]];
let okc=0, badc=0;
for (const [inp,want] of cases){
  const got=_diaMin(inp);
  if (got===want) okc++; else { badc++; console.log("FAIL", JSON.stringify(inp), "->", got, "기대", want); }
}
console.log("CASES_OK", okc, "CASES_FAIL", badc);
"""
    with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
        f.write(test); tp = f.name
    r = subprocess.run(["node", tp], capture_output=True, text=True, timeout=60)
    os.unlink(tp)
    out = (r.stdout or "") + (r.stderr or "")
    print(out.strip())
    m = re.search(r"CASES_FAIL (\d+)", out)
    if m and m.group(1) == "0":
        ok("_diaMin 이 깨진 표기(25:70·24:00·12:60·문자·빈값) 전부 거부, 정상값 통과")
    else:
        bad("_diaMin 케이스 실패: " + out[-200:])

# 2) 알림 경로가 _diaMin 실패 시 건너뛰는가
if "const baseMin=_diaMin(ST[String(num)]);" in src and re.search(r"if\(baseMin==null\)return;", src):
    ok("checkReportAlarms: baseMin 이 null 이면 알림 건너뜀")
else:
    bad("알림 경로에 null 가드 없음")

if "if(!Number.isFinite(nextOff))continue;" in src:
    ok("nextOff 비정상이면 그 그룹 건너뜀")
else:
    bad("nextOff 가드 없음")

# 3) 라이브에 반영됐는가
if "261221-1948B" in live and "baseMin==null" in live.replace(" ", ""):
    ok("라이브 shift.html 에 수정 반영")
else:
    bad("라이브 미반영")

# 4) node --check (조각 + 라이브)
rc = subprocess.run(["node", "--check", SRC], capture_output=True, text=True, timeout=60).returncode
if rc == 0: ok("node --check 66-dia.js")
else: bad(f"node --check 66-dia.js rc={rc}")

# 5) 롤오버 재현: base 가 다음 날로 넘어가던 옛 동작 차단 확인
test2 = minsrc + """
// 25:70 을 그대로 setHours 에 넣으면 다음 날로 넘어간다(옛 버그)
const badv = "25:70";
const bm = _diaMin(badv);
if (bm !== null) { console.log("BAD_NOT_BLOCKED"); process.exit(1); }
// 정상값은 통과
if (_diaMin("09:04") !== 544) { console.log("GOOD_BLOCKED"); process.exit(1); }
console.log("ROLLOVER_GUARD_OK");
"""
with tempfile.NamedTemporaryFile("w", suffix=".js", delete=False, encoding="utf-8") as f:
    f.write(test2); tp2 = f.name
r2 = subprocess.run(["node", tp2], capture_output=True, text=True, timeout=60)
os.unlink(tp2)
print((r2.stdout or "").strip(), (r2.stderr or "").strip()[:150])
if "ROLLOVER_GUARD_OK" in (r2.stdout or ""):
    ok("롤오버 가드: 25:70 은 차단, 09:04 는 통과")
else:
    bad("롤오버 가드 실패")

print("=" * 60)
for m in oks: print("  OK  ", m)
for m in fails: print("  FAIL", m)
print("=" * 60)
print(f"통과 {len(oks)} / 실패 {len(fails)}")
print("VERDICT", "OK" if not fails else "FAIL")
sys.exit(0 if not fails else 1)
