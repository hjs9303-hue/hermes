"""Repeatable request cases; live acquisition is explicitly separate from fixtures."""
from __future__ import annotations
import argparse
import json
from pathlib import Path
import sys
from copy import deepcopy
ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from scripts.knowledge_base.book.identity import select_book_candidate, resolve_book_identity


def run(live=False):
    candidate = {'title':'불변의 법칙','url':'https://www.aladin.co.kr/shop/wproduct.aspx?ItemId=334061481','source_type':'korean_bookstore','book_meta':{'title':'불변의 법칙','author':'모건 하우절','publisher':'서삼독','year':'2024','isbn':'9791198517425'}}
    other = deepcopy(candidate)
    other['book_meta'].update(author='동명 도서 테스트 저자', isbn='9780000000002')
    cases = [
        ('정확한 제목','불변의 법칙',[candidate],'selected'),
        ('자연어 저자와 제목','모건 하우절이 쓴 『불변의 법칙』 읽어줘',[candidate],'selected'),
        ('제목 오타','불변의 법칩',[candidate],'clarify'),
        ('주제 설명','모건 하우절이 쓴 안 변하는 것에 관한 책',[candidate],'clarify'),
        ('동명 도서','불변의 법칙',[candidate,other],'clarify'),
        ('후보 없음','알 수 없는 책',[],'not_found'),
    ]
    outcomes=[]
    for name,query,rows,expected in cases:
        actual=select_book_candidate(query,rows)['action']
        outcomes.append({'name':name,'input':query,'expected':expected,'actual':actual,'passed':actual==expected})
    report={'fixture_cases':outcomes,'fixture_passed':all(row['passed'] for row in outcomes),'live_acquisition':{'executed':False},'live_generation':{'executed':False},'delivery':{'executed':False}}
    if live:
        from scripts.knowledge_base.book.research_pipeline import collect_book_research
        identity=resolve_book_identity(candidate['title'],candidate)
        research=collect_book_research(candidate['title'],[candidate],book_key=identity.book_id)
        report['live_acquisition']={'executed':True,'book_identity':identity.as_dict(),'diagnostics':research['diagnostics'],'coverage':research['coverage']}
    return report


if __name__=='__main__':
    parser=argparse.ArgumentParser()
    parser.add_argument('--live',action='store_true')
    args=parser.parse_args()
    report=run(args.live)
    target=ROOT/'runtime/audits/book_request_benchmark.json'
    target.write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps({'fixture_passed':report['fixture_passed'],'live_acquisition':report['live_acquisition'].get('diagnostics',{}).get('material_status'),'report':str(target)},ensure_ascii=False))
    raise SystemExit(0 if report['fixture_passed'] else 1)
