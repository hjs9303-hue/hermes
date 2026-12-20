#!/usr/bin/env python3
import os, time
OUT = "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/N100_포트지도.md"
MAP = [
    ("8090", "pickle-bridge v4.2", "피클·키링 공용 브리지 (/ask, /ask-batch, /ask-moa, /vision, /exec, /nas/search, /events)"),
    ("18081", "10키 NVIDIA LLM 프록시", "지우 님 구축 10개 API 키 라운드로빈 프록시"),
    ("8082", "HERMES 개인 AI 연구소", "투자·시그널·브리핑 PWA 대시보드"),
    ("18080", "Open-WebUI", "브라우저용 웹 챗 UI"),
    ("8000", "Paperless-ngx", "문서·영수증 관리 시스템"),
    ("5678", "n8n", "워크플로우 자동화 엔진"),
    ("4416", "bgutil-provider", "유튜브 PO-Token 봇 차단 우회 서버"),
    ("3000", "Grafana", "모니터링 대시보드 (Pushgateway: 9091)"),
    ("5001", "Dockge", "도커 스택 관리 UI"),
    ("5000 / 8083 / 8085", "웹앱 / 보조 포트", "개인 웹앱 및 내부 서비스"),
]
lines = [f"# N100 전체 서비스 포트 지도 ({time.strftime('%Y-%m-%d %H:%M')})\n", "| 포트 | 서비스 | 설명 |", "| --- | --- | --- |"]
for p, n, d in MAP: lines.append(f"| {p} | {n} | {d} |")
os.makedirs(os.path.dirname(OUT), exist_ok=True)
open(OUT, "w", encoding="utf-8").write("\n".join(lines))
print("PORT_MAP_WRITTEN:", OUT)
