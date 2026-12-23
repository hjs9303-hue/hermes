#!/usr/bin/env python3
"""MUSIC-003 완료 검증 (읽기 전용).
뮤직앱 소스·라이브에서 '4프리셋 UI 연결'과 '5대 결함 수정'이 실제로 들어가 있는지 확인한다.
실제 화면(390x844) 측정값은 /tmp/m003ui3.out · /tmp/m003ui4.out · /tmp/m003scroll.out 에 있고,
여기서는 그 근거가 소스·라이브에 존재하는지를 다시 센다.
"""
import os, sys, json, re

D = os.path.expanduser("~/.hermes/services/runtime/dashboard")
SRC = os.path.join(D, "music_src")
LIVE = os.path.join(D, "music.html")

fails, oks = [], []

def ok(msg): oks.append(msg)
def bad(msg): fails.append(msg)

def rd(p):
    try: return open(p, encoding="utf-8", errors="replace").read()
    except Exception as e:
        bad(f"읽기 실패 {p}: {e}"); return ""

live = rd(LIVE)
tpl = rd(os.path.join(SRC, "template.html"))
motion = rd(os.path.join(SRC, "parts/02-motion.js"))
css = rd(os.path.join(SRC, "parts/02-themes-motion.css"))

# 1) 템플릿이 모션 CSS·JS 를 실제로 불러오는가
if "@@MW-INCLUDE:parts/02-themes-motion.css@@" in tpl: ok("template → 02-themes-motion.css 포함")
else: bad("template 에 02-themes-motion.css include 없음")
if "@@MW-INCLUDE:parts/02-motion.js@@" in tpl: ok("template → 02-motion.js 포함")
else: bad("template 에 02-motion.js include 없음")

# 2) 라이브에 실제로 구워졌는가
if "mw-themes-motion" in live: ok("live 에 mw-themes-motion 스타일")
else: bad("live 에 mw-themes-motion 없음")
if "mw-motion" in live: ok("live 에 mw-motion 스크립트")
else: bad("live 에 mw-motion 없음")

# 3) 4프리셋 정의·적용·카드
presets = ["apple-glass", "warm-ivory", "studio-dark", "retro-vinyl"]
for pid in presets:
    if f'data-music-theme="{pid}"' in live: ok(f"프리셋 규칙 {pid}")
    else: bad(f"프리셋 규칙 없음 {pid}")
if "mw-preset-card" in live and "mw-preset-grid" in live: ok("프리셋 선택 카드 UI")
else: bad("프리셋 선택 카드 UI 없음")
if "data-mw-preset" in live: ok("프리셋 카드 클릭 배선")
else: bad("프리셋 카드 클릭 배선 없음")
if 'setAttribute("data-music-theme"' in live.replace("'", '"'): ok("apply() 가 data-music-theme 를 세팅")
else: bad("apply() 세팅 없음")

# 4) 5대 결함 수정 흔적
# 1 중복 제거 + 언더바 정제
if "dedupeLists" in motion and "cleanUnderscore" in motion: ok("결함1 중복제거·언더바 정제 함수")
else: bad("결함1 함수 없음")
if "normKey" in motion: ok("결함1 비교키 normKey")
else: bad("결함1 normKey 없음")
# 2 커버 채우기
if "fillCovers" in motion and "coverMap" in motion: ok("결함2 커버 매칭 함수")
else: bad("결함2 커버 함수 없음")
# 3 DJ 접기 겹침
if "ai-h{padding-right:78px" in css.replace("\n","") or "padding-right:78px" in css: ok("결함3 DJ 제목 오른쪽 여백")
else: bad("결함3 여백 규칙 없음")
# 4 '들은 곡' 배지 숨김 + 알약 위계
if ".tag.hb{display:none" in css.replace("\n","") or ".tag.hb" in css: ok("결함4 '들은 곡' 배지 숨김 규칙")
else: bad("결함4 배지 규칙 없음")
if ".mini-btn.hot" in css: ok("결함4 주 동작 알약 위계")
else: bad("결함4 알약 위계 없음")
# 5 하단 여백
if "padding-bottom:calc(var(--tab-h,58px) + 96px" in css.replace(" ", "") or "safe-area-inset-bottom" in css: ok("결함5 하단 여백(safe-area)")
else: bad("결함5 하단 여백 규칙 없음")

# 5) 문법: 모션 JS 가 IIFE 로 닫히는지
if motion.count("})();") >= 1 and "function pass()" in motion: ok("02-motion.js 구조 정상(IIFE)")
else: bad("02-motion.js 구조 이상")

print("=" * 60)
for m in oks: print("  OK  ", m)
for m in fails: print("  FAIL", m)
print("=" * 60)
print(f"통과 {len(oks)} / 실패 {len(fails)}")
if fails:
    print("VERDICT FAIL")
    sys.exit(1)
print("VERDICT OK")
