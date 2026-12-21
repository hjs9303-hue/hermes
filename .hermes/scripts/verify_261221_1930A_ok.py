#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""261221-1930A 검증: node 단위 시험 — 잘못된 버튼값에 설정이 안 바뀐다."""
import json, subprocess, sys
from pathlib import Path

F = Path.home() / ".hermes/services/runtime/dashboard/invest_src/modules/02-vr.js"
js = r'''
const fs = require('fs');
global.window = {}; global.document = { querySelector(){ return null; } };
let S = { cfg: { mode: "거치식" }, vr: { poolLimit: 50, g: 20, band: 15, ticker: "TQQQ" } };
global.INV = { S, set(k,v){ const p=k.split("."); let o=S; for(let i=0;i<p.length-1;i++) o=o[p[i]]=o[p[i]]||{}; o[p[p.length-1]]=v; } };
global.render = function(){}; global.toast = function(){};
const ACT = {};
eval(fs.readFileSync(process.env.KR2_VR_JS, 'utf8'));
function btn(v){ return { dataset: { act: v } }; }
const out = {};
const cases = ["vrMode:적립식:75","vrMode:해킹:75","vrMode:적립식:99","vrMode:","vrMode:적립식:50","vrMode:인출식:25","vrSetG:30","vrSetG:99","vrSetG:0x1f","vrSetG:1e2","vrSetBand:10","vrSetBand:33","vrSetBand:-5"];
for (const c of cases) {
  const k = c.split(":")[0];
  if (k === "vrSym") continue;
  const before = JSON.stringify(S.cfg)+JSON.stringify(S.vr);
  ACT[k](btn(c));
  out[c] = { changed: before !== JSON.stringify(S.cfg)+JSON.stringify(S.vr), mode: S.cfg.mode, poolLimit: S.vr.poolLimit, g: S.vr.g, band: S.vr.band };
}
// 종목 시험
(async () => {
  ACT.vrLoadPrice = async () => {};
  for (const c of ["vrSym:TQQQ","vrSym:SOXL","vrSym:AAPL","vrSym:","vrSym:tqqq " ]) {
    S.vr.ticker = "TQQQ";
    await ACT.vrSym(btn(c));
    out[c] = { changed: S.vr.ticker !== "TQQQ", ticker: S.vr.ticker };
  }
  console.log(JSON.stringify(out));
})();
'''
r = subprocess.run(["node", "-e", js], capture_output=True, text=True, timeout=60,
                   env={**__import__("os").environ, "KR2_VR_JS": str(F)})
if r.returncode != 0:
    print("node fail", r.stderr[-400:]); sys.exit(1)
d = json.loads(r.stdout.strip().splitlines()[-1])
fails = []
def chk(name, cond, det=""):
    print(("PASS " if cond else "FAIL ") + name + (" — " + str(det) if det else ""))
    if not cond: fails.append(name)

chk("적립식:75 적용", d["vrMode:적립식:75"]["mode"] == "적립식" and d["vrMode:적립식:75"]["poolLimit"] == 75)
chk("없는 모드 무시", d["vrMode:해킹:75"]["changed"] is False, d["vrMode:해킹:75"])
chk("한도 어긋난 모드 무시", d["vrMode:적립식:99"]["changed"] is False and d["vrMode:적립식:99"]["mode"] == "적립식")
chk("빈 모드 무시", d["vrMode:"]["changed"] is False)
chk("적립식:50(한도 불일치) 무시", d["vrMode:적립식:50"]["changed"] is False)
chk("인출식:25 적용", d["vrMode:인출식:25"]["poolLimit"] == 25)
chk("G 30 적용", d["vrSetG:30"]["g"] == 30)
chk("G 99 무시", d["vrSetG:99"]["changed"] is False)
chk("G 0x1f 무시", d["vrSetG:0x1f"]["changed"] is False)
chk("G 1e2 무시", d["vrSetG:1e2"]["changed"] is False)
chk("밴드 10 적용", d["vrSetBand:10"]["band"] == 10)
chk("밴드 33 무시", d["vrSetBand:33"]["changed"] is False)
chk("밴드 -5 무시", d["vrSetBand:-5"]["changed"] is False)
chk("종목 TQQQ→SOXL", d["vrSym:SOXL"]["ticker"] == "SOXL")
chk("종목 AAPL 무시", d["vrSym:AAPL"]["changed"] is False)
chk("종목 빈값 무시", d["vrSym:"]["changed"] is False)
chk("종목 소문자 공백 정규화", d["vrSym:tqqq "]["ticker"] == "TQQQ")
print("VERDICT", "OK" if not fails else "FAIL " + ",".join(fails))
sys.exit(0 if not fails else 1)
