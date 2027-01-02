#!/usr/bin/env python3
"""감독관 3개 줄 동적 배치: 대기 티켓을 줄(1/2/3)과 나이 순으로 정렬해
빈 담당자에게 동적으로 배치 계획을 만든다. factory_supervisor.py 본체에 합치기 전 단계.
- 같은 앱 진행중이면 그 앱 티켓은 건너뛴다(한 파일 한 명)
- 부하 10 초과면 무거운 신규 배치 중단, 1순위만 배치
- 결과는 공유/lane_plan.json 에 기록"""
import glob, json, os, re, sys, time  # 261224 GATEFIX: 누락 import sys
try:
    from dynamic_load_limit import get_load_limit as _dyn_load_limit
except Exception:
    _dyn_load_limit = lambda b=15.0: b

Q="/home/fred9303/.hermes/local_queue/백로그_큐"
APPS={"뮤직":["뮤직","MuseWave","music"],"교번":["교번","shift"],"공부":["공부","study"],"투자":["투자","무한","VR"],"대시보드":["대시보드","협업관제","collab"]}

# 270101 WIRE-QUOTA-ASSIGN: 배정 직전 router_core 한도 원장(quota_ledger_latest.json)의 5h/7d ≥95% 계정(워커 이름)을
#   quota_pick_account() 후보로 읽어 빈 담당자·확정 배정에서 뺀다. 원장 없음·오류면 빈 집합(fail-open → 기존 동작 그대로).
_SUP_QUOTA_EXH = None

def _sup_quota_exhausted():
    global _SUP_QUOTA_EXH
    if _SUP_QUOTA_EXH is not None:
        return _SUP_QUOTA_EXH
    _SUP_QUOTA_EXH = set()
    try:
        # 270102-QUOTA-06: 배정 판정 전에 codex 한도를 rollout 실측으로 다시 잰다
        # (옛 리셋 경과를 잔여 100%로 오판해 소진 직전 계정에 배정하는 것 방지, fail-open).
        try:
            import codex_guard_wrapper as _cgw
            _cgw.quota_refresh_codex()
        except Exception:
            pass
        import router_core as _rc
        for _prov in ("codex", "gemini"):
            _r = _rc.quota_pick_account(_prov)
            for _c in (_r.get("candidates") or []):
                if _c.get("exhausted") is True and _c.get("account"):
                    _SUP_QUOTA_EXH.add(str(_c.get("account")))
                    # 270101 WIRE-QUOTA-ALIAS: 후보 account 는 원장 계정명(gemini_pro·gemini_2) —
                    #   워커명(gemini_auto·gemini_auto_2) 별칭도 같은 집합에 넣어 이름 불일치를 닫는다.
                    try:
                        for _w in _rc.quota_worker_aliases(_c.get("account")):
                            _SUP_QUOTA_EXH.add(str(_w))
                    except Exception:
                        pass
    except Exception:
        pass
    return _SUP_QUOTA_EXH

def _r005_fix_text(txt, tid="", title="", assume_nonwrite=True):
    """261231 R005_DIRECT_UNIFY_V1(기본 ON · =0 롤백): 승격 티켓도 공용 R005 보완(qb_add)을 거친다."""
    try:
        _d = os.path.dirname(os.path.abspath(__file__))
        if _d not in sys.path:
            sys.path.insert(0, _d)
        from qb_modules import qb_add as _r5
        return _r5.r005_fix_text(txt, tid, title, assume_nonwrite=assume_nonwrite)
    except Exception:
        return txt

# 270102-112 MP-B (항목 19·25·35·38·40·41·55, supervisor_lanes 몫): 기본 OFF, MP_B_LANES_V1=1 로 켜고 =0/미설정 롤백.
def _mp_b_enabled():
    return os.environ.get("MP_B_LANES_V1", "0").strip() == "1"

def _mp_b_batch_size(load):
    """25 부하별 소배치: 부하가 높을수록 한 바퀴 신규 배치를 줄인다."""
    try:
        x = float(load)
    except (TypeError, ValueError):
        x = 0.0
    return 2 if x >= 22 else (4 if x >= 15 else (8 if x >= 10 else 16))

def _mp_b_select(candidates, load=0.0, active_write_files=()):
    """순수 판정: 19 클라우드 독립(로컬 소배치 제외)·35 읽기 병렬(읽기 다수+쓰기 1)
    ·38 무관 선행은 prereq_blocked=False 면 통과·40 부모별 하위 슬롯 합산 4
    ·41 동일 계정 중첩 1·55 독립 파일 우선. 반환 (선택, [(id, 사유)])."""
    batch = _mp_b_batch_size(load)
    write_files = set(active_write_files or ())
    parent_counts, account_nested = {}, {}
    selected, skipped, local_count = [], [], 0
    _freq = {}
    for _c in candidates or ():
        for _f in set(_c.get("files") or ()):
            _freq[_f] = _freq.get(_f, 0) + 1
    def _key(c):
        files = set(c.get("files") or ())
        independent = all(_freq.get(f, 0) <= 1 for f in files) and not (files & write_files)
        return (0 if independent else 1, c.get("prio", 2), -(c.get("age_min") or 0))
    for c in sorted(candidates or (), key=_key):
        cid, files = c.get("id"), set(c.get("files") or ())
        parent, account = c.get("parent"), c.get("account")
        if c.get("prereq_blocked"):
            skipped.append((cid, "선행 차단")); continue
        if parent and parent_counts.get(parent, 0) >= 4:
            skipped.append((cid, "하위 슬롯 상한 4")); continue
        if c.get("nested") and account and account_nested.get(account, 0) >= 1:
            skipped.append((cid, "동일 계정 중첩 상한 1")); continue
        if not c.get("readonly") and files & write_files:
            skipped.append((cid, "쓰기 파일 충돌")); continue
        if c.get("resource") != "cloud" and local_count >= batch:
            skipped.append((cid, "부하별 소배치 상한")); continue
        selected.append(c)
        if c.get("resource") != "cloud":
            local_count += 1
        if parent:
            parent_counts[parent] = parent_counts.get(parent, 0) + 1
        if c.get("nested") and account:
            account_nested[account] = account_nested.get(account, 0) + 1
        if not c.get("readonly"):
            write_files |= files
    return selected, skipped

def app_of(name):
    for a,ks in APPS.items():
        if any(k in name for k in ks): return a
    return None
def prio_of(p):
    t=open(p,encoding="utf-8",errors="replace").read(2000)
    m=re.search(r'^prio:\s*"?(\d)"?',t,re.M)
    return int(m.group(1)) if m else 2
