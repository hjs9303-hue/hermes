#!/usr/bin/env python3
from sentence_transformers import SentenceTransformer
m = SentenceTransformer('sentence-transformers/all-MiniLM-L6-v2')
t1 = 'Apple earnings report'
t2 = 'Apple Inc. reports record quarterly revenue driven by iPhone sales'
e1 = m.encode(t1)
e2 = m.encode(t2)
cos = sum(a*b for a,b in zip(e1, e2))
print('Cosine similarity:', cos)
print('Cosine distance:', 1 - cos)
print('Threshold 0.15 means cosine similarity > 0.85')