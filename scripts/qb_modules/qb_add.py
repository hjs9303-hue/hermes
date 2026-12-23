"""Extracted from queue_board.py: cmd_add (explicit _qb namespace, QB_STRANGLER_V1)."""
from __future__ import annotations


# ---------- 261222-106: 입구 린터 3종 (verify_cmd 조각검사 · frontmatter 바이트 · mojibake) ----------
import re as _lint_re

_LINT_FRAG_CMD = _lint_re.compile(r"(?:\bnode\s+--check\b|\bpy_compile\b|\beslint\b)")
_LINT_MOJI = _lint_re.compile(r"ðŸ|Ã[\x80-\xbf]|â€|ï»¿")


def lint_verify_cmd_fragment(verify_cmd):
    """③ verify_cmd 가 '_src/' 조각 단독 문법검사이고 build.py --check 가 없으면 ERR_VERIFY_FRAGMENT."""
    v = str(verify_cmd or "")
    if v and "_src/" in v and _LINT_FRAG_CMD.search(v) and "build.py" not in v:
        return ("ERR_VERIFY_FRAGMENT: verify_cmd 가 '_src/' 조각 단독 문법검사입니다. "
                "build.py --check 를 함께 걸어 주세요: " + v[:120])
    return ""


def lint_verify_cmd_quotes(verify_cmd):
    """261223-CORE-036: verify_cmd 따옴표 문법 사전 검사 — 이스케이프 깨진 명령(\")·미닫힘 따옴표 차단."""
    import shlex as _shlex
    import subprocess as _sp
    v = str(verify_cmd or "").strip()
    if not v:
        return ""
    try:
        toks = _shlex.split(v)
    except ValueError as e:
        return f"ERR_VERIFY_QUOTES: verify_cmd 따옴표 문법 오류({e}) — {v[:120]}"
    if '\\"' in v:
        for t in toks:
            if t.startswith('"') or t.endswith('"'):
                return f"ERR_VERIFY_QUOTES: verify_cmd 이스케이프 깨진 따옴표(\\\") 감지 — {v[:120]}"
    try:
        r = _sp.run(["sh", "-n", "-c", v], capture_output=True, text=True, timeout=3)
        if r.returncode != 0:
            err = (r.stderr or r.stdout or "").strip()[:120]
            return f"ERR_VERIFY_QUOTES: verify_cmd 셸 구문 오류({err}) — {v[:120]}"
    except Exception:
        pass
    return ""


def lint_frontmatter_bytes(text):
    """⑦ BOM·널바이트·미닫힘·1500자 초과를 오류 코드로 돌려준다(조용히 절삭하지 않는다)."""
    t = str(text or "")
    if "\ufeff" in t:
        return "ERR_FM_BOM: BOM(\ufeff) 문자가 있습니다 — UTF-8(BOM 없음)로 다시 저장하세요"
    if "\x00" in t:
        return "ERR_FM_NUL: 널바이트(\x00)가 있습니다"
    if t.startswith("---"):
        if not _lint_re.search(r"(?m)^---\s*$", t[3:]):
            return "ERR_FM_UNCLOSED: frontmatter 여는 --- 의 닫는 --- 가 없습니다"
        _end = t.find("\n---", 3)
        if _end > 0 and _end - 3 > 1500:
            return "ERR_FM_TOO_LONG: frontmatter 가 1500자를 넘습니다(%d자)" % (_end - 3)
    return ""


def lint_mojibake(text):
    """N3: frontmatter/본문에 mojibake(ðŸ 등) 패턴이 있으면 경고 문구를 돌려준다."""
    m = _LINT_MOJI.search(str(text or ""))
    if m:
        return "WARN_MOJIBAKE: 깨진 글자 패턴(%r)이 있습니다 — UTF-8 로 다시 저장하세요" % m.group(0)
    return ""


