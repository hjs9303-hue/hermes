#!/usr/bin/env python3
"""출퇴근 3분 오디오 브리핑: RSS 수집함 핵심 3~5건을 대본+MP3로 만든다 (0토큰)."""
import argparse, json, pathlib, datetime, asyncio, re
HOME=pathlib.Path.home()
INBOX=HOME/".hermes/state/rss_knowledge_inbox.jsonl"
OUT=HOME/".hermes/state/briefings"
CAT={"youtube":"유튜브","ai":"인공지능","invest":"투자","bugyogong":"부산교통공사"}
def load(limit):
    rows=[]
    try:
        _lines=INBOX.read_text(encoding="utf-8",errors="ignore").splitlines() if INBOX.is_file() else []
    except OSError:
        _lines=[]  # 261220-1387: 수집함을 못 읽으면 빈 수집으로 보고 기존 브리핑을 지킨다
    if True:
        for line in _lines:
            try: rows.append(json.loads(line))
            except Exception: pass
    seen=set(); picked=[]; per={}
    for r in reversed(rows):
        if not isinstance(r,dict): continue
        if not isinstance(r.get("title",""),str): continue
        t=re.sub(r"\s+"," ",r.get("title","")).strip()
        if not t or t.lower() in seen: continue
        c=r.get("category","")
        if not isinstance(c,str): continue
        if per.get(c,0)>=2: continue
        seen.add(t.lower()); per[c]=per.get(c,0)+1
        _url=r.get("url","")
        picked.append({"category":c,"title":t[:120],"url":_url if isinstance(_url,str) else ""})  # 261220-1387
        if len(picked)>=limit: break
    return picked
def script(items):
    today=datetime.date.today().strftime("%m월 %d일")
    lines=[f"{today} 출퇴근 브리핑입니다. 핵심 {len(items)}건만 짧게 전해 드립니다."]
    for i,it in enumerate(items,1):
        # 261220-1265: 모르는·빈 분류 내부표기를 음성대본에 그대로 읽지 않는다
        label=CAT.get(it.get("category"),"주요")
        lines.append(f"{i}번, {label} 소식입니다. {it['title']}")
    lines.append("자세한 내용은 원문 링크에서 확인해 주세요. 오늘도 안전 운행하세요.")
    return " ".join(lines)
def tts(text,path):
    try:
        import edge_tts
        asyncio.run(edge_tts.Communicate(text,"ko-KR-SunHiNeural",rate="+5%").save(str(path)))
        if path.exists() and path.stat().st_size>0: return "edge"
    except Exception:
        pass
    from gtts import gTTS
    gTTS(text,lang="ko").save(str(path)); return "gtts"
def main():
    ap=argparse.ArgumentParser(); ap.add_argument("--limit",type=int,default=5); ap.add_argument("--text",default="")
    a=ap.parse_args()
    # 261220-1265: 공백뿐인 대본으로 기존 브리핑을 덮지 않는다
    if a.text and not a.text.strip():
        print(json.dumps({"ok":False,"why":"대본이 비어 기존 브리핑을 지키고 멈춰요"},ensure_ascii=False)); return 1
    OUT.mkdir(parents=True,exist_ok=True)
    items=load(max(1,min(a.limit,5))) if not a.text else []
    # 261220-938: 빈 수집은 같은 날 좋은 브리핑을 덮지 않는다
    if not a.text and not items:
        print(json.dumps({"ok":False,"why":"수집된 소식이 비어 기존 브리핑을 지키고 멈춰요","items":0},ensure_ascii=False))
        return 1
    text=a.text or script(items)
    stamp=datetime.date.today().strftime("%Y%m%d")
    mp3=OUT/f"briefing_{stamp}.mp3"; txt=OUT/f"briefing_{stamp}.txt"; meta=OUT/f"briefing_{stamp}.json"
    # 261220-938: 음성이 성공한 뒤에만 세 파일을 임시파일에서 교체한다
    tmp_mp3=OUT/f"briefing_{stamp}.mp3.tmp"
    try:
        engine=tts(text,tmp_mp3)
        size=tmp_mp3.stat().st_size if tmp_mp3.exists() else 0
        if size<=0:
            raise RuntimeError("음성 파일이 비어 있어요")
    except Exception as e:
        try: tmp_mp3.unlink()
        except OSError: pass
        print(json.dumps({"ok":False,"why":"음성 생성 실패로 기존 브리핑을 지켰어요","error":type(e).__name__},ensure_ascii=False))
        return 1
    tmp_txt=OUT/f"briefing_{stamp}.txt.tmp"; tmp_meta=OUT/f"briefing_{stamp}.json.tmp"
    tmp_txt.write_text(text+"\n",encoding="utf-8")
    tmp_meta.write_text(json.dumps({"date":stamp,"items":items,"script":text,"mp3":str(mp3),"bytes":size,"engine":engine},ensure_ascii=False,indent=1),encoding="utf-8")
    tmp_mp3.replace(mp3); tmp_txt.replace(txt); tmp_meta.replace(meta)
    print(json.dumps({"ok":True,"items":len(items),"bytes":size,"mp3":str(mp3),"script_chars":len(text)},ensure_ascii=False))
    return 0
if __name__=="__main__":
    raise SystemExit(main())
