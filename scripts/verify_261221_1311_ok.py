#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261221-1311 검증: 기업정보 본문·표 칸이 덩어리 값이면 [object Object]·true 가 새지 않는다 (합성시험 + 조립 확인)."""
import json, subprocess, sys
from pathlib import Path

H = Path.home()
F = H / ".hermes/services/runtime/dashboard/static/study_modules/js/study_corp.js"

js = r'''
const fs = require('fs');
global.window = { addEventListener(){} };
global.document = { addEventListener(){}, getElementById(){ return null; } };
global.esc = function(x){ return String(x).replace(/&/g,'&amp;').replace(/</g,'&lt;').replace(/>/g,'&gt;'); };
global.inline = function(s){ return String(s); };
global.S = { seg: 'study', subject: 'corp' };
const code = fs.readFileSync(process.env.KR2_CORP_JS, 'utf8');
const api = new Function(code + '; return {corpTableHtml, corpTileGrid, corpLineTiles, corpBlocks, corpInnerHtml, corpCardHtml, corpSecHtml, corpHeroHtml, corpFoldHtml};')();

const objBody = { t: 'object' };
const bad = [];
function scan(label, html) {
  const s = String(html);
  for (const tok of ['[object Object]', '>true<', '>false<', '>undefined<', '>null<', 'NaN']) {
    if (s.indexOf(tok) >= 0) bad.push(label + ':' + tok);
  }
}
// 1. 표 칸이 전부 덩어리/참값/배열
const tbl = { t: 'table', head: ['호선', {x:1}, '역 수', '비고'], rows: [
  ['1호선', {a:1}, true, [1,2]],
  [{k:1}, false, {n:2}, 'ok']
]};
scan('table', api.corpTableHtml(tbl));
scan('table3', api.corpTableHtml({ t:'table', head:['a','b','c','d','e'], rows:[[{a:1},true,false,[1],'x'],['1','2','3','4','5']] }));
scan('tileGrid', api.corpTileGrid([['1호선', {a:1}, true]], ['호선','역 수','비고']));
scan('lineTiles', api.corpLineTiles([['1호선','부산',{a:1},true,'x',false]], ['호선','구간','역 수','개통','전동차','타는 사람']));
scan('goalTable', api.corpTableHtml({ t:'table', head:['경영목표','내용'], rows:[[{a:1}, true],['x',[1,2]]] }));
// 2. 본문 덩어리
scan('blocks(obj)', api.corpBlocks({a:1}).map(b=>JSON.stringify(b)).join(''));
scan('blocks(arr)', api.corpBlocks([1,2]).map(b=>JSON.stringify(b)).join(''));
scan('inner', api.corpInnerHtml([{t:'kv', k:{a:1}, v:true},{t:'li', v:{x:1}},{t:'p', text:{y:1}, bold:false}]));
scan('card', api.corpCardHtml({a:1}, [{t:'p', text:'hello'}]));
// 3. 섹션 통째
const secs = [{ title: {a:1}, body_md: {b:2} }, { title: '2. 표', body_md: '| 호선 | 역 수 |\n|---|---|\n| 1호선 | 40 |' }];
scan('sec0', api.corpSecHtml(secs[0], secs, 0));
scan('hero', api.corpHeroHtml(secs));
scan('fold', api.corpFoldHtml({title:{a:1}, body_md:true}, 0));
// 4. 정상 자료는 그대로 나와야
const good = api.corpTableHtml({ t:'table', head:['호선','역 수'], rows:[['1호선','40']] });
const good2 = api.corpSecHtml({title:'1. 개요', body_md:'## 개요\n- **미션**: 안전\n- 항목 하나'}, [{title:'1. 개요', body_md:'## 개요\n- **미션**: 안전\n- 항목 하나'}], 0);
console.log(JSON.stringify({bad, goodHas40: good.indexOf('40') >= 0, good2Has: good2.indexOf('안전') >= 0 && good2.indexOf('개요') >= 0}));
'''
r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=60,
                   env={**__import__("os").environ, "KR2_CORP_JS": str(F)})
if r.returncode != 0:
    print("node fail", r.stderr[-500:]); sys.exit(1)
d = json.loads(r.stdout.strip().splitlines()[-1])
fails = []
def chk(name, cond, det=""):
    print(("PASS " if cond else "FAIL ") + name + (" — " + str(det) if det else ""))
    if not cond: fails.append(name)

chk("덩어리·참값 누수 0", d["bad"] == [], d["bad"])
chk("정상 표 값 유지", d["goodHas40"] is True)
chk("정상 본문 값 유지", d["good2Has"] is True)

# 조립 확인: study.html 이 study_corp.js 를 싣고 있고, 라이브 파일이 최신이며 문법이 맞다
html = (H / ".hermes/services/runtime/dashboard/study.html").read_text(encoding="utf-8", errors="ignore")
chk("study.html 에서 study_corp.js 로드", "study_corp.js" in html)
src = F.read_text(encoding="utf-8")
chk("study_corp.js 에 1311 방어 코드", "_corpTxt" in src and "261221-1311" in src)
nr = subprocess.run(["node", "--check", str(F)], capture_output=True, text=True, timeout=60)
chk("node --check", nr.returncode == 0, nr.stderr[-200:])
# study.html 에 study_corp.js 가 인라인으로 들어있으면 그쪽도 같아야 한다
if "function api.corpBlocks(" in html:
    chk("study.html 인라인 번들에 1311 반영", "_corpTxt" in html)
print("VERDICT", "OK" if not fails else "FAIL " + ",".join(fails))
sys.exit(0 if not fails else 1)
