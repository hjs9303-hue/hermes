#!/usr/bin/env python3
import json, sys
d=json.load(open('/home/fred9303/.hermes/state/inv_final_qa.json'))
assert d['overall']=='PARTIAL_PASS', d.get('overall')
print('INV_QA_CHECKS', len(d['checks']))
p='/mnt/nas_10tb/hermes/04_에이전트_협업/공유/백로그_큐/증거/2026-12-21_261221-INV-FINAL-QA_투자앱_Wave1-3_최종QA_keyring_3.md'
s=open(p,encoding='utf-8').read()
assert '부분 PASS' in s
print('EVIDENCE_OK', len(s))
