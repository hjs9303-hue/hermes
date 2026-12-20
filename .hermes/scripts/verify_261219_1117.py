import pathlib,json,xml.etree.ElementTree as ET
d=pathlib.Path.home()/'.hermes/services/runtime/dashboard'
idx=json.loads((d/'data/study_diagram_wave_index.json').read_text(encoding='utf-8'))
files=[x['file'] for x in idx['items'] if x['file'].endswith('.svg') and x['file'].startswith(('부교공_0','면접_0'))]
assert idx['count']==len(idx['items'])>=61, idx['count']
for fn in files:
    ET.fromstring((d/'study-app/diagrams'/fn).read_text(encoding='utf-8'))
print('VERIFY_1117_OK count',idx['count'],'corp_interview',len(files))
