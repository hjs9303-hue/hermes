#!/usr/bin/env python3
"""제안함 자동 판정 루프 (무토큰, muse_3 2026-12-19)
채택->대기, 보류->보류, 내림->취소, 민감(결정·키발급·삭제·구매·비밀번호·보안결정)은 제안함에 남긴다.
대기 상한을 넘으면 채택만 멈추고 내림·보류는 계속한다."""
import os as _os
import pathlib, re, shutil, sys, datetime
Q = pathlib.Path('/home/fred9303/.hermes/local_queue/백로그_큐')
BOX, WAIT, HOLD, CANCEL = Q/'제안함', Q/'대기', Q/'보류', Q/'취소'
LOG = pathlib.Path.home()/'.hermes/logs/proposal_judge_loop.log'
WAIT_CAP = 120 if _os.environ.get("FLOW_CAP_RELAX_V1", "1").strip() != "0" else 50  # 2026-12-20 muse_3 흐름상한 통일 (FLOW_CAP_RELAX_V1=0 롤백: 50)
ADOPT_PER_RUN = 8

SENSITIVE = ['지우님 결정','결정 필요','결정필요','키 발급','키발급','구매','결제 승인','비밀번호 변경','비밀번호 통일','비밀 열쇠 교체','토큰 교체','토큰 재발급']
# 자동 수집된 상태 보고·완료 보고·중복 투입 사본은 내림
DROP_NAME = ['소통아이디어_','적응형문_제안자동투입','근거없음_','소통방_지시']
DROP_TITLE = ['결재 검토가 움직였어요','착수:','끝냈어요','반납:']
# 우산·메타·큰 구조는 보류
HOLD_NAME = ['zero_routines_자동실행_연결끊김','메타개선루프_','자율발굴_긴급단순','구조검진','structure_xray','doc_lint','번호이원화']
HOLD_WORDS = ['대표 1건으로 묶','전수조사','대규모','구조 재편']

def _norm_title(t):
    return re.sub(r'[^0-9a-z가-힣]+', '', str(t or '').lower())

def _existing_titles():
    # 20261221 갈래D: 중복 진입 검증 — 대기/진행중/보류에 같은 제목이 있으면 채택하지 않음
    seen = {}
    for sub in ('대기', '보류'):
        d = Q / sub
        if d.is_dir():
            for p in d.glob('*.md'):
                if '.bak' in p.name: continue
                head = p.read_text(errors='ignore')[:2000]
                m = re.search(r'^title:\s*"?([^"\n]+)', head, re.M)
                if m: seen[_norm_title(m.group(1))] = f'{sub}/{p.name}'
    d = Q / '진행중'
    if d.is_dir():
        for p in d.rglob('*.md'):
            if '.bak' in p.name: continue
            head = p.read_text(errors='ignore')[:2000]
            m = re.search(r'^title:\s*"?([^"\n]+)', head, re.M)
            if m: seen[_norm_title(m.group(1))] = f'진행중/{p.parent.name}/{p.name}'
    return seen

def _is_proposal_only(text: str) -> bool:
    """수동 검토 전용 표식(proposal_only:true) 검사. 롤백: PROPOSAL_ONLY_GUARD=0."""
    if _os.environ.get("PROPOSAL_ONLY_GUARD", "1").strip() == "0":
        return False
    return bool(re.search(r'(?mi)^proposal_only:\s*["\']?true["\']?\s*(?:#.*)?$', (text or "")[:2000]))

def judge(f):
    t = f.read_text(errors='ignore')
    if _is_proposal_only(t):
        return '남김', '제안 전용 표식(proposal_only:true)'
    head = t[:1500]
    if any(s in head for s in SENSITIVE) or 'sec01' in f.name:
        return '남김', '민감·결정 건'
    if any(s in f.name for s in DROP_NAME) or any(s in head for s in DROP_TITLE):
        return '내림', '자동수집 보고·중복 사본'
    if '자율발굴_나중에' in f.name:
        return '내림', '제안함 판정 루프로 대체됨'
    if '자율발굴_긴급중요' in f.name:
        return '내림', '빈폴더 정리 제안과 중복'
    if any(s in f.name for s in HOLD_NAME) or any(s in head for s in HOLD_WORDS):
        return '보류', '우산·메타·큰 구조'
    return '채택', '실행 가능한 제안'