# 유입 상한: 대기가 20건 미만이면 보류에서 순번대로 승격한다(한 번에 최대 3건, 홍수 방지).
# 결정 대기·시험 후·선행 대기·격리·투자 프로젝트는 승격하지 않는다.
_PROP_DONE_MARKS = ("이 제안은 처리되었습니다", "다시 승인 대상으로 올라오지 않습니다")
_DONE_PROP_REFS = None
def _proposal_number_of(p, text=""):
    """제안 문서번호: 본문 '제안 번호: N' 우선, 없으면 제안함/_문서번호.json 매핑. (261230 mega_s1 #4)"""
    try:
        m = re.search(r"제안\s*번호\s*[:：]\s*(\d+)", (text or "")[:4000])
        if m:
            return m.group(1)
    except Exception:
        pass
    try:
        d = json.load(open(Q + "/제안함/_문서번호.json", encoding="utf-8"))
        n = d.get(os.path.basename(p))
        return str(n) if n else ""
    except Exception:
        return ""

def _done_proposal_refs():
    """완료 티켓 머리말 source 가 '제안 N' 을 가리키면 N→티켓 파일명. (제안 964 ↔ 완료 595 같은 중복 승격 대조)"""
    global _DONE_PROP_REFS
    if _DONE_PROP_REFS is not None:
        return _DONE_PROP_REFS
    refs = {}
    try:
        for fp in glob.glob(Q + "/완료/**/*.md", recursive=True):
            if ".bak" in os.path.basename(fp):
                continue
            try:
                head = open(fp, encoding="utf-8", errors="ignore").read(4000)
            except OSError:
                continue
            for ln in head.splitlines():
                if re.match(r"^(source|origin|source_ref)\s*[:：]", ln):
                    for m in re.finditer(r"제안\s*(?:번호)?\s*[:：]?\s*(\d+)", ln):
                        refs.setdefault(m.group(1), os.path.basename(fp))
                    break
    except Exception as _io_exc:
        print(f"[io_warn] _done_proposal_refs: {_io_exc}", file=sys.stderr)
    _DONE_PROP_REFS = refs
    return refs


def _proposal_processed(text):
    """261223-18: 이미 처리(완료·취소)된 제안은 '승인' 글자·경과시간만으로 다시 승격하지 않는다.
    proposal_feedback.py 가 결과를 붙인 제안(## ✅ 결과 절 또는 처리 안내 문구)을 걸러 낸다."""
    if any(m in text for m in _PROP_DONE_MARKS):
        return True
    if re.search(r'(?m)^##\s*✅\s*결과', text):
        return True
    return False

promoted=[]
_waiting_now=glob.glob(Q+"/대기/*.md")
# 제안함 자동 승격: 승인 표시가 있거나 1시간 넘은 제안은 대기로 올린다(한 번에 최대 3건)
if len(_waiting_now)<25:
    for p in sorted(glob.glob(Q+"/제안함/*.md"),key=os.path.getmtime):
        if len(promoted)>=3: break
        t=open(p,encoding="utf-8",errors="replace").read(3000)
        if _proposal_processed(open(p,encoding="utf-8",errors="replace").read()): continue
        # 261230 mega_s1 #4: 제안 번호로 이미 완료된 티켓이 있으면 다시 승격하지 않는다(우회 중복 승격 차단).
        #   롤백(1초): PROMOTE_DONE_CROSSCHECK_V1=0 → 종전처럼 대조 없이 승격.
        if os.environ.get("PROMOTE_DONE_CROSSCHECK_V1", "1").strip() != "0":
            _pnum = _proposal_number_of(p, t)
            if _pnum and _done_proposal_refs().get(_pnum):
                continue
        if "결정" in t and "승인" not in t: continue
        if "승인" not in t and time.time()-os.path.getmtime(p)<3600: continue
        # 겹치는 제안은 새 티켓으로 올리지 않고 기존 대기 티켓에 통합한다
        _words={w for w in re.split(r'[_\s\-]+',os.path.basename(p)) if len(w)>=3}
        _best=None; _best_score=0
        for _wp in glob.glob(Q+"/대기/*.md")+glob.glob(Q+"/진행중/**/*.md",recursive=True):
            _ww={w for w in re.split(r'[_\s\-]+',os.path.basename(_wp)) if len(w)>=3}
            _score=len(_words&_ww)
            if _score>_best_score: _best_score=_score; _best=_wp
        full=open(p,encoding="utf-8",errors="replace").read()
        if _best and _best_score>=3:
            with open(_best,"a",encoding="utf-8") as _f:
                _f.write(f"\n\n## 겹치는 제안 통합 ({time.strftime('%F %T')}) {os.path.basename(p)}\n"+full[:2000]+"\n")
            os.remove(p); promoted.append("통합:"+os.path.basename(p)+"->"+os.path.basename(_best)); continue
        dst=os.path.join(Q,"대기",os.path.basename(p))
        if not os.path.exists(dst):
            full+=f"\n\n## 제안함 자동 승격 ({time.strftime('%F %T')})\n- 자동 루프가 대기로 올렸다.\n"
            # 261229 canon355_s2: queue_board add 서명(intake_sig) 없이 직접 대기로 옮기면 INTAKE_GUARD 가 입구우회로 격리한다 → 승격 출처 서명을 머리말에 남긴다(롤백 PROMOTE_SIG_V1=0)
            if os.environ.get("PROMOTE_SIG_V1","1").strip() != "0" and "intake_sig:" not in full[:3000]:
                _sigline='intake_sig: "proposal_auto_promote_v1"\n'
                full=(full.replace("---\n","---\n"+_sigline,1) if full.startswith("---\n")
                      else "---\n"+_sigline+"---\n\n"+full)
            full=_r005_fix_text(full, os.path.splitext(os.path.basename(p))[0])
            open(dst,"w",encoding="utf-8").write(full); os.remove(p); promoted.append(os.path.basename(p))
    _waiting_now=glob.glob(Q+"/대기/*.md")
