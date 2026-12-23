#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261221-2046B 검증: 예시계산 입력·결과에 참값(boolean)이 섞이면 숫자 1로 둔갑하지 않는다."""
import json, subprocess, sys
from pathlib import Path

H = Path.home()
F = H / ".hermes/services/runtime/dashboard/invest_src/modules/25-invest-templates.js"

js = r'''
const fs = require('fs');
const code = fs.readFileSync(process.env.KR2_TPL_JS, 'utf8');
const els = {};
global.esc = s => String(s == null ? '' : s);
global.renderGuide = function(){ return ''; };
global.document = { getElementById: id => els[id] || null, addEventListener(){} };
global.window = { addEventListener(){} };
global.setTimeout = () => {};
const api = new Function(code + '; return {gm9N, gm9Nf, gm9CalcM, gm9CalcV};')();
function setv(id, v){ els[id] = { id, value: v, innerHTML: '', textContent: '' }; }
function run(vals){
  for (const k of ['gm9m_total','gm9m_splits','gm9m_inv','gm9m_qty','gm9m_price','gm9v_prev','gm9v_pool','gm9v_g','gm9v_dep','gm9v_band','gm9v_eval']) setv(k, '');
  els.gm9m_out = { innerHTML: '' }; els.gm9v_out = { innerHTML: '' };
  for (const [k, v] of Object.entries(vals)) els[k].value = v;
  try { api.gm9CalcM(); } catch(e){}
  try { api.gm9CalcV(); } catch(e){}
  return { m: els.gm9m_out.innerHTML, v: els.gm9v_out.innerHTML };
}
const base = { gm9m_total:'10000', gm9m_splits:'40', gm9m_inv:'2500', gm9m_qty:'50', gm9m_price:'55', gm9v_prev:'5000', gm9v_pool:'1000', gm9v_g:'10', gm9v_dep:'250', gm9v_band:'15', gm9v_eval:'5400' };
const out = {};
out.base = run(base);
out.boolAll = run({ ...base, gm9m_total:true, gm9m_splits:true, gm9m_inv:true, gm9m_qty:true, gm9m_price:true, gm9v_prev:true, gm9v_pool:true, gm9v_g:true, gm9v_dep:true, gm9v_band:true, gm9v_eval:true });
out.boolOne = run({ ...base, gm9m_splits:true });
out.falseVal = run({ ...base, gm9m_price:false, gm9v_eval:false });
out.arrObj = run({ ...base, gm9m_total:[1], gm9v_prev:{a:1} });
out.numTyped = run({ ...base, gm9m_splits:40, gm9v_eval:5400 });
out.nf = { trueV: api.gm9Nf(true), falseV: api.gm9Nf(false), num: api.gm9Nf(2500), str: api.gm9Nf('2500'), nan: api.gm9Nf(NaN) };
out.n = { trueV: String(api.gm9N('x')), };
console.log(JSON.stringify(out));
'''

r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=60,
                   env={**__import__("os").environ, "KR2_TPL_JS": str(F)})
if r.returncode != 0:
    print("node fail", r.stderr[-500:]); sys.exit(1)
d = json.loads(r.stdout.strip().splitlines()[-1])
fails = []
def chk(name, cond, det=""):
    print(("PASS " if cond else "FAIL ") + name + (" — " + str(det)[:200] if det else ""))
    if not cond: fails.append(name)

def nums(html):
    import re
    return re.findall(r"<b>([^<]*)</b>", html)

chk("정상 계산 유지(1회 매수금 250·T 10·V 5,350)", "250" in d["base"]["m"] and "10" in d["base"]["m"] and "5,350" in d["base"]["v"], d["base"]["v"])
chk("참값 입력 전부 → 숫자 1로 계산 안 됨", "1,000" not in d["boolAll"]["m"] and "10,000" not in d["boolAll"]["m"], d["boolAll"]["m"][:120])
chk("참값 입력 결과는 -- 표시", "--" in d["boolAll"]["m"] and "--" in d["boolAll"]["v"], d["boolAll"]["v"][:120])
chk("분할 수 true → 1회 매수금 10,000 아님", "10,000" not in d["boolOne"]["m"], d["boolOne"]["m"][:120])
chk("false 입력 → 숫자 0 계산 안 됨", "0%" not in d["falseVal"]["m"] or "--" in d["falseVal"]["m"], d["falseVal"]["m"][:120])
chk("배열·객체 입력 → -- ", "--" in d["arrObj"]["m"] and "--" in d["arrObj"]["v"], d["arrObj"]["m"][:100])
chk("입력칸 값은 DOM 처럼 문자열만 통과(숫자 타입은 거절)", "250" not in d["numTyped"]["m"] and "--" in d["numTyped"]["m"], d["numTyped"]["m"][:100])
out_str = None
chk("gm9Nf(true/false)는 --", d["nf"]["trueV"] == "--" and d["nf"]["falseV"] == "--", d["nf"])
chk("gm9Nf(2500) 정상", d["nf"]["num"] == "2,500", d["nf"]["num"])
chk("gm9Nf('2500')는 -- (문자열 숫자 통과 안 함)", d["nf"]["str"] == "--", d["nf"]["str"])

src = F.read_text(encoding="utf-8")
chk("소스에 2046B 표식", "261221-2046B" in src)
nr = subprocess.run(["node", "--check", str(F)], capture_output=True, text=True, timeout=60)
chk("node --check rc0", nr.returncode == 0, nr.stderr[-150:])
html = (H / ".hermes/services/runtime/dashboard/invest.html").read_text(encoding="utf-8", errors="ignore")
chk("invest.html 에 2046B 반영", "261221-2046B" in html)
print("VERDICT", "OK" if not fails else "FAIL " + ",".join(fails))
sys.exit(0 if not fails else 1)
