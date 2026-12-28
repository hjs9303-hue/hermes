#!/usr/bin/env python3
# 무토큰 작업팩 부착기: 대기 티켓에 유형별 작업팩을 자동으로 붙인다 (LLM 없음)
import sys
if len(sys.argv)>1 and sys.argv[1] not in ("--report","-h","--help"):
    print("사용법: workpack_attach.py [--report]"); sys.exit(2)
if len(sys.argv)>1 and sys.argv[1] in ("-h","--help"):
    print("사용법: workpack_attach.py [--report]  대기 티켓에 작업팩 자동 부착 / 측정 보고"); sys.exit(0)
import os,re,json,time,collections
from pathlib import Path
try:
    from compound_pattern_reuse import find_similar_success
except Exception:
    find_similar_success=lambda **kw: ''
SHARE="/mnt/nas_10tb/hermes/04_에이전트_협업/공유"
WAIT=os.path.join(SHARE,"백로그_큐","대기")
PACKDIR=os.path.join(SHARE,"작업팩")
METRICS=os.path.join(PACKDIR,"측정.jsonl")
MARK="<!-- workpack:v1 -->"
RULES=[
("01_도움말_인자방어",["도움말","오타 인자","모르는 인자","--help","인자에도","인자 방어"]),
("02_실패숨기기_빈값덮기방어",["성공 위장","성공으로","빈값","빈 값","덮기","덮어쓰기","실패해도","숨기기","방어","깨진","없음깨짐","음수"]),
("04_검수패턴_영향도",["검수 패턴","검수패턴","영향도","오탐","키워드"]),
("06_화면UI",["스크롤","팝업","버튼","화면","탭","UX","디자인","가로스크롤"]),
("05_모듈조각_조립",["모듈","조립","조각","resplit","동기화 모듈"]),
("07_데이터_수집차트",["차트","가격","수집","시계열","oEmbed","가사","플레이리스트"]),
("03_큐_감시자_배정",["큐병목","감시자","watch","감독관","배정","타이머","휴먼","queue","BOARD","선점","반납"]),
("08_문서_색인정리",["문서","색인","조사지도","정리","대화록","이름 잔재","옛이름"]),
]
SENSITIVE=["비밀번호","키 발급","구매","secret","credential","자격증명"]
def classify(name,head):
    for pack,ks in RULES:
        if any(k in name for k in ks): return pack
    t=head[:1500]
    for pack,ks in RULES:
        if any(k in t for k in ks): return pack
    return "09_큰구조_쪼개기"
TARGETS_STRICT_ENV="WORKPACK_TARGETS_STRICT_V1"
_NON_FILE_TARGETS={"none","null","-","없음","미정","미확인","해당없음","n/a","na","auto","files_auto","files-auto"}
def _targets_strict_enabled():
    return str(os.environ.get(TARGETS_STRICT_ENV,"1")).strip().lower() not in ("0","false","off","no")
