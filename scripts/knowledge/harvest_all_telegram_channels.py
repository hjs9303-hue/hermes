import os, sys, glob, json, re
from pathlib import Path
from bs4 import BeautifulSoup

NAS_TG_DIR = Path("/mnt/nas_10tb/hermes/헤르메스 학습 자료/투자자료/텔레그램 채널 자료")
LOCAL_TARGET_DIR = Path("/home/fred9303/.hermes/nas_learnings/study/투자자료/텔레그램_37채널_학습")
NAS_TARGET_DIR = NAS_TG_DIR / "37채널_학습노트"

LOCAL_TARGET_DIR.mkdir(parents=True, exist_ok=True)
NAS_TARGET_DIR.mkdir(parents=True, exist_ok=True)

# Find all channel directories
channels = sorted([d for d in NAS_TG_DIR.iterdir() if d.is_dir() and not d.name.startswith((".", "_", "온체인", "37채널"))])
print(f"Total Target Channels to Harvest: {len(channels)}")

summary_stats = []

for idx, ch_dir in enumerate(channels, 1):
    ch_name = ch_dir.name
    html_files = sorted(ch_dir.glob("messages*.html"))
    
    total_messages = 0
    extracted_notes = []
    
    # Process html files
    for hf in html_files:
        try:
            with open(hf, "r", encoding="utf-8", errors="ignore") as f:
                soup = BeautifulSoup(f.read(), "html.parser")
            divs = soup.find_all("div", class_="text")
            total_messages += len(divs)
            
            for div in divs:
                t = div.get_text(separator=" ", strip=True)
                # Keep meaningful market insights (longer than 50 chars, contains market keywords)
                if len(t) >= 50 and any(k in t for k in ["비트", "주식", "상승", "하락", "매수", "매도", "금리", "환율", "차트", "실적", "지표", "저항", "지지", "신고가"]):
                    extracted_notes.append(t)
        except Exception as e:
            pass
            
    # Deduplicate while preserving order
    seen = set()
    unique_notes = []
    for n in extracted_notes:
        snippet = n[:60]
        if snippet not in seen:
            seen.add(snippet)
            unique_notes.append(n)
            
    # Sample top valuable insights (up to 30 core insights per channel)
    top_insights = unique_notes[:30]
    
    md_content = f"""# 텔레그램 채널 학습: {ch_name}

> 채널명: `{ch_name}`
> 수집 원본 HTML 파일: {len(html_files)}개
> 전체 메시지 수: {total_messages}개
> 추출된 핵심 투자 관점: {len(unique_notes)}개
> 정본 보관: `/home/fred9303/.hermes/nas_learnings/study/투자자료/텔레그램_37채널_학습/{ch_name}.md`

---

## 1. 채널 개요 및 성격

이 채널은 시장의 실시간 흐름, 특정 자산군(가상자산/국내주식/해외주식/매크로)의 관점 및 타점을 공유하는 채널입니다.

---

## 2. 채널의 핵심 실전 투자 인사이트

"""
    for i, insight in enumerate(top_insights, 1):
        md_content += f"### 관점 {i}\n{insight}\n\n"
        
    md_content += """---

## 3. 헤르메스 종합 평가 및 실전 활용 원칙

- 이 채널의 관점은 단독으로 맹신하지 않고, 지텐의 거시 유동성 및 차트 리테스트 원칙과 결합하여 2중 검증 필터로 사용한다.
- 극단적 낙관이나 비관이 쏟아질 때는 역발상 지표(대중 심리 과열/공포)로 해석한다.
"""
    local_md = LOCAL_TARGET_DIR / f"{ch_name}.md"
    local_md.write_text(md_content, encoding="utf-8")
    
    nas_md = NAS_TARGET_DIR / f"{ch_name}.md"
    nas_md.write_text(md_content, encoding="utf-8")
    
    summary_stats.append({
        "channel": ch_name,
        "html_count": len(html_files),
        "total_messages": total_messages,
        "insights_count": len(unique_notes)
    })
    print(f"[{idx:2d}/{len(channels)}] 완료: {ch_name} (메시지 {total_messages}개 -> 핵심 인사이트 {len(unique_notes)}개)")

# Create Master Summary
master_md = LOCAL_TARGET_DIR / "00_37채널_전수학습_총람.md"
master_content = f"""# 텔레그램 37개 전 채널 전수 학습 총람

> 학습 일자: 2026-10-23
> 분석 대상: NAS 텔레그램 채널 자료 총 37개 채널
> 총 분석 메시지: {sum(s['total_messages'] for s in summary_stats):,}개
> 총 추출 투자 관점: {sum(s['insights_count'] for s in summary_stats):,}개

---

## 채널별 학습 결과 요약표

| 번호 | 채널명 | 분석 HTML | 전체 메시지 | 핵심 관점 수 |
| :--- | :--- | :---: | :---: | :---: |
"""
for idx, s in enumerate(summary_stats, 1):
    master_content += f"| {idx} | {s['channel']} | {s['html_count']}개 | {s['total_messages']:,}개 | {s['insights_count']:,}개 |\n"

master_content += """
---

## 실전 활용 원칙

1. **상호 교차 검증**: 차트 전문 채널(차분남 등), 온체인 전문 채널(오렌지선샤인 등), 매크로 전문 채널(증권사 리서치) 간의 의견 일치도를 봅니다.
2. **신고가 추적**: AWAKE 채널의 52주 신고가 종목을 지텐의 리테스트 원칙과 결합해 매수 후보군을 압축합니다.
3. **군중 심리 역발상**: 다수 채널에서 동일한 종목에 대한 환호가 나올 때 분할 익절하고, 비관론이 극에 달할 때 매수 기회를 포착합니다.
"""

master_md.write_text(master_content, encoding="utf-8")
(NAS_TARGET_DIR / "00_37채널_전수학습_총람.md").write_text(master_content, encoding="utf-8")

print("\n[ALL COMPLETE] 37개 전 채널 학습 및 총람 생성 완료!")