def _ensure_id(txt, f):
    """261219: 제안함->대기 이동 시 id 가 없으면 usable() 가 항상 False 라
    아무도 선점하지 못하는 유령 티켓이 된다. 여기서 id 를 만들고 번호매핑에 등록한다."""
    import sys as _sys
    if re.search(r'^id:\s*"?[^"\s]', txt, re.M):
        return txt
    _sys.path.insert(0, str(pathlib.Path.home() / '.hermes/scripts'))
    import queue_board as _qb
    newid = _qb.next_ticket_id(Q)
    tries = 0
    while _qb._global_id_exists(newid, Q) and tries < 20:
        m = re.match(r'^(\d{6})-(\d+)$', newid)
        newid = '%s-%02d' % (m.group(1), int(m.group(2)) + 1) if m else newid + 'x'
        tries += 1
    m = re.search(r'^#\s+(.+)$', txt, re.M)
    title = (m.group(1).strip() if m else f.stem)[:200].replace('"', "'")
    if txt.lstrip().startswith('---'):
        end = txt.find('\n---', 3)
        if end != -1:
            txt = txt[:end] + '\nid: "%s"\ntitle: "%s"' % (newid, title) + txt[end:]
    else:
        txt = ('---\nid: "%s"\ntitle: "%s"\nstatus: "대기"\nowner: "any"\n'
               'priority: 1\nready: true\nsource: "제안함 자동 채택"\n---\n' % (newid, title)) + txt
    try:
        _qb.register_number_map(Q, newid, '대기/' + f.name)
    except Exception as exc:
        print('  [warn] 번호매핑 등록 실패', f.name, exc)
    print('  · id 부여:', newid, f.name)
    return txt


def counts():
    return {d.name: len(list(d.glob('*.md'))) for d in (BOX, WAIT, HOLD, CANCEL)}

def _selftest():
    import tempfile
    global Q, BOX, WAIT, HOLD, CANCEL, LOG
    orig = (Q, BOX, WAIT, HOLD, CANCEL, LOG)
    orig_env = _os.environ.get("PROPOSAL_ONLY_GUARD")
    orig_argv = sys.argv[:]
    try:
        with tempfile.TemporaryDirectory(prefix="pjl_selftest_") as td:
            tq = pathlib.Path(td)
            Q, BOX, WAIT, HOLD, CANCEL, LOG = tq, tq/'제안함', tq/'대기', tq/'보류', tq/'취소', tq/'selftest.log'
            for d in (BOX, WAIT, HOLD, CANCEL, tq/'진행중'):
                d.mkdir(parents=True, exist_ok=True)
            (WAIT/'existing_dup.md').write_text('---\nid: "261226-900"\ntitle: "이미 있는 제목"\nready: true\n---\n기존 대기\n', encoding='utf-8')
            (BOX/'p_only_true.md').write_text('---\nid: "261226-901"\ntitle: "제안 전용1"\nready: false\nproposal_only: true\n---\n본문\n', encoding='utf-8')
            (BOX/'p_only_nospace.md').write_text('---\nid: "261226-902"\ntitle: "제안 전용2"\nready: true\nproposal_only:true\n---\n본문\n', encoding='utf-8')
            (BOX/'p_only_false.md').write_text('---\nid: "261226-903"\ntitle: "잘못된 표식"\nready: true\nproposal_only: false\n---\n본문\n', encoding='utf-8')
            (BOX/'p_normal.md').write_text('---\nid: "261226-904"\ntitle: "무표식 정상"\nready: true\n---\n본문\n', encoding='utf-8')
            (BOX/'p_dup.md').write_text('---\nid: "261226-905"\ntitle: "이미 있는 제목"\nready: true\n---\n중복 본문\n', encoding='utf-8')
            import json as _j; (BOX/'_결재검토상태.json').write_text(_j.dumps({n:{'route':'auto','dev':{'verdict':'approve'}} for n in ('p_normal.md','p_only_false.md','p_dup.md')}), encoding='utf-8')

            _os.environ.pop("PROPOSAL_ONLY_GUARD", None)
            sys.argv = ['proposal_judge_loop.py']
            rc = main()
            assert rc in (0, None), f"main rc={rc}"
            assert (BOX/'p_only_true.md').is_file(), "proposal_only:true moved"
            assert (BOX/'p_only_nospace.md').is_file(), "proposal_only:true(nospace) moved"
            assert not (WAIT/'p_only_true.md').exists(), "proposal_only:true in WAIT"
            assert (WAIT/'p_only_false.md').is_file(), "proposal_only:false not adopted"
            assert (WAIT/'p_normal.md').is_file(), "normal not adopted"
            assert (BOX/'p_dup.md').is_file(), "dup not blocked"

            _os.environ["PROPOSAL_ONLY_GUARD"] = "0"
            v_off, _ = judge(BOX/'p_only_true.md')
            assert v_off == '채택', f"ENV=0 rollback failed: {v_off}"
        print("SELFTEST_OK proposal_judge_loop")
        return 0
    finally:
        Q, BOX, WAIT, HOLD, CANCEL, LOG = orig
        sys.argv = orig_argv
        if orig_env is None:
            _os.environ.pop("PROPOSAL_ONLY_GUARD", None)
        else:
            _os.environ["PROPOSAL_ONLY_GUARD"] = orig_env


