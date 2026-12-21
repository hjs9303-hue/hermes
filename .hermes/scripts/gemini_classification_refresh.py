#!/usr/bin/env python3
"""분류표(병렬1) 적용 대상 23건 라이브 증거 재집계. 무토큰.
판정: 마커 전부 실물 확인=적용확인, 일부=부분확인, 없음=미확인.
already_applied는 적용확인만 센다(성공 위장 금지). 부분/미확인은 따로 기록.
사용: 기본 갱신 | --check (2시간 이내 갱신 + 합계 23 검증)
"""
import json, os, subprocess, sys, time
from pathlib import Path
HOME = Path.home(); SCRIPTS = HOME / ".hermes/scripts"; STATE = HOME / ".hermes/state"
# (번호, 문서, 우선순위, 마커) 마커: 파일명(scripts) / state:파일 / cron:키워드 / grep:파일:단어
ITEMS = [
 (1,"속도2배_전수조사_및_개선마스터플랜","P0",["qdefer.py","modular_zero_auto.py","cron:modular_zero_auto"]),
 (2,"반복실패_작은오류_전수조사","P0",["qa_keyword_patterns.py","evidence_metrics.py","cron:evidence_metrics"]),
 (3,"제미나이레인_반복시작차단_설계","P0",["gemini_wake_gate.py","gemini_worker_auto2.py","grep:gemini_wake_gate.py:GEM_DEDUP"]),
 (4,"큐_대기열_티켓구조_개선10선","P0",["qdefer.py","grep:queue_board.py:WAL","grep:queue_board.py:normalize"]),
 (5,"총괄팀_개선10선_설계","P0",["team_bus.py","morning_pipeline.py","grep:team_bus.py:핑퐁"]),
 (6,"실행팀_개선10선_설계","P0",["modular_zero_auto.py","modular_freeze_check.py","cron:modular_zero_auto"]),
 (7,"지원팀_개선10선_설계","P1",["zero_routines.py","zero_support_pack.py","grep:zero_routines.py:PREP_PACK"]),
 (8,"복리구조_개선10선_설계","P1",["state:structure_metrics.jsonl","evidence_metrics.py","cron:evidence_metrics"]),
 (9,"만료_재부팅_생명주기_Dday표","P1",["zero_dday.py","cron:zero_dday"]),
 (10,"지우님_1분결재판_템플릿","P1",["morning_pipeline.py","cron:morning_pipeline","grep:morning_pipeline.py:결재"]),
 (11,"30일미사용_자동퇴역_기준","P1",["retire_list_ok.py","cron:retire_list"]),
 (12,"구멍차단_0토큰함수_추가설계","P1",["zero_dday.py","qa_keyword_patterns.py","grep:queue_board.py:BOM"]),
 (13,"무토큰_스킬라우터_연동설계","P1",["skill_router.py","grep:skill_router.py:zero"]),
 (14,"MCP_3종_초경량_연동설계","P1",["grep:skill_router.py:Playwright","grep:skill_router.py:kordoc"]),
 (15,"261220-909_스킬통폐합_설계팩","P1",["skill_router.py","grep:queue_board.py:recipe"]),
 (16,"261220-921_기가팩토리_8대분류","P1",["ask_autoclassify.py","grep:ask_autoclassify.py:8대"]),
 (17,"투자앱_위험신호룰20_브리핑팩","P1",["risk_policy.py","invest_brief.py","grep:risk_policy.py:위험신호"]),
 (18,"공부앱_자동추출_품질루브릭_및_샘플20","P1",["zero_study_qa.py","grep:zero_study_qa.py:루브릭"]),
 (19,"5대앱_실사용_동선QA_30종","P2",["app_deep_qa.py","zero_music_qa.py","cron:app_deep_qa"]),
 (20,"미래대비_5종_선제설계","P2",["backup_restore_test.py","cron:backup_restore_test","zero_dday.py"]),
 (21,"디자인3종_UI표준_흡수설계","P2",["grep:qa_keyword_patterns.py:디자인","app_deep_qa.py"]),
 (22,"투자앱_브리핑고도화_흡수설계","P2",["invest_brief.py","risk_policy.py","grep:invest_brief.py:Decimal"]),
 (23,"GitBap_5종_흡수설계","P2",["grep:skill_router.py:graphify","grep:skill_router.py:GitBap"]),
]
def cron_text():
    try:
        return subprocess.run(["crontab","-l"],capture_output=True,text=True,timeout=15).stdout
    except Exception:
        return ""
CRON = cron_text()
def marker_ok(m):
    if m.startswith("cron:"):
        return m[5:] in CRON
    if m.startswith("state:"):
        return (STATE / m[6:]).exists()
    if m.startswith("grep:"):
        _, fname, word = m.split(":", 2)
        p = SCRIPTS / fname
        try:
            return word in p.read_text(encoding="utf-8", errors="ignore")
        except OSError:
            return False
    return (SCRIPTS / m).exists()
def refresh():
    items = []
    for num, doc, prio, markers in ITEMS:
        hits = [m for m in markers if marker_ok(m)]
        status = "적용확인" if len(hits) == len(markers) else ("부분확인" if hits else "미확인")
        items.append({"번호": num, "문서": doc, "우선순위": prio, "상태": status,
                      "확인마커": hits, "미확인마커": [m for m in markers if m not in hits]})
    applied = sum(1 for i in items if i["상태"] == "적용확인")
    partial = sum(1 for i in items if i["상태"] == "부분확인")
    unconf = sum(1 for i in items if i["상태"] == "미확인")
    data = {"design_total": 35, "already_applied": applied, "partial": partial,
            "unconfirmed": unconf, "to_apply": 23, "p0": 6, "p1": 12, "p2": 5,
            "archive": 12, "source": "2026-12-21_병렬1_설계문서_적용검토_분류표",
            "ts": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "판정기준": "마커 전부 실물=적용확인, 일부=부분확인, 없음=미확인. already_applied는 적용확인만",
            "items": items}
    out = STATE / "gemini_classification.json"
    tmp = out.with_suffix(".json.tmp_muse4")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(tmp, out)
    print(f"분류표 적용률 갱신: 적용확인 {applied}/23 ({applied/23*100:.1f}%), 부분확인 {partial}, 미확인 {unconf} -> {out}")
    return data
def check():
    p = STATE / "gemini_classification.json"
    if not p.exists():
        print("gemini_classification.json 없음"); return 1
    age = time.time() - p.stat().st_mtime
    d = json.loads(p.read_text(encoding="utf-8"))
    total = d.get("already_applied",0) + d.get("partial",0) + d.get("unconfirmed",0)
    print(f"분류표 나이 {age/60:.0f}분, 적용확인 {d.get('already_applied')}/23, 부분 {d.get('partial')}, 미확인 {d.get('unconfirmed')}, 합계 {total}")
    return 0 if age < 7200 and total == 23 and d.get("to_apply") == 23 else 1
if __name__ == "__main__":
    sys.exit(check() if "--check" in sys.argv else (refresh() and 0))