if len(_waiting_now)<25:
    _today=time.strftime("%F")
    _cands=[]
    for p in glob.glob(Q+"/보류/**/*.md", recursive=True):
        name=os.path.basename(p)
        if name.startswith("."): continue  # 261219-477: 숨김 임시 파일(.t_*.md)은 티켓이 아니다
        if any(k in name for k in ("261217-PJ","261217-MH","261217-AX","261217-IB","261217-DSA")): continue
        t=open(p,encoding="utf-8",errors="replace").read(3000)
        if "wait_human" in t: continue
        m=re.search(r'resume_after:\s*"?([\d-]+)',t)
        if m and m.group(1)>_today: continue
        mb=re.search(r'blocked_reason:\s*"?([^"\n]+)',t)
        if mb and any(k in mb.group(1) for k in ("선행","결정","시험","격리","금지","실패")): continue
        _cands.append(p)
    _cands.sort(key=lambda p:(prio_of(p),os.path.getmtime(p)))
    for p in _cands[:min(5,25-len(_waiting_now))]:
        t=open(p,encoding="utf-8",errors="replace").read()
        t=re.sub(r'^ready:.*$','ready: true',t,count=1,flags=re.M) if re.search(r'^ready:',t,re.M) else re.sub(r'^(---\n)',r'\1ready: true\n',t,count=1)
        # 2026-12-17 공장점검: 승격했으면 보류 흔적도 지운다. 남기면 _claim_gate_block 이
        # 선점을 막아 '대기 폴더에 있는데 아무도 못 집는' 티켓이 된다.
        for _k in ('blocked_reason','decision_owner','hold_reason','gate_reason'):
            t=re.sub(r'(?m)^%s:.*$' % _k, '%s: ""' % _k, t, count=1)
        t+=f"\n\n## 유입 상한 승격 ({time.strftime('%F %T')})\n- 대기가 20건 미만이라 보류에서 순번대로 승격했다.\n"
        dst=os.path.join(Q,"대기",os.path.basename(p))
        if not os.path.exists(dst):
            t=_r005_fix_text(t, os.path.splitext(os.path.basename(p))[0])
            open(dst,"w",encoding="utf-8").write(t); os.remove(p); promoted.append(os.path.basename(p))
try:
    import load_gate as _lg_sl
    load = float(_lg_sl.check(persist=False).get("load1") or 0.0)  # 261227 load_gate 정본
except Exception:
    load = 0.0
try:  # 261225 LEGACY-RELIC: 부하 임계값 정본(load5)
    import load_thresholds as _LT_RELIC
except Exception:
    class _LT_RELIC:
        LANE_FULL_MAX, LANE_HALF_MAX = 22.0, 28.0
_WIP_CANARY_ON = False  # RETIRED_OFF_261230: WIP_CANARY_6_V1 은퇴(allowed_wip와 겹치는 옛 상한 카나리아 — 영구 OFF)
def _apply_canary_cap(cap):
    """261229-280 WIP 카나리: WIP_CANARY_6_V1=1 이면 신규 착수 상한을 6으로 조인다(기본 0=종전 동작)."""
    if _WIP_CANARY_ON:
        return min(cap, 6) if cap > 0 else 0
    return cap
cap=_apply_canary_cap(16 if load<_LT_RELIC.LANE_FULL_MAX else (8 if load<=_LT_RELIC.LANE_HALF_MAX else 0))
prog=glob.glob(Q+"/진행중/**/*.md",recursive=True)
busy_apps={app_of(os.path.basename(p)) for p in prog}-{None}
holders={os.path.basename(os.path.dirname(p)) for p in prog}


_CLOSED_IDS_CACHE = None
def _closed_ids():
    """완료/·취소/ 에 있는 티켓 번호(대문자) 집합. 261219-Q12: 닫힌 번호 재배정 차단."""
    global _CLOSED_IDS_CACHE
    if _CLOSED_IDS_CACHE is not None:
        return _CLOSED_IDS_CACHE
    ids = set()
    for sub in ("완료", "취소"):
        for f in glob.glob(Q + "/" + sub + "/**/*.md", recursive=True):
            n = os.path.basename(f)
            if ".bak" in n or n.startswith("."):
                continue
            m = re.match(r"^(?:auto_)?([0-9]{6}-[0-9A-Za-z]+(?:_[0-9A-Za-z]+)?)_", n)
            if m:
                ids.add(m.group(1).upper())
                continue
            try:
                head = open(f, encoding="utf-8", errors="replace").read(600)
                mm = re.search(r'(?m)^id:\s*"?([^"\n]+)"?', head)
                if mm:
                    ids.add(mm.group(1).strip().upper())
            except OSError as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
    _CLOSED_IDS_CACHE = ids
    return ids

import datetime as _dt

def _resume_future(head):
    """resume_after 가 아직 안 지났는가 — 날짜뿐 아니라 시각까지 본다(261221 keyring_3)."""
    m = re.search(r'^resume_after:\s*"?([0-9]{4}-[0-9]{2}-[0-9]{2}(?:[ T][0-9]{2}:[0-9]{2}(?::[0-9]{2})?)?)', head, re.M)
    if not m:
        return False
    s = m.group(1).replace("T", " ")
    d = None
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            d = _dt.datetime.strptime(s, fmt); break
        except ValueError:
            continue
    return bool(d and d > _dt.datetime.now())

_DONE_IDS_CACHE = None
def _done_ids_big():
    """완료 티켓 id 집합(대문자). queue_board 장부 우선, 실패 시 완료/ 스캔."""
    global _DONE_IDS_CACHE
    if _DONE_IDS_CACHE is not None:
        return _DONE_IDS_CACHE
    ids = None
    try:
        import sys as _sys
        _sd = os.path.expanduser("~/.hermes/scripts")
        if _sd not in _sys.path:
            _sys.path.insert(0, _sd)
        import queue_board as _qb
        _ids = _qb._ledger_ids("완료")
        if _ids is not None:
            ids = {str(i).strip().upper() for i in _ids if i}
    except Exception:
        ids = None
    if ids is None:
        ids = set()
        for f in glob.glob(Q + "/완료/**/*.md", recursive=True):
            n = os.path.basename(f)
            if ".bak" in n or n.startswith("."):
                continue
            m = re.match(r"^(?:auto_)?([0-9]{6}-[0-9A-Za-z]+(?:_[0-9A-Za-z]+)?)_", n)
            if m:
                ids.add(m.group(1).upper()); continue
            try:
                head = open(f, encoding="utf-8", errors="replace").read(600)
                mm = re.search(r'(?m)^id:\s*"?([^"\n]+)"?', head)
                if mm:
                    ids.add(mm.group(1).strip().upper())
            except OSError as _io_exc:
                print(f"[io_warn] {_io_exc}", file=sys.stderr)
    # 2026-12-25 keyring_4: 아카이브로 내려간 티켓도 완료로 센다(선행 미완료 오판 방지)
    for _an in ("아카이브_통합됨", "_archive_261225_cleanup", "_archive_dup_261225", "_archive_stale_261225", "아카이브", "아카이브_보류정리", "완료_아카이브", "_아카이브"):
        for _f in glob.glob(Q + "/" + _an + "/**/*.md", recursive=True):
            _n = os.path.basename(_f)
            if ".bak" in _n or _n.startswith("."):
                continue
            _m = re.match(r"^(?:auto_)?([0-9]{6}-[0-9A-Za-z]+(?:_[0-9A-Za-z]+)?)_", _n)
            if _m:
                ids.add(_m.group(1).upper()); continue
            try:
                _head = open(_f, encoding="utf-8", errors="replace").read(600)
                _mm = re.search(r'(?m)^id:\s*"?([^"\n]+)"?', _head)
                if _mm:
                    ids.add(_mm.group(1).strip().upper())
            except OSError as _io_exc:
                print(f"[io_warn] _done_ids: {_io_exc}", file=sys.stderr)
    _DONE_IDS_CACHE = ids
    return ids

