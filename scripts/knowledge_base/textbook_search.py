#!/usr/bin/env python3
"""
textbook_search.py — 5435 정본 교재 지식 검색기 (CLI / 에이전트 도구)
- 키워드나 자연어 질의를 받아 educational_materials에서 가장 연관성 높은 교재 1~3편 검색
- 출처(화자, 영상 ID, 교재 ID)와 함께 핵심 설명과 답변 출력
"""

import sys
import argparse
import psycopg2
import json

def get_db_conn():
    return psycopg2.connect(
        host='localhost',
        port=5435,
        user='osuser',
        password='@jwlw939812',
        dbname='personalos'
    )

def search_textbooks(query: str, limit=3):
    conn = get_db_conn()
    cur = conn.cursor()
    
    terms = [t.strip() for t in query.split() if len(t.strip()) >= 2]
    if not terms:
        terms = [query]
        
    # Build ILIKE query
    where_clauses = []
    params = []
    for term in terms:
        where_clauses.append("""(
            title ILIKE %s OR 
            core_topic ILIKE %s OR 
            core_concept ILIKE %s OR 
            easy_explanation ILIKE %s OR 
            keywords::text ILIKE %s
        )""")
        p = f"%{term}%"
        params.extend([p, p, p, p, p])
        
    where_sql = " AND ".join(where_clauses)
    sql = f"""
    SELECT 
        material_id, title, subtitle, core_concept, easy_explanation, 
        real_examples, source_video_id
    FROM educational_materials
    WHERE {where_sql}
    ORDER BY 
        CASE WHEN title ILIKE %s THEN 0 ELSE 1 END,
        updated_at DESC
    LIMIT {int(limit)};
    """
    params.append(f"%{terms[0]}%")
    
    cur.execute(sql, params)
    rows = cur.fetchall()
    conn.close()
    return rows

def format_search_results(rows):
    if not rows:
        return "관련된 정본 교육 교재를 찾지 못했습니다."
        
    out = []
    for i, r in enumerate(rows, 1):
        mat_id, title, subtitle, concept, easy_exp, examples, vid = r
        out.append(f"[{i}] {title} (교재 ID: {mat_id}, 영상 ID: {vid})")
        out.append(f"- 핵심 개념: {concept}")
        out.append(f"- 실전 설명 요약:\n{easy_exp}")
        out.append("")
    return "\n".join(out)

def main():
    parser = argparse.ArgumentParser(description="5435 정본 교재 지식 검색기")
    parser.add_argument("query", help="검색할 질문이나 키워드")
    parser.add_argument("--limit", type=int, default=2, help="최대 출력 개수")
    args = parser.parse_args()
    
    results = search_textbooks(args.query, limit=args.limit)
    print(format_search_results(results))

if __name__ == "__main__":
    main()
