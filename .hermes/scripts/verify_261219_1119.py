import pathlib,json,xml.etree.ElementTree as ET
d=pathlib.Path.home()/'.hermes/services/runtime/dashboard'
idx=json.loads((d/'data/study_diagram_wave_index.json').read_text(encoding='utf-8'))
files=[x['file'] for x in idx['items'] if x['file'].startswith('기계_함정')]
assert len(files)>=7, files
for fn in files: ET.fromstring((d/'study-app/diagrams'/fn).read_text(encoding='utf-8'))
print('VERIFY_1119_OK index',idx['count'],'machine_trap_svg',len(files))