def _declared_files(p):
    """이 티켓이 잠그는 파일 이름 집합(소문자 basename). readonly/선작업은 잠그지 않는다."""
    try:
        t = open(p, encoding="utf-8", errors="replace").read(16000)
    except OSError:
        return set()
    head = t[:2000]
    if re.search(r'(?mi)^(readonly|prework):\s*"?(1|true|yes)', head):
        return set()
    if re.search(r'(?mi)^lane:\s*"?(prework|readonly)', head):
        return set()
    out = set()
    for k in ("files", "target", "target_file"):
        m = re.search(r'(?m)^%s:\s*(.+)$' % k, head)
        if not m:
            continue
        raw = m.group(1).strip().strip('"\'')
        for f in re.split(r"[,|]", raw):
            f = f.strip().strip('"\'')
            if f:
                out.add(f.replace("\\", "/").rsplit("/", 1)[-1].lower())
    if not out:
        cut = t.find("## 진행 기록")
        before_log = t[:cut] if cut >= 0 else t
        wp_idx = t.find("## 작업팩")
        wp_text = ""
        if wp_idx >= 0:
            wp_rest = t[wp_idx:]
            next_h = re.search(r"\n##\s+", wp_rest[len("## 작업팩"):])
            wp_text = wp_rest[:len("## 작업팩") + next_h.start()] if next_h else wp_rest
        scan_text = before_log + ("\n" + wp_text if wp_text else "")
        for m in re.finditer(r"^[ \t]*[-*·]?[ \t]*대상[ \t]*파일[ \t]*[:：][ \t]*(.+?)[ \t]*$", scan_text, re.M):
            raw = m.group(1).strip().strip('"\'')
            for f in re.split(r"[,;|]", raw):
                f = f.strip().strip('`"\'')
                if not f or f.lower() in ("none", "null", "-", "없음", "미정", "미확인", "해당없음", "n/a", "na"):
                    continue
                if f.startswith(("http://", "https://")) or any(ch.isspace() for ch in f):
                    continue
                if "." in f or "/" in f:
                    out.add(f.replace("\\", "/").rsplit("/", 1)[-1].lower())
    return out

def _active_file_targets():
    """진행중/<누군가>/ 티켓이 잡고 있는 파일 이름 -> '사람/티켓' 지도."""
    used = {}
    for f in glob.glob(Q + "/진행중/*/*.md"):
        n = os.path.basename(f)
        if n.startswith(".") or ".bak" in n:
            continue
        for x in _declared_files(f):
            used.setdefault(x, os.path.basename(os.path.dirname(f)) + "/" + n[:30])
    return used


def _ready_false_legit(head):
    """261225: ready:false라도 not_ready_reason·depends_on·status:split 등 차단 사유가 있어야 '진짜 의도 멈춤'.
    사유가 전혀 없는 고아 ready:false는 차단으로 오인하지 않는다(auto_queue_self_heal 정교화 기준).
    """
    if re.search(r'^not_ready_reason:\s*"?\S', head, re.M): return True
    md = re.search(r'^depends_on:\s*(.+)$', head, re.M)
    if md and md.group(1).strip().strip('"') not in ('', '[]', 'none', 'null'): return True
    if re.search(r'^status:\s*"?split"?\s*$', head, re.M | re.I): return True
    for k in ("blocked_reason", "hold_reason", "gate_reason", "hq_hold", "blocked_by", "decision_owner", "resume_after", "fail_reason"):
        mk = re.search(r'^%s:\s*(.+)$' % k, head, re.M)
        if mk and mk.group(1).strip().strip('"') not in ('', 'none', 'null'): return True
    if re.search(r'^wait_human:\s*"?(yes|true|1|y)', head, re.M | re.I): return True
    mn = re.search(r'^no_reclaim:\s*"?(.+)$', head, re.M)
    if mn and mn.group(1).strip().strip('"') not in ('', '0', 'false', 'no', 'n'): return True
    return False