def main():
    args = sys.argv[1:]
    if args in (['-h'], ['--help']):
        print('usage: proposal_judge_loop.py [--dry-run | --selftest]')
        return 0
    if args == ['--selftest']:
        return _selftest()
    if args not in ([], ['--dry-run']):
        print('usage: proposal_judge_loop.py [--dry-run | --selftest]')
        return 2
    dry = args == ['--dry-run']
    before = counts(); moved = {'채택':0,'보류':0,'내림':0,'남김':0}
    _existing = _existing_titles()
    dest = {'채택':WAIT,'보류':WAIT,'내림':CANCEL}  # 2026-12-22 보류 폐지: 보류 판정은 대기+blocked_reason
    _intake_state = {}
    if _os.environ.get("PROPOSAL_INTAKE_V1", "1").strip() != "0":
        try:
            import json as _json
            _intake_state = _json.loads((BOX / '_결재검토상태.json').read_text(encoding='utf-8'))
        except Exception:
            _intake_state = {}
    for f in sorted(BOX.glob('*.md')):
        if '.bak' in f.name: continue
        v, why = judge(f)
        if v == '채택' and _intake_state is not None and _os.environ.get("PROPOSAL_INTAKE_V1", "1").strip() != "0":
            _e = _intake_state.get(f.name) or {}
            # 입구 분류 한 구조: 분류·실행 의견 없이 채택으로 건너뛰지 않는다(자동 승인 금지).
            if _e.get('route') not in ('auto', 'small') or not ((_e.get('dev') or {}).get('verdict')):
                v, why = '남김', '입구 분류·실행 의견 먼저 (route=%s)' % (_e.get('route') or '미분류')
        if v == '채택':
            _txt = f.read_text(errors='ignore')
            _m = re.search(r'^title:\s*"?([^"\n]+)', _txt[:2000], re.M) or re.search(r'^#\s+(.+)$', _txt, re.M)
            _dup = _existing.get(_norm_title(_m.group(1))) if _m else None
            if _dup:
                v, why = '남김', f'중복 진입 차단: 이미 {_dup}'
            elif not all(re.search(rf'^{k}:', _txt[:2000], re.M) for k in ('id', 'title', 'ready')):
                v, why = '남김', '메타(id/title/ready) 없음 — 보완 후 판정 (갈래D 입구 검증)'
        if v == '채택' and (len(list(WAIT.glob('*.md'))) >= WAIT_CAP or moved['채택'] >= ADOPT_PER_RUN) and not dry:
            v, why = '남김', '대기 상한·회당 한도'
        moved[v] += 1
        print(v, f.name, '-', why)
        if dry or v == '남김': continue
        target = dest[v]/f.name
        if target.exists(): continue
        try:
            with open(f,'a',encoding='utf-8') as fh:
                fh.write(f"\n\n## 제안 판정 ({datetime.datetime.now():%Y-%m-%d %H:%M} muse_3 자동 루프)\n- 판정: {v} ({why})\n")
            if v == '채택':
                txt = f.read_text(errors='ignore')
                txt = re.sub(r'^status:.*$', 'status: "대기"', txt, count=1, flags=re.M)
                txt = re.sub(r'^ready:.*$', 'ready: true', txt, count=1, flags=re.M)
                txt = _ensure_id(txt, f)
                f.write_text(txt, encoding='utf-8')
            elif v == '보류':
                txt = f.read_text(errors='ignore')
                txt = re.sub(r'^status:.*$', 'status: "대기"', txt, count=1, flags=re.M)
                if re.search(r'^ready:', txt, re.M):
                    txt = re.sub(r'^ready:.*$', 'ready: "false"', txt, count=1, flags=re.M)
                else:
                    txt = txt.replace('---\n', '---\nready: "false"\n', 1)
                if 'blocked_reason:' not in txt[:2000]:
                    txt = txt.replace('---\n', '---\nblocked_reason: "제안 판정 보류: %s"\n' % why.replace('"', "'")[:120], 1)
                f.write_text(txt, encoding='utf-8')
            __import__('queue_transition').move_and_mirror(f, target)
        except Exception as e:
            print('ERR', f.name, e)
    after = counts()
    line = f"{datetime.datetime.now():%F %T} dry={dry} before={before} moved={moved} after={after}"
    print(line)
    if not dry:
        LOG.parent.mkdir(parents=True, exist_ok=True)
        with open(LOG,'a',encoding='utf-8') as fh: fh.write(line+'\n')

if __name__ == '__main__':
    sys.exit(main())
