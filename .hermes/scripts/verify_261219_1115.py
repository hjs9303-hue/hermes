import pathlib,json,xml.etree.ElementTree as ET
d=pathlib.Path.home()/'.hermes/services/runtime/dashboard'
idx=json.loads((d/'data/study_diagram_wave_index.json').read_text(encoding='utf-8'))
files=[x['file'] for x in idx['items'] if x['file'].startswith('NCS_') and x['file'].endswith('함정선별.svg')]
assert len(files)>=5, files
for fn in files: ET.fromstring((d/'study-app/diagrams'/fn).read_text(encoding='utf-8'))
print('VERIFY_1115_OK index',idx['count'],'ncs_svg',len(files))
