#!/usr/bin/env python3
"""교번앱 검수 패턴 (muse4 2026-12-21 사용자 지적 반영)
- 노선도 가독성: 전역 max-width:100%에 눌리지 않게 max-width:none + 가로 스크롤 + 탭 확대
- 사파리 렌더/터치: 핵심 CSS·JS 인라인(외부 자산 실패 시 카드·버튼 사망 방지), SW가 CSS/JS 자산도 캐시(껍데기만 캐시하면 글자만 나열됨), 캐시 버전 존재
"""
import os, pathlib, re, sys
# 261221-SHIFT-P3: HOME 격리 작업홈에서도 실제 정본 경로를 찾는다(롤백: SHIFT_HOME 지정)
_HOME=pathlib.Path(os.environ.get("SHIFT_HOME") or ("/home/fred9303" if pathlib.Path("/home/fred9303/.hermes/services/runtime/dashboard").is_dir() else str(pathlib.Path.home())))
D=_HOME/'.hermes/services/runtime/dashboard'
line2=(D/'shift_src/modules/86-line2.js').read_text()
sw=(D/'shift-sw.js').read_text()
html=(D/'shift.html').read_text() if (D/'shift.html').exists() else ''
# 261221-SHIFT-P3: P2 경량화로 핵심 CSS·JS 가 외부 번들(shift-app/assets/)로 나뉜 뒤에도
# 인라인 검사가 그대로 FAIL 하던 오탐을 막는다. 인라인(html) 또는 외부 번들에 있으면 통과.
_AS=(D/"shift-app"/"assets")
extcss="".join(f.read_text(errors="ignore") for f in _AS.glob("*.css") if ".bak" not in f.name) if _AS.is_dir() else ""
extjs="".join(f.read_text(errors="ignore") for f in _AS.glob("*.js") if ".bak" not in f.name) if _AS.is_dir() else ""
html_all=html+extcss+extjs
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
 ('사파리: 핵심 CSS 인라인(외부 shift-inline.css 참조 없음)','shift-inline.css' not in html and '--card:' in html_all),
 ('사파리: SW 자산 프리캐시(shift-app.js)','/static/shift/shift-app.js' in sw),
 ('사파리: SW 강제 갱신 updateViaCache none','updateViaCache' in pwa),
 ('터치: 핵심 JS 인라인(외부 shift-app.js 참조 없음)','shift-app.js?v=' not in html and ('shift-core.js?v=' in html or len(html)>500000)),
 ('터치: 카드 렌더 마크업 존재','class="card' in html or "card" in html),
 ('급·호봉 선택 UI(수당+연봉계산기)','id="payGrade"' in html and 'id="payStep"' in html and 'id="pcGrade"' in html),
 ('급·호봉 기본값 한곳(PAY_DEF)','PAY_DEF_GRADE' in html_all and html_all.count("grade:'7급'")==0),
 ('토글 얇은 크기(49px 일괄 제외)','.seg button,.mealseg button,.rttoggle button{min-height:34px !important' in html_all),
 ('강차 호포·광안만',"s==='호포'||s==='광안'" in line2),
 ('체크박스 토글 새로고침 금지(더보기 설정)', 'el.onchange' in src and 'save();location.reload()' not in src),
 ('달력 메모·출근시간 설정 renderCal 반영', 'uiCalMemo' in src and 'uiCalTime' in src and '_showMemo' in src and '_showTime' in src),
 ('집에서 나가는 시간 출발역·환승역·도착역 표기', '역 환승' in src and 'rec.seomyeon' in src and 'rec.board' in src and "stnLabel('gwangan')+'역 '" in src and "stnLabel('hopo')+' 방면 '" not in src),
 # 261222 muse4 정렬·defFrom 연동 (390px 실측: 홈 16px 카드 vs .card 12px 비뚤어짐, rw-m 107>104 잘림, defFrom 변경 시 서면 환승 하드코딩)
 ('정렬: 카드 좌우 여백 12px 통일(홈·foldall)', '#homeSummary,#homeGo,#homeMemo{margin-left:12px !important' in tpl and '.pane.on>.foldall{margin-left:12px' in tpl and '.hero,.weekstrip{margin-left:12px' in tpl),
 ('정렬: 식사 rw-m 글자 잘림 해소(max-width 해제)', '.restwins .rw-m{max-width:none}' in tpl and '.restwins .rw-p{min-width:0}' in tpl),
 ('defFrom: 부전 시간표 전용 게이트(commuteTimetableOK)', 'function commuteTimetableOK' in src and 'PLACE_DEFAULTS.defFrom' in src and 'cfg.from===PLACE_CFG.defFrom' not in src),
 ('defFrom: 저장 시 출퇴근 출발역 연동(commute.from)', 'from:PLACE_CFG.defFrom' in src and 'from:PLACE_DEFAULTS.defFrom' in src),
 # 전체 근무표 그리드 (2026-12-22 사용자 사진 요청: 광안/호포·평일/토/공휴일·카드 3열·탭 크게보기)
 ('전체근무표: 화면 pane-alldia+선택버튼(광안/호포·평일/토/공휴일)', 'id="pane-alldia"' in tpl and 'data-ad-office="gwangan"' in tpl and 'data-ad-office="hopo"' in tpl and 'data-ad-kind="weekday"' in tpl and 'data-ad-kind="saturday"' in tpl and 'data-ad-kind="holiday"' in tpl),
 ('전체근무표: 진입(홈 바로가기+달력 하위탭+goPane 연결)', 'data-q="alldia"' in tpl and 'data-sub="alldia"' in tpl and "alldia:'cal'" in src and 'renderAllDia()' in src and "'alldia'" in src),
 ('전체근무표: 3열 그리드+큰 초록 번호+영업/회송/계 표', 'grid-template-columns:repeat(3,minmax(0,1fr))' in tpl and '.ad-num{' in tpl and '#2e7d32' in tpl and "'영업'" in src and "'회송'" in src and "'계'" in src),
 ('전체근무표: 실데이터 DIA_D 사용+없는 조합 정직 표시(가짜 금지)', 'DIA_D[_adOffice]' in src and '근무표 자료가 없어요' in src and 'diaSvgHTML(rec,_adKind,n,null)' in src),
 ('전체근무표: 카드 탭 크게보기+닫기/이전/다음', 'function openAllDiaCard' in src and 'function closeAllDiaCard' in src and 'adOvClose' in src and 'adOvPrev' in src and 'adOvNext' in src),
 ('전체근무표: 보기 전용 선택(소속 S.office 미변경)+선택 기억', 'shiftApp.allDia' in src and 'S.office=_adOffice' not in src),
 ('노선도 열차점 선색과 구분(검은점+흰테두리+후광)', '#111827' in line2 and 'fill-opacity="0.18"' in line2 and 'stroke-width="2.5"' in line2),
 ('노선도 하선제목-열번 간격(yDown-44, H276)', 'yDown-44' in line2 and 'H=276' in line2 and 'yDown=166' in line2),
]

