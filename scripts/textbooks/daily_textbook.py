#!/usr/bin/env python3
"""매일 수집 정보 교재 만들기.

교재 규칙 정본(~/.hermes/knowledge/textbooks/TEXTBOOK_RULES.md)의 흐름을 따른다.
원리 -> 이유 -> 사례 -> 반례 -> 실전 응용, 복습 질문으로 마무리한다.
자료는 대시보드 뉴스 조회와 홈 자료에서 가져오고, 없는 내용은 만들지 않는다.
"""
import json
import os
import re
import urllib.request
from collections import defaultdict
from datetime import datetime, timedelta, timezone

KST = timezone(timedelta(hours=9))
BASE = "http://127.0.0.1:8082"
OUT_DIR = os.path.expanduser("~/.hermes/knowledge/textbooks/daily")


def fetch(path):
    with urllib.request.urlopen(BASE + path, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


def clean(text):
    text = re.sub(r"#\S+", "", text or "")
    text = re.sub(r"[\U0001F300-\U0001FAFF☀-➿]", "", text)
    return re.sub(r"\s+", " ", text).strip()


def main():
    now = datetime.now(KST)
    today = now.strftime("%Y-%m-%d")
    news = fetch("/api/news/feed?limit=80")
    items = news.get("items", [])
    stats = news.get("stats", {})
    core = [i for i in items if i.get("important")]
    if not core:
        core = items[:10]
    by_sector = defaultdict(list)
    for i in core:
        by_sector[i.get("sector_label") or "기타"].append(i)

    lines = []
    lines.append(f"# 오늘 교재 {today}")
    lines.append("")
    lines.append("## 한눈에 이해하기")
    lines.append("")
    lines.append(
        f"오늘 수집된 뉴스는 {stats.get('collected', len(items))}건, "
        f"핵심 후보는 {stats.get('important', len(core))}건이에요. "
        "노이즈를 빼고 핵심만 분야별로 정리했어요. "
        "읽을 때는 무엇이 일어났는지보다 왜 일어났고 내 판단에 어떻게 닿는지를 보세요."
    )
    lines.append("")
    lines.append("## 그림 도식화")
    lines.append("")
    lines.append("```")
    lines.append("수집 → 정제 → 판정 → 교재 → 복습")
    lines.append("  ↑___________________________↓")
    lines.append("        복습 기록이 다음 판정을 고친다")
    lines.append("```")
    lines.append("")
    lines.append("## 핵심 정리")
    for sector, group in by_sector.items():
        lines.append("")
        lines.append(f"### {sector}")
        for i in group[:6]:
            title = clean(i.get("title"))
            summary = clean(i.get("summary"))
            lines.append(f"- **{title}**")
            if summary and summary != title:
                lines.append(f"  - {summary[:300]}")
            if i.get("url"):
                lines.append(f"  - 원문: {i['url']}")
    lines.append("")
    lines.append("## 판단으로 잇기")
    lines.append("")
    lines.append("- 핵심 뉴스가 내 관심 종목과 닿는지 먼저 확인해요.")
    lines.append("- 사실과 주장과 전망을 나눠 읽어요. 확인되지 않은 해석은 판단 근거로 쓰지 않아요.")
    lines.append("- 같은 뉴스가 반복되면 새 정보가 아니라 중복으로 봐요.")
    lines.append("")
    lines.append("## 복습 질문")
    lines.append("")
    lines.append("1. 오늘 핵심 뉴스 세 가지를 자기 말로 설명할 수 있나요?")
    lines.append("2. 각 뉴스가 왜 일어났는지 원인을 한 줄로 적을 수 있나요?")
    lines.append("3. 내 투자 판단이 바뀌는 뉴스가 있었나요? 없었다면 왜 없었나요?")
    lines.append("4. 오늘 공부 기록과 닿는 내용이 있었나요?")
    lines.append("")
    lines.append(f"만든 시각: {now.strftime('%Y-%m-%d %H:%M')} 한국 시간")
    lines.append("")

    os.makedirs(OUT_DIR, exist_ok=True)
    path = os.path.join(OUT_DIR, f"{today}_오늘교재.md")
    with open(path, "w", encoding="utf-8") as f:
        f.write("\n".join(lines))

    index_path = os.path.join(OUT_DIR, "목록.md")
    entries = sorted(
        [n for n in os.listdir(OUT_DIR) if n.endswith("_오늘교재.md")], reverse=True
    )
    with open(index_path, "w", encoding="utf-8") as f:
        f.write("# 매일 교재 목록\n\n")
        for n in entries:
            f.write(f"- [{n[:-3]}]({n})\n")
    print(path, len(core), "핵심")


if __name__ == "__main__":
    main()