def _intentional_stop(p):
    """261217-142: 의도 멈춤 티켓은 배정하지 않는다(ready=false·resume_after 미래·
    wait_human·결정권자가 사람·status 보류/취소·게이트 사유). 18:05:38 에 resume_after
    2026-12-20 인 261217-141 을 keyring_5 에게 확정 배정해 버린 자리다."""
    t=open(p,encoding="utf-8",errors="replace").read(3000)
    m=re.match(r"(?s)^---\n(.*?)\n---",t)
    head=m.group(1) if m else t
    if re.search(r'^ready:\s*"?false',head,re.M|re.I) and _ready_false_legit(head): return "ready=false"
    if re.search(r'^wait_human:\s*"?(yes|true|1|y)',head,re.M|re.I): return "wait_human"
    if re.search(r'^status:\s*"?(보류|취소)',head,re.M): return "status"
    if _resume_future(head): return "resume_after "+str(re.search(r'^resume_after:\s*"?([^"\n]+)',head,re.M).group(1)).strip()[:16]
    md=re.search(r'^decision_owner:\s*"?([^"\n]+)',head,re.M)
    if md:
        who=md.group(1).split("(")[0].strip()
        if who and who not in ("총괄팀","실행팀","지원팀","조율팀","개발팀","기동팀","any","없음"):
            return "decision_owner(사람) "+who
    for _gk in ("gate_reason","hold_reason","hq_hold"):
        _mg=re.search(r'(?m)^%s:[ \t]*"?([^"\n]*)"?' % _gk,head)
        if _mg and _mg.group(1).strip():
            return "게이트 사유"
    # 2026-12-17 공장점검: queue_board._claim_gate_block 과 같은 규칙. blocked_reason 이 남은
    # 티켓은 선점이 막히므로 배정하지 않는다. 예전엔 여기만 검사가 빠져
    # 대기 -> 진행중/<사람> -> 즉시 반려 -> 대기 핑퐁이 돌았다(진행중 11건 중 10건 status=대기).
    _mb=re.search(r'(?m)^blocked_reason:[ \t]*"?([^"\n]*)"?',head)
    if _mb and _mb.group(1).strip():
        return "blocked_reason"
    # 261219-Q12 (keyring_2 2026-12-19): 이미 완료·취소로 닫힌 번호는 배정하지 않는다.
    # 261218-60 이 완료인데 진행중 사본으로 되살아나 두 번 확정 배정됐다(06:06 pickle_2, 06:30 keyring_3).
    _mid=re.search(r'(?m)^id:\s*"?([^"\n]+)"?',head)
    _tid=(_mid.group(1).strip() if _mid else "")
    if not _tid:
        _mn=re.match(r"^(?:auto_)?([0-9]{6}-[0-9A-Za-z]+(?:_[0-9A-Za-z]+)?)_", os.path.basename(p))
        _tid=_mn.group(1) if _mn else ""
    if _tid and _tid.upper() in _closed_ids():
        return "closed_id " + _tid
    # 261221 keyring_3: 미완료 선행(depends_on)은 배정하지 않는다(queue_board._claim_gate_block 과 같은 규칙).
    _mdep = re.search(r'(?m)^depends_on:\s*(.+)$', head)
    if _mdep:
        _rawdep = _mdep.group(1).strip().strip('"\'')
        _toks = re.findall(r'[0-9]{6}-[0-9A-Za-z]+(?:_[0-9A-Za-z]+)?', _rawdep)
        if not _toks and _rawdep and _rawdep.lower() not in ("none", "null", "-"):
            _toks = [x.strip().strip('"\'') for x in re.split(r"[,|]", _rawdep) if x.strip()]
        if _toks:
            _D = _done_ids_big()
            _DU = {i.upper() for i in _D}
            _miss = [t for t in _toks if t.upper() not in _DU]
            if _miss:
                return "선행 미완료 " + ",".join(_miss)[:60]
    # 261224 배정게이트-1 (제안 846 승인): 대상 파일(선행 산출물)이 아직 없으면 배정을 미룬다.
    # 새 파일을 만드는 티켓(creates_file=true)은 예외, 파일이 생기면 다음 스캔에서 자동 해제.
    try:
        import queue_gate_helpers as _qgh_art
        _art_why = _qgh_art.target_artifact_missing(t)
        if _art_why:
            return _art_why
    except Exception:
        pass
    return ""


def _claimed_worker_alive(p):
    """261223-16 (제안800 C안): 대기로 돌아온 티켓의 claimed_by 담당이 agent_state 상
    실제로 일하는 중(working + PID 생존)이면 확정 배정을 건너뛴다."""
    try:
        t = open(p, encoding="utf-8", errors="replace").read(1200)
        m = re.search(r'(?m)^claimed_by:\s*"?([^"\n]+)"?', t)
        who = (m.group(1).strip() if m else "")
        if not who or who in ("any", "미정", "none", "null"):
            return ""
        import sys as _sys
        _sd = os.path.expanduser("~/.hermes/scripts")
        if _sd not in _sys.path:
            _sys.path.insert(0, _sd)
        import agent_state as _as
        verdict, rec = _as.is_working(who)
        if verdict == "alive":
            return "담당 생존 " + who
    except Exception as _io_exc:
        print(f"[io_warn] {_io_exc}", file=sys.stderr)
    return ""

def _active_ids():
    """진행중/<누군가>/ 에 지금 있는 티켓 번호(대문자) 집합. 261219-041: 같은 id 사본이 새로 생기는 것을 막는다."""
    ids = set()
    for f in glob.glob(Q + "/진행중/*/*.md"):
        n = os.path.basename(f)
        if ".bak" in n or n.startswith("."):
            continue
        tid = ""
        try:
            head = open(f, encoding="utf-8", errors="replace").read(600)
            mm = re.search(r'(?m)^id:\s*"?([^"\n]+)"?', head)
            if mm:
                tid = mm.group(1).strip()
        except OSError as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
        if not tid:
            mn = re.match(r"^(?:auto_)?([0-9]{6}-[0-9A-Za-z]+(?:_[0-9A-Za-z]+)?)_", n)
            tid = mn.group(1) if mn else ""
        if tid:
            ids.add(tid.upper())
    return ids

busy_files=_active_file_targets()
waiting_all=sorted(glob.glob(Q+"/대기/*.md"),key=lambda p:(prio_of(p),os.path.getmtime(p)))
skipped={}
waiting=[]
for _p in waiting_all:
    _why=_intentional_stop(_p)
    if not _why:
        _hits=[x for x in _declared_files(_p) if x in busy_files]
        if _hits: _why="동일 파일 충돌 "+_hits[0]
    if not _why:
        # 261223-16 (제안800 C안): 대기로 돌아온 티켓의 claimed_by 담당이 아직 살아 일하는 중이면
        # 확정 배정 후보에서 뺀다(재배정 건너뜀).
        _why=_claimed_worker_alive(_p)
    if _why:
        skipped[os.path.basename(_p)[:36]]=_why
    else:
        waiting.append(_p)
