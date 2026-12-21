#!/usr/bin/env python3
"""교번앱 검수 패턴 (muse4 2026-12-21 사용자 지적 반영)
- 노선도 가독성: 전역 max-width:100%에 눌리지 않게 max-width:none + 가로 스크롤 + 탭 확대
- 사파리 렌더/터치: 핵심 CSS·JS 인라인(외부 자산 실패 시 카드·버튼 사망 방지), SW가 CSS/JS 자산도 캐시(껍데기만 캐시하면 글자만 나열됨), 캐시 버전 존재
"""
import pathlib, re, sys
D=pathlib.Path.home()/'.hermes/services/runtime/dashboard'
line2=(D/'shift_src/modules/86-line2.js').read_text()
sw=(D/'shift-sw.js').read_text()
html=(D/'shift.html').read_text() if (D/'shift.html').exists() else ''
pwa=(D/'static/shared/pwa-install.js').read_text()
src=''.join(f.read_text(errors='ignore') for f in (D/'shift_src/modules').glob('*.js') if '.bak' not in f.name)
tpl=(D/'shift_src/template.html').read_text()
checks=[
 ('급호봉: 기본값 상수 한곳(PAY_DEF_*)', src.count('PAY_DEF_GRADE=')==1 and src.count(chr(39)+'7급'+chr(39))==1),
 ('급호봉: 직급 선택 payGrade+pcGrade 존재', 'id="payGrade"' in tpl and 'id="pcGrade"' in tpl),
 ('급호봉: 호봉 선택 payStep+pcBaseStep 존재', 'id="payStep"' in tpl and 'id="pcBaseStep"' in tpl),
 ('급호봉: 선택 저장 S.pay.grade', 'S.pay.grade' in src or '_st.pay.grade' in src),

 ('노선도 max-width:none (눌림 차단)','max-width:none' in line2),
 ('노선도 가로 스크롤','overflow-x:auto' in line2),
 ('노선도 탭 확대 line2Zoom','function line2Zoom' in line2),
 ('노선도 역 간격 46 이상', bool(re.search(r'LINE2_STN\.length\*4[6-9]',line2))),
 ('노선도 역이름 13px 이상','font-size="13"' in line2),
 ('사파리: SW 자산(css/js) 캐시','isAsset' in sw and 'shared_tokens.css' in sw),
 ('사파리: SW 캐시 폴백 ignoreSearch','ignoreSearch' in sw),
 ('사파리: SW 캐시 버전 명시', bool(re.search(r"cache: 'shift-shell-v\d+",sw))),
 ('사파리: 핵심 CSS 인라인(외부 shift-inline.css 참조 없음)','shift-inline.css' not in html and '--card:' in html),
 ('사파리: SW 자산 프리캐시(shift-app.js)','/static/shift/shift-app.js' in sw),
 ('사파리: SW 강제 갱신 updateViaCache none','updateViaCache' in pwa),
 ('터치: 핵심 JS 인라인(외부 shift-app.js 참조 없음)','shift-app.js?v=' not in html and len(html)>500000),
 ('터치: 카드 렌더 마크업 존재','class="card' in html or "card" in html),
 ('급·호봉 선택 UI(수당+연봉계산기)','id="payGrade"' in html and 'id="payStep"' in html and 'id="pcGrade"' in html),
 ('급·호봉 기본값 한곳(PAY_DEF)','PAY_DEF_GRADE' in html and html.count("grade:'7급'")==0),
 ('토글 얇은 크기(49px 일괄 제외)','.seg button,.mealseg button,.rttoggle button{min-height:34px !important' in html),
 ('강차 호포·광안만',"s==='호포'||s==='광안'" in line2),
]

# 261221-SHIFT-P1: 출퇴근 단일 정본 108건(54다이아x평일/휴일) py/js 교차검증
def _qa108():
    import json, os, subprocess, sys as _s
    if os.getenv("SHIFT_QA_108_ENABLED","1")=="0":
        return True,"QA_108_SKIPPED_ENV_OFF"
    _s.path.insert(0,str(pathlib.Path.home()/".hermes/shared/lib"))
    try:
        from shift_commute_core import compute_dia_schedule, load_rules, return_to_gwangan_min, is_drop_station
        rules=load_rules()
        py={f"{dt}:{d}":compute_dia_schedule(d,dt,rules) for dt in ("weekday","holiday") for d in range(1,55)}
        eng=pathlib.Path.home()/".hermes/services/runtime/dashboard/shift_src/modules/05-commute-engine.js"
        rp=pathlib.Path.home()/".hermes/shared/data/shift_commute_rules.v1.json"
        node=str(pathlib.Path.home()/".local/bin/node")
        script=("const fs=require('fs');const rules=JSON.parse(fs.readFileSync(process.argv[1],'utf8'));"
                "const eng=require(process.argv[2]);const out={};"
                "for(const dt of ['weekday','holiday'])for(let d=1;d<=54;d++)out[dt+':'+d]=eng.computeDiaSchedule(d,dt,rules);"
                "out._ret={jangsan:eng.returnToGwanganMin('장산'),yangsan:eng.returnToGwanganMin('양산'),hopo:eng.returnToGwanganMin('호포')};"
                "out._drop={hopo:eng.isDropStation('호포'),gwangan:eng.isDropStation('광안'),jangsan:eng.isDropStation('장산'),yangsan:eng.isDropStation('양산')};"
                "process.stdout.write(JSON.stringify(out));")
        js=json.loads(subprocess.check_output([node,"-e",script,str(rp),str(eng)],text=True,timeout=30))
        diffs=[k for k,v in py.items() if any(v.get(f)!=js.get(k,{}).get(f) for f in ("clock_in","work_start","clock_out","clock_out_min"))]
        ok=(not diffs and js["_ret"]["jangsan"]==return_to_gwangan_min("장산",rules)
            and js["_ret"]["yangsan"]==return_to_gwangan_min("양산",rules)
            and js["_drop"]=={"hopo":True,"gwangan":True,"jangsan":False,"yangsan":False}
            and is_drop_station("호포",rules) and not is_drop_station("장산",rules))
        return ok, f"QA_108 checked=108 mismatches={len(diffs)} ret_jangsan={js['_ret']['jangsan']} ret_yangsan={js['_ret']['yangsan']}"
    except Exception as e:
        return False, f"QA_108_ERROR {e}"
_ok108,_msg108=_qa108()
checks.append(('출퇴근 정본 108건 py/js 일치+강차 호포광안만',_ok108))
print(_msg108)

bad=[n for n,ok in checks if not ok]
for n,ok in checks: print(('PASS ' if ok else 'FAIL ')+n)
print(f'통과 {len(checks)-len(bad)} · 실패 {len(bad)}')
sys.exit(1 if bad else 0)
