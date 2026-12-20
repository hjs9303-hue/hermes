#!/usr/bin/env python3
"""Insert test articles with real embeddings."""
from sentence_transformers import SentenceTransformer
import psycopg2

model = SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')
texts = [
    "Apple Inc. reports record quarterly revenue driven by iPhone sales",
    "Microsoft Azure cloud revenue grows 30% year over year", 
    "Tesla delivers record number of vehicles in Q4",
    "Federal Reserve keeps interest rates unchanged",
    "Bitcoin reaches new all-time high above 70k",
]
embeddings = model.encode(texts).tolist()

conn = psycopg2.connect(host="localhost", port=5434, database="hermes", user="hermes", password="hermes")
cur = conn.cursor()

for i, (text, emb) in enumerate(zip(texts, embeddings)):
    emb_str = '[' + ','.join(str(x) for x in emb) + ']'
    cur.execute("""
        INSERT INTO articles (title, url, source, published_at, content_hash, content, embedding, tickers, tags, article_metadata, created_at, updated_at)
        VALUES (%s, %s, %s, NOW(), %s, %s, %s::vector(384), '[]', '[]', '{}', NOW(), NOW())
        ON CONFLICT (content_hash) DO NOTHING
    """, (f"Test {i}", f"https://example.com/{i}", "test", f"test-hash-{i}", text, emb_str))

conn.commit()
cur.close()
conn.close()
print("Inserted test articles with real embeddings")