def cmd_add_impl(_qb, a):
    root = a.root
    if not getattr(a, 'force', False) and (not getattr(a, 'allow_machine_id', False)):
        try:
            import ticket_naming as _tn
            if getattr(a, 'id', ''):
                _ok, _why = _tn.validate_name(a.id)
                if not _ok:
                    _qb.say(f"[명명 규칙] --id '{a.id}' 거부: {_why}. 다음 순번은 python3 ~/.hermes/scripts/ticket_naming.py next <풀네임>")
                    return 2
            _bad = _tn.title_code_prefix(getattr(a, 'title', '') or '')
            if _bad:
                _qb.say(f"[명명 규칙] 제목 앞 축약 코드명 '[{_bad}]' 거부: 풀네임+순번으로 (예: [음악앱-3] ...)")
                return 2
        except Exception:
            pass
    _tid = getattr(a, 'id', None) or ''
    if _tid:
        _hit = _qb._global_id_exists(_tid, root)
        if _hit:
            print(f'🚫 [중복 ID 차단] {_tid} 이미 존재함')
            return 1
    if a.id:
        tid = a.id
    else:
        try:
            from ticket_number import alloc_id as _alloc_id
            tid = _alloc_id(root)
        except Exception:
            tid = _qb.next_ticket_id(root)
    if not a.id and _qb._global_id_exists(tid, root):
        for _try in range(5):
            tid = _qb.next_ticket_id(root)
            if not _qb._global_id_exists(tid, root):
                break
        else:
            print(f'🚫 [중복 ID 차단] 자동 번호 {tid} 가 이미 존재함')
            return 1
    title = a.title.strip()
    _exempt = bool(getattr(a, 'approved', False)) or (getattr(a, 'source', '') or '').strip() in ('지시', 'jiwoo', '승인', 'approved')
    _src = (getattr(a, 'source', '') or 'queue_board add').strip()
    _is_auto_issue = _qb._auto_issue(a, title)
    if _is_auto_issue and (not _exempt):
        try:
            import sys as _s_sg
            _sg_dir = str(_qb.Path.home() / '.hermes/shared/lib')
            if _sg_dir not in _s_sg.path:
                _s_sg.path.insert(0, _sg_dir)
            from slim_gates import allow_ticket_create as _sg_allow
            _sg_ok, _sg_reason = _sg_allow(_src, title)
            if not _sg_ok:
                print(f'🚫 [AUTO_CAP_GATE:{_sg_reason}] 자동 티켓 생성 억제: {title[:60]}')
                return 0
        except Exception:
            pass
    if _is_auto_issue and _qb.re.search('후속|영향도|도움말|인자|입력값\\s*검증|방어', title):
        _pn = len(list((root / '제안함').glob('*.md'))) if (root / '제안함').exists() else 0
        _hn = len(list((root / '보류').rglob('*.md'))) if (root / '보류').exists() else 0
        if _pn >= 20 or _hn >= 80:
            with open(root.parent / '제안_상한_기록.md', 'a', encoding='utf-8') as _lf:
                _lf.write(f'- {_qb.now_iso()} 합침(새 파일 없음, 제안함 {_pn}·보류 {_hn}): {title} / 출처 {_src}\n')
            _qb.say(f'[합침] 반복 후속은 새 파일 없이 대표 기록에 합쳤습니다: {title}')
            return 0
    _gate_scope = _qb.fold_priority(getattr(a, 'priority', None)) > 1 or _is_auto_issue
    if _gate_scope:
        _gate = _qb._adaptive_gate(root, _src)
        _qb._adaptive_gate_log(_src, _gate, root)
        if not _gate['open']:
            _safe_cap = _qb.re.sub('[^\\w가-힣]+', '_', title)[:40].strip('_') or '작업'
            _chain = _qb._is_chain_followup(a, title)
            _where = '기록합침' if _chain else '제안함'
            _pdoc = None
            try:
                if _chain:
                    with open(root.parent / '후속_상한_기록.md', 'a', encoding='utf-8') as _lf:
                        _lf.write(f'- {_qb.now_iso()} 연쇄후속 합침(새 파일 없음): {title} / 출처 {_src}\n')
                    _qb.say(f'[합침] 연쇄 후속은 새 파일 없이 후속 기록에 합쳤습니다: {title}')
                    if not a.no_event:
                        _qb.post_event({'source': 'queue_board', 'to': 'all', 'task': '[합침] 연쇄 후속 새 파일 없이 기록 합침', 'status': 'notice', 'summary': f"{_gate['reason']}. 후속 '{title}'은 기록으로 합쳤습니다."})
                    return 0
                _prop_n = len(list((root / '제안함').glob('*.md'))) if (root / '제안함').exists() else 0
                _hold_n = len(list((root / '보류').rglob('*.md'))) if (root / '보류').exists() else 0
                _repeat = bool(_qb.re.search('후속|영향도|도움말|인자|입력값\\s*검증|방어', title))
                if _prop_n >= 20 or _hold_n >= 80 or (_is_auto_issue and _repeat):
                    with open(root.parent / '제안_상한_기록.md', 'a', encoding='utf-8') as _lf:
                        _lf.write(f'- {_qb.now_iso()} 합침(새 파일 없음, 제안함 {_prop_n}·보류 {_hold_n}): {title} / 출처 {_src}\n')
                    _qb.say(f'[합침] 제안함·보류 상한이라 새 파일 없이 대표 기록에 합쳤습니다: {title}')
                    return 0
                _pdir = root / _where
                _pdir.mkdir(parents=True, exist_ok=True)
                _pdoc = _pdir / f"{_qb.datetime.now().strftime('%Y-%m-%d')}_queue_board_적응형문_{_safe_cap}.md"
                if not _pdoc.exists():
                    _pdoc.write_text(f'# {title}\n\n적응형 문이 닫혀 티켓 대신 {_where}에 저장했습니다(출처 {_src}).\n\n' + f"- 판정: {_gate['kind']}\n- 사유: {_gate['reason']}\n" + f"- 대기: {_gate['wait']}건 · 최근 하루 완료: {_gate['done_24h']}건 · 최근 하루 생성: {_gate['created_24h']}건\n" + f"- 우선순위: {_qb.fold_priority(a.priority)}\n- 우선순위 원표기: {a.priority}\n- 규모: {a.size or '미지정'}\n- 원안 담당: {a.owner}\n" + f"- 자동 발행 여부: {('자동' if _qb._auto_issue else '사람')}\n- 연쇄후속: {('예' if _chain else '아니오')}\n\n" + f"## 내용\n\n{getattr(a, 'content', '')}\n" + ('\n## 합격 기준(DoD)\n- ' + (_qb._dod_one_line(getattr(a, 'dod', '')) or _qb._dod_extract(getattr(a, 'content', ''), title) or _qb._dod_derive(title, getattr(a, 'verify_cmd', ''))) + '\n'), encoding='utf-8')
                _qb.say(f"[{('보류' if _chain else '제안')}] 적응형 문 닫힘({_gate['kind']}): {_gate['reason']} — 대기 대신 {_where}에 저장: {_pdoc.name}")
            except Exception as _e:
                _qb.say(f"[skip] 적응형 문 닫힘({_gate['kind']}): {_gate['reason']} ({_e})")
            if not a.no_event:
                _breaker = _gate['kind'] in ('사고차단기', '폭주차단기')
                _qb.post_event({'source': 'queue_board', 'to': 'all' if _breaker else 'pickle', 'task': f"[{('차단기' if _breaker else '적응형 문')}] {_src} 새 티켓을 만들지 않았습니다", 'status': 'notice', 'summary': f"{_gate['reason']}. 새 티켓 '{title}'은 {_where}에 남겼습니다. " + ('이 출처는 사람이 확인할 때까지 정지 후보입니다.' if _breaker else '대기가 짧아지면 문은 저절로 다시 열립니다.')})
            return 0
    _body_chk = str(getattr(a, 'body', '') or '') + ' ' + str(getattr(a, 'content', '') or '') + ' ' + title
    _files_chk = set(_qb.re.findall('[\\w\\-./]+\\.(?:py|html|js|css|sh|md)', _body_chk))
    _big_size = str(getattr(a, 'size', '') or '').strip() == '큼'
    if (_big_size or len(_files_chk) >= 3) and (not getattr(a, 'force', False)) and (not getattr(a, 'approved', False)):
        _qb.say('[거절] 큰 티켓: 규모가 큼이거나 파일이 3개 이상입니다. 단계별로 쪼개서 발행하세요(한 장에 파일 1~2개, 규모 작음~중간). 각 장은 10분~30분에 끝나야 하고, 부모 번호를 본문에 적으세요. 정말로 쪼갤 수 없는 일이면 --force 를 붙이세요.')
        return 3
    if not _exempt and (not getattr(a, 'id', None)) and (not getattr(a, 'force', False)):
        _cx = _qb._complexity_gate(title, _body_chk)
        if _cx:
            _qb.say(_cx)
            return 4
    safe = _qb.re.sub('[^\\w가-힣]+', '_', title)[:40].strip('_') or '작업'
    _file_arg = _qb.os.path.basename(str(a.file).strip()) if a.file else ''
    _file_arg_target = ''
    if _file_arg and _file_arg.lower().endswith('.md'):
        name = _file_arg
    else:
        name = f'auto_{tid}_{safe}.md'
        if _file_arg:
            _file_arg_target = _file_arg
    _dest_dir = _qb.prework_lane_dir(root) if str(title).strip().startswith('[선작업]') else root / '대기'
    _dest_dir.mkdir(parents=True, exist_ok=True)
    dest = _dest_dir / name
    if dest.exists():
        _qb.say(f'[error] 이미 같은 이름의 티켓이 있습니다: {dest}')
        return 2
    now = _qb.datetime.now().astimezone()
    size = _qb.size_value(getattr(a, 'size', ''))
    if getattr(a, 'size', '') and (not size):
        _qb.say(f"[warn] 규모 '{a.size}' 를 못 읽었습니다. 작음/중간/큼 중 하나로 적어 주세요 (미지정으로 저장).")
    _owner = (a.owner or 'any').lower()
    _rb_own = _qb.retired_who_block(_owner)
    if _rb_own:
        _qb.say(_rb_own.replace('티켓을 가져갈 수 없습니다', '담당으로 지정할 수 없습니다'))
        return 8
    if _owner not in ('any', ''):
        _reason = (getattr(a, 'assign_reason', '') or '').strip()
        if not _reason:
            _qb.say(f"[담당] '{_owner}' 고정에 사유가 없어 any(공용 풀)로 만들었습니다 — 고정하려면 --assign-reason '<사유>' 를 붙이세요(261215-59).")
            _owner = 'any'
    meta = {'id': tid, 'owner': _owner, 'priority': _qb.fold_priority(a.priority), 'status': '대기', 'size': size, 'est': a.est or '30분', 'created': _qb.now_iso(), 'title': title, 'project': _qb.auto_tag_ticket(title, a.content or '', name), 'source': a.source or 'queue_board add', 'intake_sig': 'queue_board_add', 'source_entry': 'queue_board'}
    _intent = str(getattr(a, 'intent_type', '') or '').strip().lower()
    if _intent:
        meta['intent_type'] = _intent
    if str(getattr(a, 'priority', '') or '').strip() not in ('1', '2', '5'):
        meta['priority_raw'] = str(getattr(a, 'priority', '') or '').strip()
    if _file_arg_target and (not meta.get('target_file')):
        meta['target_file'] = _file_arg_target
    _dep_in = str(getattr(a, 'depends_on', '') or '').strip().strip('"\'')
    if _dep_in:
        if _qb.re.match('^(keyring|pickle|muse|hermes|gemini|queing|queuing|nvidia)(_|$|\\d)', _dep_in.lower()):
            _qb.say(f"[차단] depends_on '{_dep_in}' 은 일꾼 이름입니다. 선행 티켓 번호를 적으세요(261219-475).")
            return 5
        _dep_ids_in = _qb._dep_ids(_dep_in)
        if _dep_ids_in:
            meta['depends_on'] = ','.join(_dep_ids_in)
            if meta['depends_on'] != _dep_in:
                _qb.say(f"[입구] depends_on 목록 문자열 정규화: {_dep_in} -> {meta['depends_on']}")
        elif _dep_in.strip('[] \t') in ('', 'none', 'null'):
            pass
        else:
            _qb.say(f"[warn] depends_on '{_dep_in}' 에서 티켓 번호를 못 읽었습니다 — 예: 261221-ABC1 또는 261221-ABC1,261221-DEF2 로 적으세요.")
            meta['depends_on'] = _dep_in
    if getattr(a, 'approved', False):
        meta['ready'] = 'true'
    if (getattr(a, 'assign_reason', '') or '').strip():
        meta['assign_reason'] = a.assign_reason.strip()
    if a.verify_cmd:
        meta['verify_cmd'] = a.verify_cmd
        meta['verify_source'] = '지정'
    else:
        _auto_v = _qb.derive_verify_cmd(title, (a.content or '') + ('\n' + _file_arg_target if _file_arg_target else ''))
        if _auto_v:
            meta['verify_cmd'] = _auto_v
            meta['verify_source'] = '자동'
            _qb.say('[검사] 기본 검사를 자동으로 붙였습니다: ' + _auto_v)
    if meta.get('verify_cmd'):
        meta['verify_level'] = str(_qb.verify_level(meta['verify_cmd']))
    # 261222-106 입구 린터 3종 (롤백: QUEUE_LINTER_OFF=1)
    if not _qb.os.environ.get('QUEUE_LINTER_OFF'):
        _lint_body = str(getattr(a, 'content', '') or '')
        _lerr = lint_frontmatter_bytes(_lint_body)
        if _lerr:
            _qb.say('[린터] ' + _lerr)
            return 9
        _lerr = lint_verify_cmd_fragment(meta.get('verify_cmd') or '')
        if _lerr:
            _qb.say('[린터] ' + _lerr)
            return 10
        _lerr = lint_verify_cmd_quotes(meta.get('verify_cmd') or '')
        if _lerr:
            _qb.say('[린터] ' + _lerr)
            return 11
        _lw = lint_mojibake(_lint_body + ' ' + title)
        if _lw:
            _qb.say('[린터] ' + _lw)
    _recipe = str(getattr(a, 'recipe', '') or '').strip().lower()
    if not _recipe:
        _m = _qb.re.search('(?:recipe|레시피)\\s*[:：]?\\s*(10|[1-9]|custom)', (a.content or '') + ' ' + title, _qb.re.I)
        _recipe = _m.group(1).lower() if _m else ''
    if _recipe:
        meta['recipe'] = _recipe
    if not meta.get('verify_cmd'):
        meta['verify_cmd'] = 'true'
        meta['verify_source'] = '자동기본'
        meta['verify_level'] = '1'
        _qb.say('[입구] verify_cmd 누락 — 기본값 true 부여. 완료 시 증거 기록 필수.')
    if _recipe not in [str(i) for i in range(1, 11)] + ['custom']:
        meta['recipe'] = 'custom'
        _qb.say('[입구] recipe 누락 — 기본값 custom 부여.')
    _dod_raw = str(getattr(a, 'dod', '') or '').strip()
    _dod = _qb._dod_one_line(_dod_raw)
    if _dod_raw and (not _dod) and (not _exempt) and (not getattr(a, 'force', False)):
        _qb.say("[차단] 입구 관문(261220-COLLAB3): --dod 가 비었거나 자리표시자입니다 — 1줄 합격 기준을 적어 다시 발행하세요. 예: --dod '검사 통과 + 증거 기록'")
        return 7
    if _dod:
        meta['dod'] = _dod
        meta['dod_source'] = '지정'
    else:
        _dod_body = _qb._dod_extract(a.content or '', title)
        if _dod_body:
            meta['dod'] = _dod_body
            meta['dod_source'] = '본문추출'
        else:
            meta['dod'] = _qb._dod_derive(title, meta.get('verify_cmd'))
            meta['dod_source'] = '자동'
            _qb.say('[입구] 합격 기준(DoD) 누락 — 자동 부착: ' + meta['dod'] + " (더 정확히 하려면 --dod '1줄 합격 기준' 을 붙이세요)")
    if not _exempt and (not getattr(a, 'force', False)):
        _missing = []
        if not meta.get('verify_cmd'):
            _missing.append('verify_cmd')
        if _recipe not in [str(i) for i in range(1, 11)] + ['custom']:
            _missing.append('recipe(1~10/custom)')
        if _missing:
            _qb.say('[차단] 입구 관문(261219-482): ' + ', '.join(_missing) + ' 누락 — --verify-cmd 와 --recipe 1~10/custom 을 붙여 다시 발행하세요.')
            return 6
    if not meta.get('tier'):
        _ts = title + ' ' + (a.content or '')[:600]
        _heavy_kw = _qb.re.search('모듈\\s*분리|대규모|재설계|마이그레이션|설치|인증|비밀|결제|삭제|전면\\s*전환', _ts)
        _light_kw = _qb.re.search('조사|검수|정리|요약|목록|색인|매핑|대조|가이드|규칙|문서|라벨|오탈자|표기|확인', _ts)
        if not _heavy_kw and (_light_kw or str(getattr(a, 'size', '') or '').upper() == 'S'):
            meta['tier'] = 'light'
        elif _heavy_kw:
            meta['tier'] = 'heavy'
        else:
            meta['tier'] = 'normal'
    if not meta.get('stage'):
        meta['stage'] = '실행' if meta.get('tier') == 'light' else '선작업'
    if not meta.get('target_file'):
        _s = title + ' ' + (a.content or '')[:1500]
        _hits = []
        for _fn in ('music.html', 'shift.html', 'index.html', 'collab.html', 'invest.html', 'study.html', 'aptech.html', 'life.html', 'news2.html', 'queue_board.py', 'factory_supervisor.py'):
            if _fn in _s:
                _hits.append(_fn)
        if not _hits:
            for _kws, _fn in ((('뮤직', 'MuseWave', '음악앱'), 'music.html'), (('교번',), 'shift.html'), (('투자앱', '투자'), 'invest.html'), (('공부앱', '공부방'), 'study.html'), (('협업관제',), 'collab.html'), (('앱테크',), 'aptech.html'), (('대시보드', '메인 홈'), 'index.html')):
                if any((k in _s for k in _kws)):
                    _hits.append(_fn)
                    break
        if _hits:
            meta['target_file'] = ', '.join(_hits[:3])
    if meta.get('target_file'):
        _tf_parts = [x.strip() for x in str(meta['target_file']).split(',') if x.strip()]
        _tf_new = []
        _tf_miss = []
        for _tf_x in _tf_parts:
            _tf_got = _qb._resolve_target_name(_tf_x)
            if _tf_got:
                _tf_new.append(_tf_got)
            else:
                _tf_new.append(_tf_x)
                if not _qb.os.path.exists(_qb.os.path.expanduser(_tf_x)) and (not _qb.os.path.exists(_tf_x)):
                    _tf_miss.append(_tf_x)
        if _tf_new:
            meta['target_file'] = ', '.join(_tf_new)
        if _tf_miss:
            _qb.say(f"[warn] files/target_file 오기입 의심: {', '.join(_tf_miss)} 실제 파일 없음 — 철자·경로를 확인해 files:/target_file: 값을 고치세요.")
    _body_files626 = _qb._body_target_files(a.content or '')
    for _bf626 in _body_files626:
        if not _qb._resolve_target_name(_bf626) and (not _qb.os.path.exists(_qb.os.path.expanduser(_bf626))):
            _qb.say(f"[warn] files 오기입 의심: '{_bf626}' 실제 파일 없음 — 철자·경로를 확인해 files:/target_file: 값을 고치세요.")
    if _body_files626 and (not meta.get('files')) and (not meta.get('target_file')):
        meta['target_file'] = ', '.join(_body_files626[:3])
    if not meta.get('depends_on') and meta.get('target_file') and ('모듈 분리' not in title):
        _mod_map = {'index.html': ('index_src', '261218-9942'), 'collab.html': ('collab_src', '261218-9943'), 'aptech.html': ('aptech_src', '261218-9944'), 'study.html': ('study_src', '261218-9945')}
        _dash = _qb.Path('/home/fred9303/.hermes/services/runtime/dashboard')
        for _hf, (_sd, _mid) in _mod_map.items():
            if _hf in str(meta['target_file']) and (not list((_dash / _sd / 'modules').glob('*.js'))):
                meta['depends_on'] = _mid
                break
    if not meta.get('chain') and (not title.startswith(('[후속]', '[선작업]'))):
        _ct = _qb.re.sub('[|;"\\n\\r]+', ' ', title).strip()[:80]
        meta['chain'] = _qb.chain_line_for(_ct, title, a.content or '', meta.get('target_file') or '')
    lines = ''.join((f'{k}: "{v}"\n' if k not in ('priority',) and (not str(v).isdigit()) else f'{k}: {v}\n' for k, v in meta.items()))
    body = a.content or f'# {title}\n'
    if meta.get('dod') and '합격 기준(DoD)' not in body:
        body = body.rstrip() + '\n\n## 합격 기준(DoD)\n- ' + meta['dod'] + '\n'
    try:
        _rmap = _qb.Path('/mnt/nas_10tb/hermes/04_에이전트_협업/공유/조사지도')
        _hits = []
        if _rmap.is_dir():
            _words = {w for w in _qb.re.findall('[가-힣]{2,}', title) if len(w) >= 2}
            for _f in sorted(_rmap.glob('*.md')):
                if _f.name == 'INDEX.md':
                    continue
                _t = _f.read_text(encoding='utf-8', errors='ignore')
                if _words and len(_words & set(_qb.re.findall('[가-힣]{2,}', _t))) >= 2:
                    _head = _t.strip().splitlines()[0].lstrip('# ').strip()
                    _res = next((l.split('결론:', 1)[1].strip() for l in _t.splitlines() if '결론:' in l), '')
                    _hits.append(f'- {_head}: {_res} ({_f.name})')
        _sec = '\n## 조사지도 참조\n' + ('\n'.join(_hits[:4]) if _hits else '- 해당 없음 — 이번이 신규 조사다. 끝나면 조사지도에 한 장 남긴다.')
        body = body + _sec
    except Exception:
        pass
    if not getattr(a, 'force', False):
        _ok, _why = _qb._intake_gate(root, tid, title, body, a.source or '', a.no_event)
        if not _ok:
            _qb.say(f'[거름망] {tid} 생성 거절 — {_why}')
            _qb._intake_reject(root, tid, title, _why, _qb._intake_targets(title, body), a.source or '')
            return 0
    _approved, _reason = (True, 'approved') if getattr(a, 'approved', False) else _qb._status_based_approval(meta, root)
    if not _approved:
        meta['gate_reason'] = _reason
        meta['ready'] = 'false'
        lines = ''.join((f'{k}: "{v}"\n' if k not in ('priority',) and (not str(v).isdigit()) else f'{k}: {v}\n' for k, v in meta.items()))
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(f'---\n{lines}---\n\n{body}\n\n완료할 때는 진행 기록에 원인, 과정, 결과, 확인 방법, 다시 쓸 것, 실패 모양, 증거 자리 다섯 줄을 적어야 합니다. 하나라도 빠지면 완료로 닫히지 않습니다.\n\n## 완료 기록 양식\n- 원인: \n- 과정: \n- 결과: \n- 검증(방법·증거 자리): \n- 교훈/실패 모양: \n\n## 진행 기록\n- {_qb.now_iso()} queue_board: 티켓 생성 (승인 대기: {_reason})\n', encoding='utf-8')
        _qb._mirror_after_move(dest)
        _qb.say(f'[{tid}] 대기 티켓 생성 → {dest} (승인 대기: {_reason})')
        return 0
    dest.parent.mkdir(parents=True, exist_ok=True)
    dest.write_text(f'---\n{lines}---\n\n{body}\n\n완료할 때는 진행 기록에 원인, 과정, 결과, 확인 방법, 다시 쓸 것, 실패 모양, 증거 자리 다섯 줄을 적어야 합니다. 하나라도 빠지면 완료로 닫히지 않습니다.\n\n## 완료 기록 양식\n- 원인: \n- 과정: \n- 결과: \n- 검증(방법·증거 자리): \n- 교훈/실패 모양: \n\n## 진행 기록\n- {_qb.now_iso()} queue_board: 티켓 생성\n', encoding='utf-8')
    _qb._mirror_after_move(dest)
    if not a.no_event:
        _ev_to = meta['owner']
        _ev_task = f'[{tid}] 새 티켓: {title}'
        if str(meta.get('tier') or '') == 'light':
            _ev_to = '지원팀'
            _ev_task = f'[#지원] [{tid}] 가벼운 티켓: {title}'
        _qb.post_event({'source': 'queue_board', 'to': _ev_to, 'task': _ev_task, 'status': 'assigned', 'summary': f'백로그_큐/대기/{name}'})
    _qb._store_sync(tid, '대기', meta['owner'], 'add', title)
    n = _qb.register_number_map(root, tid, f'대기/{name}', title)
    _qb.say(f'[{tid}] 대기 티켓 생성 → {dest}' + (f' · 번호매핑 #{n}' if n else ''))
    _qb.suggest_similar_lessons(title, body)
    return 0
