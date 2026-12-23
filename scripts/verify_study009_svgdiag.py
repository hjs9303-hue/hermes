#!/usr/bin/env python3
"""261223-STUDY-009 도식화 SVG 64종 + 개념연결 검증 (출력 있음)."""
import json, pathlib, sys, urllib.request

D = pathlib.Path('/home/fred9303/.hermes/services/runtime/dashboard')
out = {}
ok = True

j = D / 'data/study_svg_diagrams.json'
out['diagrams_json'] = j.exists() and j.stat().st_size > 0
n = 0
if out['diagrams_json']:
    d = json.loads(j.read_text(encoding='utf-8'))
    n = len(d.get('items', [])) if isinstance(d, dict) else len(d)
    out['diagram_count'] = n

js = D / 'static/study_modules/js/study_svg_diag.js'
out['js_exists'] = js.exists() and js.stat().st_size > 0

h = D / 'study.html'
out['study_html_bytes'] = h.stat().st_size if h.exists() else 0

try:
    r = urllib.request.urlopen('http://127.0.0.1:8082/api/study/svg-diagrams', timeout=10)
    out['api_status'] = r.status
    out['api_bytes'] = len(r.read())
except Exception as e:
    out['api_status'] = 'ERR ' + str(e)[:80]

try:
    r2 = urllib.request.urlopen('http://127.0.0.1:8082/study.html', timeout=10)
    out['page_status'] = r2.status
except Exception as e:
    out['page_status'] = 'ERR ' + str(e)[:80]

if not out['diagrams_json']: ok = False
if out.get('diagram_count', 0) < 60: ok = False
if not out['js_exists']: ok = False
if out['study_html_bytes'] < 900000: ok = False
if out['api_status'] != 200: ok = False
if out['page_status'] != 200: ok = False

print('STUDY009 verify:', 'PASS' if ok else 'FAIL')
print(json.dumps(out, ensure_ascii=False))
sys.exit(0 if ok else 1)