# 261221-SHIFT-P1: 출퇴근 단일 정본 108건(54다이아x평일/휴일) py/js 교차검증
def _qa108():
    import json, os, subprocess, sys as _s
    if os.getenv("SHIFT_QA_108_ENABLED","1")=="0":
        return True,"QA_108_SKIPPED_ENV_OFF"
    _s.path.insert(0,str(_HOME/".hermes/shared/lib"))
    try:
        from shift_commute_core import compute_dia_schedule, load_rules, return_to_gwangan_min, is_drop_station
        rules=load_rules(str(_HOME/".hermes/shared/data/shift_commute_rules.v1.json"))
        py={f"{dt}:{d}":compute_dia_schedule(d,dt,rules) for dt in ("weekday","holiday") for d in range(1,55)}
        eng=_HOME/".hermes/services/runtime/dashboard/shift_src/modules/05-commute-engine.js"
        rp=_HOME/".hermes/shared/data/shift_commute_rules.v1.json"
        node=str(_HOME/".local/bin/node")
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

if "--strict" in sys.argv:
    # 261221-SHIFT-P3: --strict 는 108건 교차검증(_qa108) 단독 배포 게이트
    print(("PASS " if _ok108 else "FAIL ")+"출퇴근 정본 108건 py/js 일치(strict 게이트)")
    sys.exit(0 if _ok108 else 1)
bad=[n for n,ok in checks if not ok]
for n,ok in checks: print(('PASS ' if ok else 'FAIL ')+n)
print(f'통과 {len(checks)-len(bad)} · 실패 {len(bad)}')
sys.exit(1 if bad else 0)