def _frontmatter_text(text):
    """앞에 붙은 --- 프론트매터 블록(연속 2개까지)을 합쳐 반환."""
    blocks=[]; pos=0
    for _ in range(3):
        if text[pos:pos+3]!="---": break
        nl=text.find("\n",pos)
        if nl<0: break
        rest=text[nl+1:]
        cands=[(i,s) for i,s in ((rest.find("\n---"),4),(rest.find("---\n"),3)) if i>=0]
        if not cands: break
        cut,step=min(cands)
        body=rest[:cut]
        lines=[ln for ln in body.splitlines() if ln.strip()]
        if not lines or sum(1 for ln in lines if re.match(r"^[A-Za-z가-힣_][A-Za-z0-9가-힣_]*:\s",ln))<max(1,len(lines)//2):
            break
        blocks.append(body); pos=nl+1+cut+step
        if text[pos:pos+1]=="\n": pos+=1
    return "\n".join(blocks)
def _split_file_field(raw):
    out=[]; s=str(raw or "").strip().strip('"').strip("'")
    if not s: return out
    for part in s.replace(";",",").replace("|",",").split(","):
        x=part.strip().strip('"').strip("'")
        toks=x.split()
        if len(toks)>1 and all(("/" in tok or "." in tok) for tok in toks):
            for tok in toks:
                tok=tok.strip('"').strip("'")
                if tok and tok not in out: out.append(tok)
            continue
        if x and x not in out: out.append(x)
    return out
def declared_targets(head):
    """티켓 머리말(files:/target_file:/target:)에 명시된 대상 파일만 — 본문 산문 스캔 안 함."""
    hdr=_frontmatter_text(str(head or ""))
    if not hdr: return []
    out=[]
    for key in ("files","target_file","target"):
        for m in re.finditer(r"(?m)^[ \t]*%s[ \t]*:[ \t]*(.+?)[ \t]*$" % re.escape(key), hdr):
            for s in _split_file_field(m.group(1)):
                s=str(s).strip().strip("`\"'")
                if not s or s.lower() in _NON_FILE_TARGETS or s.startswith(("http://","https://")):
                    continue
                if s not in out: out.append(s)
    return out
def targets(head):
    if _targets_strict_enabled():
        declared=declared_targets(head)
        if declared:
            return declared[:5]
    found=re.findall(r"`([^`\n]{3,90}\.(?:py|md|html|css|js|json|sh))`",head)
    found+=re.findall(r"(?<![\w/])((?:~/|\.hermes/|공유/|백로그_큐/)[\w가-힣./-]{3,80})",head)
    out=[]
    for f in found:
        if f not in out: out.append(f)
    return out[:5]
def verify(head):
    for line in head.splitlines():
        if "verify_cmd" in line or "검증 명령" in line:
            return line.strip()[:160]
    return "작업팩 검증 항목대로 합성 3건만"
def completed_reference_index(done_dir):
    """Index verified completions by their declared, exact target path."""
    result = {}
    verified = {"pass", "passed", "ok", "통과", "success"}
    try:
        files = sorted(done_dir.glob("*.md"))
        for path in files:
            if path.is_symlink():
                continue
            try:
                text = path.read_text(encoding="utf-8", errors="replace")
                if not text.startswith("---\n"):
                    continue
                parts = text.split("---", 2)
                if len(parts) < 3:
                    continue
                fields = {}
                for line in parts[1].splitlines():
                    key, sep, value = line.partition(":")
                    if sep:
                        fields[key.strip()] = value.strip().strip('\"\'')
                target = fields.get("target_file", "")
                status = (fields.get("verify_status") or fields.get("verify_result") or "").lower()
                if target and status in verified and fields.get("fake_completion", "").lower() not in {"true", "1", "yes"}:
                    result.setdefault(target, []).append(path)
            except OSError:
                continue
    except OSError:
        return {}
    return result

def completed_reference(text, index):
    if not text.startswith("---\n"):
        return None
    parts = text.split("---", 2)
    if len(parts) < 3:
        return None
    match = re.search(r"(?m)^target_file:\s*([^\n]+)", parts[1])
    if not match:
        return None
    target = match.group(1).strip().strip('\"\'')
    matches = index.get(target, [])
    if len(matches) != 1:
        return None
    return matches[0]

if len(sys.argv)>1 and sys.argv[1]=="--report":
    rows=[]
    if os.path.exists(METRICS):
        for l in open(METRICS,encoding="utf-8"):
            try: rows.append(json.loads(l))
            except Exception: pass
    if not rows: print("측정 없음"); sys.exit(0)
    full=sum(r["full_chars"] for r in rows); read=sum(r["read_est_chars"] for r in rows)
    print(f"작업팩 붙은 티켓 {len(rows)}건, 유형 {dict(collections.Counter(r['pack'] for r in rows))}")
    print(f"읽는 양 평균 {full//len(rows)}자 -> {read//len(rows)}자, 감소 {round(100*(1-read/full))}%")
    if os.getenv("WORKPACK_REUSE_METRICS_V1", "1") != "0":
        measured = [r for r in rows if isinstance(r.get("reuse_reference_attached"), bool)]
        attached = sum(r["reuse_reference_attached"] for r in measured)
        print(f"완료 이력 참조 제시 {attached}/{len(measured)}건 (실제 사용 여부 별도)")
    sys.exit(0)
lock=os.path.join(PACKDIR,".attach.lock")
try:
    fd=os.open(lock,os.O_CREAT|os.O_EXCL|os.O_WRONLY); os.close(fd)
except FileExistsError:
    print("already running"); sys.exit(0)
try:
    attached=skipped=already=0; by=collections.Counter()
    reuse_index = {}
    if os.getenv("WORKPACK_EXACT_REUSE_V1", "1") != "0":
        reuse_index = completed_reference_index(Path(SHARE) / "백로그_큐" / "완료")

    paths=[os.path.join(WAIT,f) for f in sorted(os.listdir(WAIT)) if f.endswith(".md")]
    prog=os.path.join(SHARE,"백로그_큐","진행중")
    if os.path.isdir(prog):
        for d in sorted(os.listdir(prog)):
            dp=os.path.join(prog,d)
            if os.path.isdir(dp):
                paths += [os.path.join(dp,f) for f in sorted(os.listdir(dp)) if f.endswith(".md")]
    for p in paths:
        f=os.path.basename(p)
        try: text=open(p,encoding="utf-8",errors="ignore").read()
        except: continue
        if MARK in text: already+=1; continue
        if any(k in f for k in SENSITIVE): skipped+=1; continue
        pack=classify(f,text)
        tg=targets(text)
        section=(f"\n\n{MARK}\n## 작업팩\n"
          f"- 유형: `공유/작업팩/{pack}.md` (이 팩과 머리말·끝 요약만 읽는다)\n"
          f"- 대상 파일: {', '.join(tg) if tg else '티켓 머리말에서 하나만 지정'}\n"
          f"- 선작업: 조사지도 경량 색인에서 키워드만 확인, 탐색·목록은 스크립트\n"
          f"- 수정 조각: 팩의 수정 조각만, 같은 파일 한 명\n"
          f"- 검증: {verify(text)}\n"
          f"- 완료 기준: 팩 기준 + 읽은 양·걸린 시간 한 줄 기록\n")
        reference = completed_reference(text, reuse_index)
        if reference is not None:
            section += f"- 참고 완료 기록: 백로그_큐/완료/{reference.name} (관련 대상 이력, 적용 전 검증)\n"
            if os.getenv("WORKPACK_REUSE_METRICS_V1", "1") != "0":
                section += "- 완료 기록에 이력 사용 여부(예/아니오)와 실제 작업시간(분)을 남김\n"
        with open(p,"a",encoding="utf-8") as fh: fh.write(section)
        full=len(text); read_est=min(full,2050)+len(section)
        with open(METRICS,"a",encoding="utf-8") as fh:
            metric = {"ts":int(time.time()),"ticket":f[:60],"pack":pack,"full_chars":full,"pack_chars":len(section),"read_est_chars":read_est}
            if os.getenv("WORKPACK_REUSE_METRICS_V1", "1") != "0":
                metric["reuse_reference_attached"] = reference is not None
            fh.write(json.dumps(metric,ensure_ascii=False)+"\n")
        attached+=1; by[pack]+=1
    print(json.dumps({"attached":attached,"already":already,"skipped_sensitive":skipped,"by_pack":dict(by)},ensure_ascii=False))
finally:
    try: os.remove(lock)
    except Exception: pass