# 빈 담당자: 상태 파일에서 쉬는 중/휴먼이 아니고 진행중 티켓이 없는 사람
idle=[]; coord_idle=[]
for sf in glob.glob(os.path.expanduser("~/.hermes/worker_status/*.json")):
    w=os.path.basename(sf)[:-5]
    if w in holders or w.startswith("hermes") or w.startswith("_"): continue
    # 2026-12-17: 선작업 전용 레인은 본티켓 담당자가 아니다. 상태 파일이 idle이어도 배정 제외.
    if w in ("nvidia_team","openrouter_team"): continue
    # 270101 WIRE-QUOTA-ASSIGN: 한도 원장 ≥95% 계정(워커 이름)은 빈 담당자에서 제외
    if w in _sup_quota_exhausted(): continue
    # 제미나이 자동 워커는 쿼터 소진 기록이 미래면 배정 제외(게이트와 워커 판정 일치).
    if w.startswith("gemini_auto"):
        try:
            _q=json.load(open(os.path.expanduser("~/.hermes/state/gemini_quota_until.json"),encoding="utf-8"))
            if float(_q.get("until",0))>time.time(): continue
        except Exception as _io_exc:
            print(f"[io_warn] gemini_quota_until: {_io_exc}", file=sys.stderr)
    try: st=json.load(open(sf,encoding="utf-8"))
    except Exception: continue
    # 261227-300: design_only(읽기 전용 점검봇) 역할은 자동 배정 풀에서 제외 (gemini_agent 오배정)
    if str(st.get("role") or "").strip().lower() == "design_only": continue
    # 261223: manual_only, cooldown/quiet, 미래 cooldown_until_ts 는 자동 배정 후보에서 제외
    _mo=st.get("manual_only")
    if _mo is True or str(_mo or "").strip().lower() in ("true","1","yes"): continue
    try:
        _cd_ts=float(st.get("cooldown_until_ts") or 0)
    except (TypeError,ValueError):
        _cd_ts=0.0
    if _cd_ts>time.time(): continue
    s=str(st.get("status","")).strip()
    # 261227 LIMIT_WAIT_ASSIGN_BLOCK_V1: 한도 대기(limit_waiting 등)는 빈 담당자가 아니다.
    # 실측: 22:22 lane_plan idle에 gemini_auto·gemini_auto_2(limit_waiting)가 들어가 티켓 확정 배정됨.
    # prework_supply·work_core의 제외 집합과 맞춘다. 롤백: LIMIT_WAIT_ASSIGN_BLOCK_V1=0
    _blocked_status={"resting","human","휴먼","쉬는 중","cooldown","quiet"}
    if os.environ.get("LIMIT_WAIT_ASSIGN_BLOCK_V1","1")!="0":
        _blocked_status|={"limit_waiting","near_limit","limit","sleeping","dormant","offline","blocked","error","한도","한도 대기"}
    if s.lower() in _blocked_status: continue
    # 빈손 판정: 들고 있는 티켓이 없고 최근 2시간 안에 활동한 담당자
    if time.time()-os.path.getmtime(sf)>7200: continue
    if w in ("pickle","pickle_2","muse","muse_2","gemini_agent"):  # 261219-477: 퇴역 muse_3 제외
        coord_idle.append(w)  # 총괄팀은 마지막 순서
    else:
        idle.append(w)
# 한도 예측: 충전까지 많이 남은 담당자에게 먼저 배정한다(키링 00시, 피클 04시 충전)
def _hours_left(w):
    h=int(time.strftime("%H"))
    reset=0 if w.startswith("keyring") else (4 if w.startswith("pickle") else None)
    return 12 if reset is None else (reset-h)%24
idle.sort(key=_hours_left,reverse=True)

# 261217-ORG02: 성과 통계를 배정에 반영 (담당자별 최초성공률·재작업률·검증통과율)
# 통계 파일은 agent_perf_stats.py 가 완료 티켓 머리말로 만든다. 없으면 기존 순서 유지.
_PERF = {}
# 261220-PLUS4: 통계 파일이 수동 실행 때만 새로워져 낡은 성공률로 배정하던 빈틈.
# 없거나 6시간 넘게 낡았으면 0토큰 집계기를 한 번 돌려 새로 만든다. 실패해도 기존 순서 유지.
_perf_path = os.path.expanduser("~/.hermes/state/agent_perf_stats.json")
try:
    if (not os.path.exists(_perf_path)) or (time.time() - os.path.getmtime(_perf_path) > 6 * 3600):
        import subprocess as _sp, sys as _sys
        _sp.run([_sys.executable, os.path.expanduser("~/.hermes/scripts/agent_perf_stats.py")],
                capture_output=True, text=True, timeout=120)
except Exception:
    pass
try:
    _ps = json.load(open(_perf_path, encoding="utf-8"))
    for _r in _ps.get("workers", []):
        if _r.get("done", 0) >= 3:
            _fk = _r.get("first_ok_pct") or 0
            _rw = _r.get("rework_pct") or 0
            _vp = _r.get("verify_pass_pct")
            _PERF[_r["who"]] = (_fk - _rw + (10 if (_vp is not None and _vp >= 95) else 0), _r.get("done", 0))
except Exception:
    _PERF = {}

def _perf_key(w):
    """잘하는 담당자(최초성공률 높고 재작업 낮음·검증통과 좋음)를 앞에. 통계 없으면 중립(0)."""
    p = _PERF.get(w)
    return (-(p[0]), -(p[1])) if p else (0, 0)

if _PERF:
    idle.sort(key=lambda w: (_perf_key(w), -_hours_left(w)))
# 역할 구분은 효율용이지 차단용이 아니다(2026-12-17 지우님): 빈 사람은 총괄 포함 바로 배정 후보.
idle=idle+coord_idle
slots=max(0,cap-len(prog)) if cap else 0
plan=[]; used_apps=set(busy_apps); _plan_files=set()
for p in waiting:
    if os.path.basename(p).startswith("261217-118"): continue
    if _WIP_CANARY_ON and len(plan) >= slots: break  # 261229-280 카나리: 상한 도달 시 신규 배치 중단
    if len(plan)>=max(slots,len(idle)) and load>_dyn_load_limit(15.0): break
    pr=prio_of(p); a=app_of(os.path.basename(p))
    if load>_dyn_load_limit(15.0) and pr>1: continue
    # 앱 겹침은 차단하지 않음(2026-12-17 게이트 완화): 같은 파일만 queue_board가 막음
    # 261217-ORG02: 빈 담당자 중 남은 후보에서 성과 순으로 고른다(이미 배정된 사람은 skip)
    _pf=_declared_files(p)
    _ph=[x for x in _pf if x in busy_files or x in _plan_files]
    if _ph:
        skipped[os.path.basename(p)[:36]]="계획중 파일 충돌 "+_ph[0]
        continue
    # 2026-12-21 갈래B: 지정 담당(owner, 없으면 fallback_owner)이 있으면
    # 그 사람에게만 확정 배정한다. 261219-270(muse_4_2 지정)을 keyring_5/3
    # 에게 배정하던 누수 차단. files 메타가 없으면 잠금이 비므로 배정하지 않는다.
    _head=open(p,encoding="utf-8",errors="replace").read(3000)
    def _fm(_k):
        _m=re.search(r'(?m)^%s:\s*"?([^"\n]*)"?' % _k,_head)
        return _m.group(1).strip().lower() if _m else ""
    _desig=_fm("owner")
    if not _desig or _desig in ("any","미정","none","null"):
        _desig=_fm("fallback_owner")
        if _desig in ("any","미정","none","null"): _desig=""
    if not _pf and _fm("readonly") not in ("1","true","yes") \
            and _fm("stage") not in ("검수","선작업"):
        # 261223-FIX-GATE-ERR1: files 메타가 비어도 배정을 막지 않는다(선점 때 auto로 보정).
        _pf = set()
    _taken={x["worker"] for x in plan}
    _cand=[w for w in idle if w not in _taken]
    if _desig:
        if _desig not in _cand:
            skipped[os.path.basename(p)[:36]]="지정 담당 대기 "+_desig
            continue
        worker=_desig
    else:
        worker=_cand[0] if _cand else "미정(빈 담당자 없음)"
    plan.append({"ticket":os.path.basename(p),"lane":pr,"app":a,"worker":worker,
                 "age_min":round((time.time()-os.path.getmtime(p))/60)})
    if a: used_apps.add(a)
    _plan_files|=_pf
    if len(plan)>=(_mp_b_batch_size(load) if _mp_b_enabled() else 16): break  # 270102-112 MP-B 25
