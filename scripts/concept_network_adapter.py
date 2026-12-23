"""

# 정본 참조 경로
CANONICAL_CONCEPT_NETWORK = "/home/fred9303/.hermes/profiles/supervisor_bot/concept_network_68.json"
CANONICAL_REGISTRY = "/home/fred9303/.hermes/profiles/supervisor_bot/material_registry.yaml"
CANONICAL_GOVERNANCE = "/home/fred9303/.hermes/profiles/supervisor_bot/concept_governance_rules.yaml"
CANONICAL_ADAPTER_SCHEMA = "/home/fred9303/.hermes/profiles/supervisor_bot/adapter_schema.yaml"
CANONICAL_LEARNING_SCHEMA = "/home/fred9303/.hermes/profiles/supervisor_bot/learning_unit_schema.yaml"

개념망 입력 어댑터
자료 → 원문 세그먼트 → 증거 → 개념망

책임: 자료 형식 변환, 증거 추출, 개념 연결
책임 아님: 정답판정, 오답관리, 복습, 성과추적 (기존 엔진 책임)
"""

import json
import re
import yaml
from pathlib import Path
from collections import defaultdict
from datetime import datetime


class ConceptNetworkAdapter:
    def __init__(self, registry_path, nas_root, output_path):
        self.registry_path = Path(registry_path)
        self.nas_root = Path(nas_root)
        self.output_path = Path(output_path)
        self.ocr_base = Path('/home/fred9303/.hermes/ocr_extraction')
        
        # Load registry
        with open(self.registry_path, 'r', encoding='utf-8') as f:
            data = yaml.safe_load(f)
        self.items = data.get('material_registry', [])
        self.trust = [i for i in self.items if i.get('final_status') == '신뢰_가능']
        
        # Concept keywords
        self.concept_keywords = {
            '하중': ['하중', '하중력', '외력', '축하중', '집중하중', '분포하중'],
            '응력': ['응력', '정상응력', '전단응력', '비틀림응력', '최대응력', '피로응력', '응력집중'],
            '변형': ['변형', '변형률', '변위', '늘어남', '줄어듬', '영구변형', '탄성변형'],
            '변형률': ['변형률', '변형도', 'strain', '종변형률', '전단변형률'],
            '탄성계수': ['탄성계수', '영률', 'E=', 'E =', '탄성률', '종탄성계수', '전단탄성계수'],
            '탄성': ['탄성', '탄성한도', '비례한도', '훅의법칙', '후크의법칙', '탄성변형'],
            '영률': ['영률', 'E=', 'E =', '탄성계수'],
            '포아송비': ['포아송비', '푸아송비', 'ν'],
            '항복': ['항복', '항복강도', '항복점', 'yield'],
            '파괴': ['파괴', '파괴강도', '파괴점', '파단', '파괴인성'],
            '피로': ['피로', '피로강도', '피로수명', '피로파괴', 'S-N곡선'],
            '소성': ['소성', '소성변형', '소성변형률', 'plastic'],
            '인성': ['인성', '충격인성', '충격시험', 'Charpy', 'Izod'],
            '경도': ['경도', '로크웰', '비커스', '브리넬', '모스'],
            '열처리': ['열처리', '담금질', '퀜칭', '어닐링', '템퍼링'],
            '응력집중': ['응력집중', '응력 집중'],
            '전단응력': ['전단응력', '전단', 'shear'],
            '굽힘': ['굽힘', '굽힘모멘트', '휨', '굽힘응력'],
        }
        
        self.exclusion_rules = {
            '하중': ['변형률', '변형', '응력', '탄성'],
            '응력': ['하중 자체', '변형 자체', '파괴 자체'],
            '변형': ['응력 자체', '탄성 자체'],
            '변형률': ['변형 자체', '응력 자체'],
            '탄성계수': ['변형 자체', '응력 자체'],
            '탄성': ['소성 자체', '파괴 자체'],
            '영률': ['변형률 자체', '응력 자체'],
            '포아송비': ['탄성 자체', '변형률 자체'],
        }
    
    def load_text(self, item):
        """Load text from registry item"""
        path = item.get('path', '')
        full_path = self.nas_root / path
        
        # Original text files
        if full_path.exists() and full_path.is_file() and full_path.suffix.lower() in ['.txt', '.md']:
            try:
                text = full_path.read_text(encoding='utf-8', errors='ignore')
                if len(text) > 100:
                    return text
            except Exception as _e:
                _ = _e
        
        # PDF OCR alternatives
        if path.endswith('.pdf'):
            pdf_name = Path(path).stem
            for base in [self.nas_root / '03_원본_문서', self.nas_root / '05_텍스트_추출본']:
                if base.exists():
                    for txt in base.glob('*.txt'):
                        if pdf_name[:20] in txt.name or txt.name[:20] in pdf_name:
                            if txt.stat().st_size > 100:
                                return txt.read_text(encoding='utf-8', errors='ignore')
            
            # Check new OCR results
            ocr_txt = self.ocr_base / 'pdf' / f"{pdf_name}.txt"
            if ocr_txt.exists() and ocr_txt.stat().st_size > 100:
                return ocr_txt.read_text(encoding='utf-8', errors='ignore')
        
        # HWP alternatives
        if path.endswith('.hwp'):
            hwp_name = Path(path).stem
            for base in [self.nas_root / '05_텍스트_추출본', self.nas_root / '03_원본_문서']:
                if base.exists():
                    for txt in base.glob('*.txt'):
                        if hwp_name[:20] in txt.name or txt.name[:20] in hwp_name:
                            if txt.stat().st_size > 100:
                                return txt.read_text(encoding='utf-8', errors='ignore')
            
            # Check new HWP conversion results
            hwp_txt = self.ocr_base / 'hwp' / f"{hwp_name}.txt"
            if hwp_txt.exists() and hwp_txt.stat().st_size > 100:
                return hwp_txt.read_text(encoding='utf-8', errors='ignore')
        
        return None
    
    def extract_evidence(self, text, source, concept_keywords, exclusion_rules=None):
        """Extract evidence segments from text"""
        segments = {'definition': [], 'formula': [], 'problem': [], 'indirect': []}
        seen = set()
        
        for kw in concept_keywords:
            indices = [i for i in range(len(text)) if text.startswith(kw, i)]
            for idx in indices[:20]:
                start = max(0, idx - 150)
                end = min(len(text), idx + 400)
                snippet = text[start:end].replace('\n', ' ')
                key = snippet[:80]
                
                if key in seen:
                    continue
                seen.add(key)
                
                # Apply exclusion rules
                if exclusion_rules:
                    if any(rule in snippet for rule in exclusion_rules):
                        continue
                
                # Classify segment
                is_problem = any(k in source for k in ['기출', '문제', '모의', '복원', '610제'])
                if is_problem:
                    if '정답' in snippet or '해설' in snippet or '답' in snippet[:100]:
                        segments['problem'].append({
                            'source': source,
                            'snippet': snippet[:300],
                            'connection_type': 'direct'
                        })
                    else:
                        segments['indirect'].append({
                            'source': source,
                            'snippet': snippet[:300],
                            'connection_type': 'indirect'
                        })
                elif '=' in snippet:
                    segments['formula'].append({
                        'source': source,
                        'snippet': snippet[:300],
                        'connection_type': 'formula'
                    })
                else:
                    segments['definition'].append({
                        'source': source,
                        'snippet': snippet[:300],
                        'connection_type': 'definition'
                    })
        
        return segments
    
    def run(self):
        """Run adapter: load materials, extract evidence, update concept network"""
        print(f"=== 개념망 입력 어댑터 실행 ===")
        print(f"신뢰_가able 자료: {len(self.trust)}개")
        
        # Load existing concept network
        if self.output_path.exists():
            network = json.loads(self.output_path.read_text(encoding='utf-8'))
        else:
            network = {}
        
        # Process each material
        processed = 0
        total_evidence = 0
        
        for item in self.trust:
            text = self.load_text(item)
            if not text:
                continue
            
            source = item.get('path', '')
            processed += 1
            
            # Extract evidence for each concept
            for cname, keywords in self.concept_keywords.items():
                excl = self.exclusion_rules.get(cname, [])
                evidence = self.extract_evidence(text, source, keywords, excl)
                
                if cname not in network:
                    network[cname] = {
                        'concept_id': cname,
                        'name': cname,
                        'evidence_count': 0,
                        'sources_count': 0,
                        'evidence': {'definition': [], 'formula': [], 'problem': [], 'indirect': []},
                        'learning_path': {'prerequisites': [], 'next_concepts': [], 'related': [], 'confused': []},
                        'quality': {'has_definition': False, 'has_formula': False, 'has_problem': False, 'pass': False}
                    }
                
                # Add evidence (deduplicate)
                for category, items in evidence.items():
                    existing_keys = set()
                    for existing in network[cname]['evidence'][category]:
                        existing_keys.add((existing.get('source', ''), existing.get('snippet', '')[:60]))
                    
                    added = 0
                    for item in items:
                        key = (item['source'], item['snippet'][:60])
                        if key not in existing_keys:
                            network[cname]['evidence'][category].append(item)
                            added += 1
                    
                    total_evidence += added
        
        # Update metadata
        for cname in network:
            network[cname]['evidence_count'] = sum(len(v) for v in network[cname]['evidence'].values())
            sources = set()
            for cat_items in network[cname]['evidence'].values():
                for item in cat_items:
                    sources.add(item.get('source', ''))
            network[cname]['sources_count'] = len(sources)
            
            # Update quality
            ev = network[cname]['evidence']
            network[cname]['quality'] = {
                'has_definition': len(ev['definition']) > 0,
                'has_formula': len(ev['formula']) > 0,
                'has_problem': len(ev['problem']) > 0 or len(ev['indirect']) > 0,
                'pass': len(ev['definition']) > 0 and len(ev['formula']) > 0 and (len(ev['problem']) > 0 or len(ev['indirect']) > 0)
            }
        
        # Save
        self.output_path.write_text(json.dumps(network, ensure_ascii=False, indent=2))
        
        print(f"처리된 자료: {processed}개")
        print(f"추가된 증거: {total_evidence}개")
        print(f"총 개념: {len(network)}개")
        print(f"품질 기준: {'✅ PASS' if all(c['quality']['pass'] for c in network.values()) else '❌ FAIL'}")
        
        return network


if __name__ == '__main__':
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    adapter = ConceptNetworkAdapter(
        registry_path='/home/fred9303/.hermes/profiles/supervisor_bot/material_registry.yaml',
        nas_root='/mnt/nas_10tb/hermes/헤르메스 학습 자료/부산교통공사 운전직 대비 자료/기계일반',
        output_path='/home/fred9303/.hermes/profiles/supervisor_bot/concept_network_68.json'
    )
    network = adapter.run()
