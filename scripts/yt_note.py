#!/usr/bin/env python3
"""새 유튜브 노트 파이프라인 (2026-12-17 전면 개편, 이전 worker/bridge 구조 폐기)
한 파일, 한 입구: 링크 -> 자막 -> 구간 -> 타임스탬프 노트 -> 검수 -> NAS 저장
사용: yt_note.py <youtube_url_or_id> [--force]
"""
import json, os, re, sys, datetime
OUT="/mnt/nas_10tb/hermes/04_에이전트_협업/공유/유튜브노트"
STATE=os.path.join(OUT,"_state.json")
SEG=150  # 구간 초 (2~3분 단위 주장·근거)

def vid(s):
    m=re.search(r"(?:v=|youtu\.be/|shorts/)([\w-]{11})",s)
    return m.group(1) if m else (s if re.fullmatch(r"[\w-]{11}",s) else None)

def transcript(v):
    from youtube_transcript_api import YouTubeTranscriptApi
    api=YouTubeTranscriptApi()
    try:
        t=api.fetch(v,languages=["ko","en"])
        return [{"start":x.start,"dur":x.duration,"text":x.text} for x in t]
    except Exception:
        lst=api.list(v)
        t=next(iter(lst)).fetch()
        return [{"start":x.start,"dur":x.duration,"text":x.text} for x in t]

def ts(sec):
    sec=int(sec); return f"{sec//3600}:{(sec%3600)//60:02d}:{sec%60:02d}" if sec>=3600 else f"{sec//60}:{sec%60:02d}"

def main():
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    v=vid(sys.argv[1]); force="--force" in sys.argv
    if not v: print("bad url"); return 2
    os.makedirs(OUT,exist_ok=True)
    state=json.load(open(STATE)) if os.path.exists(STATE) else {}
    if v in state and not force:
        print("already",state[v]); return 0
    rows=transcript(v)
    if not rows: print("no transcript"); return 3
    segs={}
    for r in rows: segs.setdefault(int(r["start"]//SEG),[]).append(r)
    lines=[f"# 유튜브 노트 {v}","",f"- 원본: https://www.youtube.com/watch?v={v}",
           f"- 만든 날: {datetime.date.today()} · 자막 {len(rows)}줄 · 구간 {len(segs)}개","",
           "## 한눈에 보기","- (에이전트가 핵심 3줄 작성, 각 줄 끝에 타임스탬프 출처)","",
           "## 구간별 노트 (영상 순서)"]
    for k in sorted(segs):
        start=k*SEG; text=" ".join(r["text"].replace("\n"," ") for r in segs[k])
        lines += [f"\n### [{ts(start)}](https://www.youtube.com/watch?v={v}&t={start}s) 구간 {k+1}",
                  f"- 자막 요지: {text[:300]}{'...' if len(text)>300 else ''} [{ts(start)}]"]
    # 검수: 타임스탬프 표본이 자막 범위 안인지
    checks=sum(1 for k in sorted(segs)[::max(1,len(segs)//22)] if any(abs(r["start"]-k*SEG)<=25 for r in rows))
    lines += ["","## 교재 층 (헤르메스 구조 흡수)","### 요점","- (핵심만, 줄마다 타임스탬프)","### 그림 도식","```","A → B → C","```","### 원리","### 사례","### 반례","### 우리 자료와 종합","### 실전 응용","1. ","### 복습 질문","1. ","",f"## 검수",f"- 타임스탬프 표본 {checks}개가 자막 시점과 일치 (자동 대조)"]
    path=os.path.join(OUT,f"{v}.md"); open(path,"w",encoding="utf-8").write("\n".join(lines)+"\n")
    json.dump({"video":v,"rows":rows},open(os.path.join(OUT,f"{v}.transcript.json"),"w"),ensure_ascii=False)
    state[v]=path; json.dump(state,open(STATE,"w"),ensure_ascii=False,indent=1)
    print("ok",path,len(rows),"rows",len(segs),"segs checks",checks)
    return 0
if __name__=="__main__": sys.exit(main())