out={"ts":time.strftime("%F %T"),"load":round(load,2),"cap":cap,"inprogress":len(prog),"promoted":promoted,
     "skipped_intentional_stop":skipped,
     "idle":idle,"busy_apps":sorted(busy_apps),"plan":plan,
     "perf_used":bool(_PERF),"perf_n":len(_PERF)}
out["wip_canary"] = False  # RETIRED_OFF_261230: WIP_CANARY_6_V1 은퇴
out["file_lanes"] = {"serial": "declared_files_conflict_skip", "parallel": "independent_files_slots"}
out["mp_b"] = {"enabled": _mp_b_enabled(), "batch_size": _mp_b_batch_size(load), "items": [19,25,35,38,40,41,55]}  # 270102-112
# 수신 확인: 지난 배치 계획의 티켓이 아직 대기에 있으면 미수신으로 기록한다
prev={}
try: prev=json.load(open("/mnt/nas_10tb/hermes/04_에이전트_협업/공유/lane_plan.json",encoding="utf-8"))
except Exception as _io_exc:
    print(f"[io_warn] lane_plan_prev: {_io_exc}", file=sys.stderr)
waiting_names={os.path.basename(p) for p in waiting}
# 수신율은 실제로 담당자가 배정된 건만 분모로 삼는다(미정은 미수신이 아니다)
_assigned=[x for x in prev.get("plan",[]) if x.get("worker") and not x["worker"].startswith("미정")]
unacked=[x for x in _assigned if x.get("ticket") in waiting_names]
out["unacked_prev"]=unacked
out["ack_rate_prev"]=None if not _assigned else round(1-len(unacked)/len(_assigned),2)
_AUTO_PROGRESS_MARKERS = (
    "자동 채움", "자동 기록", "자동추출", "자동 조립", "자동지원",
    "확정 배정", "개선3 시작 확인", "ticket_wake", "dep_unlock",
    "자동 병합", "자동 승격", "자동조율", "메타루프 자동 재개",
    "유입 상한 승격", "제안함 자동 승격", "owner 폴백", "queue_board:",
)

def _parse_ts_epoch(raw):
    if not raw:
        return 0.0
    s = str(raw).strip().strip('"\'')
    if not s:
        return 0.0
    try:
        return _dt.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp()
    except Exception:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d"):
        try:
            return _dt.datetime.strptime(s[:19], fmt).timestamp()
        except ValueError:
            continue
    return 0.0


def _recent_activity_after_claim(p):
    """PROP-650: claimed_at 이후 대상 파일 mtime 또는 비자동 진행 기록이 있으면 배정 보류."""
    try:
        t = open(p, encoding="utf-8", errors="replace").read()
    except OSError:
        return ""
    m = re.match(r"(?s)^---\n(.*?)\n---", t)
    head = m.group(1) if m else t[:2000]
    body = t[m.end():] if m else ""
    mc = re.search(r'(?m)^claimed_at:\s*"?([^"\n]+)"?', head)
    if not mc:
        return ""
    ca_ts = _parse_ts_epoch(mc.group(1))
    if ca_ts <= 0:
        return ""
    _bases = (
        os.path.expanduser("~/.hermes/scripts"),
        "/home/fred9303/.hermes/services/runtime/dashboard",
        "/mnt/nas_10tb/hermes/04_에이전트_협업",
    )
    for k in ("files", "target", "target_file"):
        mf = re.search(r'(?m)^%s:\s*(.+)$' % k, head)
        if not mf:
            continue
        raw = mf.group(1).strip().strip('"\'')
        for item in re.split(r"[,|]", raw):
            item = item.strip().strip('"\'')
            if not item:
                continue
            cands = [item] if os.path.isabs(item) else [os.path.join(b, item) for b in _bases]
            for c in cands:
                try:
                    if os.path.isfile(c) and os.path.getmtime(c) > ca_ts:
                        return "최근 파일 변경(" + os.path.basename(c) + ")"
                except OSError:
                    continue
    for line in body.splitlines():
        if any(mk in line for mk in _AUTO_PROGRESS_MARKERS):
            continue
        for tm in re.finditer(r'(20[0-9]{2}-[0-9]{2}-[0-9]{2}[ T][0-9]{2}:[0-9]{2}(?::[0-9]{2})?(?:\+[0-9]{2}:[0-9]{2})?)', line):
            ts = _parse_ts_epoch(tm.group(1))
            if ts > ca_ts:
                return "최근 비자동 진행 기록"
    return ""

def _confirm_lease_fields(t, w):
    """261227 P0 UNBLOCK-3746: 확정 배정 티켓 머리말에 공식 claim(qb_claim)과 같은 형식의
    lease_token(who:pid:hex) · lease_epoch 를 박는다 — DIRECT_DONE_MATCH 가 영수증 토큰을 대조할 수 있게.
    롤백: SUPERVISOR_LEASE_TOKEN_V1=0 → 빈 튜플(기존 동작)."""
    if os.getenv("SUPERVISOR_LEASE_TOKEN_V1", "1").strip() == "0":
        return ()
    import secrets as _secrets
    _tok = "%s:%s:%s" % (w, os.getpid(), _secrets.token_hex(6))
    _cur = 0
    _m = re.search(r'(?m)^lease_epoch:\s*"?(\d+)', t or "")
    if _m:
        try:
            _cur = int(_m.group(1))
        except ValueError:
            _cur = 0
    _nxt = _cur + 1
    try:
        from zr_modules.queue_lock_safety import next_lease_epoch as _next_epoch
        _v = _next_epoch({"lease_epoch": _cur})
        if isinstance(_v, int) and _v > 0:
            _nxt = _v
    except Exception:
        pass
    return (("lease_token", _tok), ("lease_epoch", str(_nxt)))

# 확정 배정: 빈 담당자에게 배정된 티켓은 알림이 아니라 진행중 폴더로 직접 옮긴다
_confirmed=[]
_active_now=_active_file_targets()
for x in plan:
    w=x.get("worker")
    if not w or w.startswith("미정"): continue
    if w in _sup_quota_exhausted():
        out.setdefault("skip_quota_confirmed", []).append(x["ticket"][:60])
        continue  # 270101 WIRE-QUOTA-ASSIGN: 원장 ≥95% 계정은 확정 배정 직전에 회피
    src=os.path.join(Q,"대기",x["ticket"])
    dstdir=os.path.join(Q,"진행중",w)
    dstf=os.path.join(dstdir,x["ticket"])
    if os.path.exists(src) and not os.path.exists(dstf):
        # 261219-979: 확정 배정 직전에 닫힌 번호인지 한 번 더 본다(완료/·취소/).
        try:
            _h = open(src, encoding="utf-8", errors="replace").read(600)
            _mi = re.search(r'(?m)^id:\s*"?([^"\n]+)"?', _h)
            _cd = (_mi.group(1).strip() if _mi else "")
            if not _cd:
                _mn = re.match(r"^(?:auto_)?([0-9]{6}-[0-9A-Za-z]+(?:_[0-9A-Za-z]+)?)_", os.path.basename(src))
                _cd = _mn.group(1) if _mn else ""
            if _cd and _cd.upper() in _closed_ids():
                out.setdefault("skip_closed_confirmed", []).append(x["ticket"][:60])
                continue
            # 261219-041: 같은 id 가 이미 진행중/<누군가>/ 에 있으면 대기 사본을 만들지 않는다.
            if _cd and _cd.upper() in _active_ids():
                out.setdefault("skip_active_dup_confirmed", []).append(x["ticket"][:60])
                continue
            # 261221 keyring_3: 옮기기 직전에 게이트를 한 번 더 본다(계획이 낡았을 수 있다).
            _why2 = _intentional_stop(src)
            if not _why2:
                _h2 = [y for y in _declared_files(src) if y in _active_now]
                if _h2:
                    _why2 = "동일 파일 충돌 " + _h2[0]
            if _why2:
                out.setdefault("skip_gate_confirmed", []).append(x["ticket"][:50] + " · " + _why2[:40])
                continue
            _act_why = _recent_activity_after_claim(src)
            if _act_why:
                out.setdefault("skip_recent_activity_confirmed", []).append(x["ticket"][:50] + " · " + _act_why[:40])
                continue
            # 261223-16: 원 담당이 아직 살아 일하는 중이면 확정 배정하지 않는다(생존 확인).
            _alive_why = _claimed_worker_alive(src)
            if _alive_why:
                out.setdefault("skip_alive_worker_confirmed", []).append(x["ticket"][:50] + " · " + _alive_why[:40])
                continue
        except OSError as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
        os.makedirs(dstdir,exist_ok=True)
        try:
            t=open(src,encoding="utf-8",errors="replace").read()
            # 배정했으면 앞머리도 맞춘다. claimed_by가 비면 회수·재배정 핑퐁이 생긴다.
            _now=time.strftime('%Y-%m-%dT%H:%M:%S+09:00')
            # 2026-12-17 공장점검: 칸이 '없는' 티켓에는 새로 넣어야 한다. 예전엔 있는 칸만 바꿔서
            # 다른 에이전트가 만든 티켓(claimed_by 줄 자체가 없음)이 진행중 폴더로 옮겨진 뒤에도
            # claimed_by/claimed_at 이 비어 있었다 → 일꾼은 '안 잡힌 티켓'으로 보고,
            # 회수기는 최근 선점 유예(claimed_at)를 못 읽어 30분 만에 되돌리는 핑퐁이 났다.
            _lease=time.strftime('%Y-%m-%dT%H:%M:%S+09:00',time.localtime(time.time()+1800))  # 261227 LEASE_STAMP_ON_CLAIM_V1
            _lease_fields=_confirm_lease_fields(t,w)  # 261227 UNBLOCK-3746: lease_token·lease_epoch
            for _k,_v in (("status","진행중"),("claimed_by",w),("claimed_at",_now),("leased_by",w),("lease_until",_lease))+_lease_fields:
                if re.search(r'(?m)^%s:'%_k,t):
                    t=re.sub(r'(?m)^%s:.*$'%_k,'%s: "%s"'%(_k,_v),t,count=1)
                else:
                    t=re.sub(r'(?m)^(---\s*)$', lambda m,_k=_k,_v=_v: m.group(1)+'\n%s: "%s"'%(_k,_v), t, count=1)
            t+=f"\n\n## 확정 배정 ({time.strftime('%F %T')})\n- 감독관이 {w}에게 확정 배정했다. 바로 시작하고 진행 기록을 남긴다.\n"
            open(dstf,"w",encoding="utf-8").write(t); os.remove(src)
            try:  # 261231-188: 확정 배정도 공식 claim 처럼 C2_PREFLIGHT 승인 기준선을 남긴다(롤백: SUPERVISOR_C2_BASELINE_V1=0)
                if os.getenv("SUPERVISOR_C2_BASELINE_V1", "1").strip() == "1":
                    import free_preflight as _fp_sup
                    _snap = _fp_sup.c2_record_approved(dstf, t)
                    if _snap:
                        print("[C2_PREFLIGHT] 확정배정 승인 기준선 기록 — %s (%d파일)" % (
                            _snap.get("ticket"), len(_snap.get("files_sha256") or {})))
            except Exception:
                pass
            _confirmed.append({"ticket":x["ticket"],"worker":w})
            try:  # 261229-594: 확정 배정 1줄 → 워커별 dispatch 파일 (롤백 ASSIGN_DISPATCH_FILE_V1=0)
                from zr_modules import dispatch_file as _df
                _df.append(w, {"kind": "assign", "ticket_id": _cd or x["ticket"],
                               "text": "감독관 확정 배정", "lease_until": _lease})
            except Exception:
                pass
            _active_now.update({y: w + "/" + x["ticket"][:30] for y in _declared_files(dstf)})
        except OSError as _io_exc:
            print(f"[io_warn] {_io_exc}", file=sys.stderr)
out["confirmed"]= _confirmed
dst="/mnt/nas_10tb/hermes/04_에이전트_협업/공유/lane_plan.json"
open(dst,"w",encoding="utf-8").write(json.dumps(out,ensure_ascii=False,indent=1))
print(json.dumps(out,ensure_ascii=False))
