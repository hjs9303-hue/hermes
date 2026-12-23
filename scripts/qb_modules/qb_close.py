"""Extracted from queue_board.py: _close (explicit _qb namespace, QB_STRANGLER_V1)."""
from __future__ import annotations
import os as _os
import re as _re
from pathlib import Path as _Path


def _check_lesson_quality(body: str, summary: str = ""):
    """완료 교훈 3요소(원인·바꾼것·재사용, 20자+) 검사. (ok, missing, total_len)"""
    txt = (body or "") + "\n" + (summary or "")
    cleaned_lines = [
        ln for ln in txt.splitlines()
        if "〔자동 채움〕" not in ln and "[자동 채움]" not in ln
    ]
    ctext = "\n".join(cleaned_lines)

    def _extract(patterns):
        vals = []
        for pat in patterns:
            for m in _re.finditer(pat, ctext, _re.M):
                v = (m.group(1) or "").strip()
                if v and v not in ("-", "없음", "미확인"):
                    vals.append(v)
        return " ".join(vals).strip()

    cause = _extract([r"^\s*[-*·]?\s*원인\s*[:：]\s*(.+)$"])
    changed = _extract([r"^\s*[-*·]?\s*(?:바꾼\s*것|바꾼것|고친\s*것|과정|결과)\s*[:：]\s*(.+)$"])
    reuse = _extract([r"^\s*[-*·]?\s*(?:재사용|다시\s*쓸\s*것|교훈(?:\s*한\s*줄)?)\s*[:：]\s*(.+)$"])
    missing = []
    if not cause:
        missing.append("원인")
    if not changed:
        missing.append("바꾼것")
    if not reuse:
        missing.append("재사용")
    total_len = len((cause + changed + reuse).strip())
    return (not missing and total_len >= 20), missing, total_len


def _check_cited_evidence_paths(_qb, meta: dict, body: str, summary: str = ""):
    """인용 증거 경로 exists() + size>0 검증. (ok, bad_list)"""
    refs = []
    seen = set()
    for src in (body or "", summary or ""):
        for m in _re.finditer(r"^\s*[-*·]?\s*(?:증거\s*자리|증거|evidence)\s*[:：]\s*(.+)$", src, _re.M | _re.I):
            raw = (m.group(1) or "").strip()
            if not raw or "〔자동 채움〕" in raw or "[자동 채움]" in raw:
                continue
            for tok in _re.split(r"[,;\s]+", raw):
                tok = tok.strip().strip("'\"`()[]")
                if not tok or tok in ("-", "없음", "미확인", "해당없음"):
                    continue
                if tok.startswith(("http://", "https://")):
                    continue
                if ("/" in tok or tok.startswith("~") or _re.search(r"\.[a-zA-Z0-9]{1,5}$", tok)) and tok not in seen:
                    seen.add(tok)
                    refs.append(tok)
    for key in ("증거 자리", "증거_자리", "증거", "evidence", "evidence_path"):
        val = str(meta.get(key) or "").strip()
        if val and not val.startswith(("http://", "https://")) and val not in seen:
            if "/" in val or val.startswith("~") or _re.search(r"\.[a-zA-Z0-9]{1,5}$", val):
                seen.add(val)
                refs.append(val)
    bad = []
    for ref in refs:
        p = _Path(_os.path.expanduser(ref))
        if not p.exists():
            # 261223-CORE-062: 상대경로는 ~/.hermes 기준 즉시 확인 후 없을 때만 _gate_find_file 호출 (NAS walk 방지)
            _hh_cand = _Path.home() / ".hermes" / ref.lstrip("./")
            if _hh_cand.exists():
                p = _hh_cand
            else:
                found = None
                try:
                    _gf = getattr(_qb, "_gate_find_file", None)
                    if callable(_gf):
                        found = _gf(ref)
                except Exception:
                    found = None
                if found is None or not found.exists():
                    bad.append(f"{ref}(확인불가)")
                    continue
                p = found
        try:
            if not p.is_dir() and p.stat().st_size <= 0:
                bad.append(f"{ref}(0바이트)")
        except OSError:
            bad.append(f"{ref}(확인불가)")
    return (len(bad) == 0), bad


def _handoff3_text(_qb, meta, body, summary, who):
    """완료 티켓에서 3줄 인수인계를 뽑는다(## 인수인계(3줄) 절 → 없으면 요약 첫 3문장)."""
    import re as _re
    m = _re.search(r"##\s*인수인계\(3줄\)(.*?)(?=\n##\s|\Z)", body or "", _re.S)
    if m:
        lines = [x.strip() for x in m.group(1).strip().splitlines() if x.strip()]
        if lines:
            return lines[:3]
    s = _re.sub(r"\s+", " ", summary or "").strip()
    if not s:
        return []
    parts = [x.strip() for x in _re.split(r"(?<=[.。!?])\s+", s) if x.strip()]
    return parts[:3] if parts else [s[:200]]


def _propagate_handoff3(_qb, root, meta, body, summary, who):
    """261220-924 (3): 선행→후속 3줄 인수인계 — depends_on 에 이 티켓을 건 대기 티켓 본문에 첨부."""
    try:
        tid = str(meta.get("id") or "")
        if not tid:
            return []
        lines = _handoff3_text(_qb, meta, body, summary, who)
        if not lines:
            return []
        wait = root / "대기"
        if not wait.exists():
            return []
        hit = []
        block = "\n\n## 인수인계(3줄) — %s\n" % tid + "\n".join("- " + x[:200] for x in lines) + "\n"
        for p2 in wait.glob("*.md"):
            try:
                raw = p2.read_text(encoding="utf-8")
            except Exception:
                continue
            if "## 인수인계(3줄) — %s" % tid in raw:
                continue
            if tid not in raw[:1500]:
                continue
            if ("depends_on" not in raw[:1500]) and ("waiting_for" not in raw[:1500]):
                continue
            try:
                with open(p2, "a", encoding="utf-8") as f:
                    f.write(block)
                hit.append(p2.name)
            except Exception:
                pass
        return hit
    except Exception:
        return []


def _close_impl(_qb, a, status, verb):
    root = a.root
    p, meta = _qb.find_ticket(root, a.id)
    if not p:
        _qb.say(f'[error] {a.id} 티켓을 대기/·진행중/에서 찾지 못했습니다.')
        return 2
    who = (a.who or meta.get('claimed_by') or meta.get('owner') or 'keyring').lower()
    files = [x.strip() for x in (a.files or '').split(',') if x.strip()]
    # 2026-12-22 keyring_4: strangle 분리 뒤 _hold 이름이 모듈 전역에 없어 block/release 가
    # NameError 로 죽었다. _five 와 같이 _qb(원 모듈)에서 가져온다.
    _hold = getattr(_qb, '_hold', None)
    _verified_at = ''
    _verify_level = 0
    _verify_cmd_str = ''
    _verify_baseline_note = ''
    if status == 'done':
        _elapsed = _qb._elapsed_since_claim(meta)
        _floor = _qb._too_quick_floor(meta)
        if _elapsed is not None and _elapsed < _floor:
            _qb.append_log(p, f'{who}: 빠른 완료 {_elapsed:.0f}초 — 시간으로는 막지 않고 증거로 판정')
            _vcmd = _qb.get_verify_cmd(meta, _qb.parse(p)[1]) or _qb.derive_verify_cmd(str(meta.get('title') or ''), _qb.parse(p)[1])
            if not _qb._too_quick_exempt(meta, _qb.parse(p)[1]) and (not _qb.is_behavioral_verify(_vcmd)):
                return _qb._reject_too_quick(root, p, meta, who, _elapsed, _floor)
        _five = getattr(_qb, '_five', None)
        if _five is None:
            _qb.say('[다섯 가지 검사] 검사 모듈을 못 불러왔습니다 — 검사 없이 완료합니다(막지 않음)')
            _missing = []
        else:
            _missing = _five.missing_five(meta, _qb.parse(p)[1], summary=a.summary or '', files=a.files or '')
        if _missing:
            try:
                _newbody, _filled = _five.autofill_five(meta, _qb.parse(p)[1], summary=a.summary or '', files=a.files or '')
                if _filled:
                    meta['five_autofilled'] = ', '.join(_filled)
                    _qb.write_fm(p, meta, _newbody)
                    _qb.append_log(p, f"{who}: 다섯 줄 자동 채움(막지 않음) — {', '.join(_filled)}")
                    _qb.say(f"  · 기록이 비어 있어 자동으로 채웠습니다: {', '.join(_filled)}")
            except Exception as _e:
                _qb.append_log(p, f'{who}: 자동 채움 실패(완료는 계속) — {_e}')
        g_ok, g_why = _qb.run_gate(p, meta, _qb.parse(p)[1], who, a.files or '', disabled=getattr(a, 'no_gate', False), summary=a.summary or '')
        if not g_ok:
            _qb.say('=' * 66)
            _qb.say(f"[게이트 실패] [{meta.get('id', '?')}] {p.name} — 완료로 옮기지 않았습니다")
            _qb.say(f'  이유: {g_why}')
            _is_app_qa_miss = (
                '자동 렌더·클릭 검수 통과 증거가 없습니다' in str(g_why or '')
                or '배포 전 0원 UI 게이트 통과 영수증이 없습니다' in str(g_why or '')
            )
            if _is_app_qa_miss:
                _qb.say('  → 화면 2단 검수(app_deep_qa.py <앱> --force && pre_deploy_ui_gate.py --app <앱>)를 순서대로 돌린 뒤 같은 자리에서 다시 done 하세요. (벌점·타인 재배정 없음)')
                _qb.say('  → 정말 검사가 필요 없으면 --no-gate 또는 티켓에 gate: off')
                _qb.say('=' * 66)
                _qb.append_log(p, f'{who}: 화면 검수·게이트 영수증 누락 — 현재 자리 유지(벌점·재배정 없음) · {g_why[:160]}')
                return 4
            _qb.say('  → 산출물·변경 파일을 갖춘 뒤 다시 done 하세요. (거짓 완료 차단)')
            _qb.say('  → 정말 검사가 필요 없으면 --no-gate 또는 티켓에 gate: off')
            _qb.say('=' * 66)
            _qb.append_log(p, f'{who}: 검증 게이트 실패 — {g_why[:160]}')
            if not a.no_event:
                _qb.post_event({'source': who, 'to': 'pickle', 'task': f"[{meta.get('id', '?')}] 게이트 실패로 완료 보류: {p.stem}", 'status': 'failed', 'summary': g_why[:600]})
            _qb.record_fake_completion_lesson(p, f'가짜 완료 차단(게이트): {g_why}')
            _qb.note_fake_completion(who, f'가짜 완료 차단(게이트): {g_why}', p, announce=not a.no_event, root=root)
            _rw = _qb.handoff_fake_rework(p, meta, _qb.parse(p)[1], who, f'가짜 완료 차단(게이트): {g_why}', root=root, announce=not a.no_event)
            if _rw:
                _qb.note_rework_turn(_rw['taker'])
            return 4
        if g_why and '경고' in g_why:
            _qb.say(f'[게이트 통과·경고] {g_why}')
        if _os.getenv('EVIDENCE_CHECK_V1', '1') != '0' and (not getattr(a, 'no_gate', False)):
            _ev_ok, _ev_bad = _check_cited_evidence_paths(_qb, meta, _qb.parse(p)[1], summary=a.summary or '')
            if not _ev_ok:
                _ev_why = '인용 증거 경로 실물 검증 실패(EVIDENCE_CHECK_V1): ' + ', '.join(_ev_bad[:5])
                _qb.say(f"[증거 실물 검증 실패] [{meta.get('id', '?')}] {p.name} — {_ev_why}")
                _qb.append_log(p, f'{who}: {_ev_why[:200]}')
                return 4
        _lesson_warn_flag = ''
        if _os.getenv('LESSON_GATE_V1', '1') != '0':
            _lok, _lmiss, _llen = _check_lesson_quality(_qb.parse(p)[1], summary=a.summary or '')
            if not _lok:
                _lesson_warn_flag = 'LESSON_EMPTY'
                _lmsg = f"[LESSON_EMPTY] 완료 교훈 3요소(원인·바꾼것·재사용, 20자+) 미달 (누락={','.join(_lmiss) or '-'}, 길이={_llen}자) — 경고만(완료는 계속)"
                _qb.say(_lmsg)
                _qb.append_log(p, f'{who}: {_lmsg}')
        ok, cmd, rc, out = _qb.run_verify(p, meta, _qb.parse(p)[1], a.verify_timeout, summary=a.summary or '', files=a.files or '')
        if not ok:
            _bl_pats = _qb._verify_baseline_patterns(getattr(a, 'verify_baseline', ''), meta.get('verify_baseline'))
            if _bl_pats:
                _bl_known, _bl_new = _qb._verify_baseline_classify(out, _bl_pats)
                if _bl_known and (not _bl_new) and (rc not in (2, 125, 126)):
                    _verify_baseline_note = '전부터 있던 실패 %d건만 남음(경고로 낮춤): %s' % (len(_bl_known), ' / '.join(_bl_known)[:200])
                    _qb.say('[검증 경고·PROP-625] ' + _verify_baseline_note)
                    _qb.append_log(p, f'{who}: {_verify_baseline_note} — 완료 차단 안 함')
                    ok = True
                else:
                    _qb.say('[검증 구분·PROP-625] 전부터 있던 실패 %d건 · 이번 변경 탓 후보 %d건' % (len(_bl_known), len(_bl_new)))
                    for _ln in _bl_new[:10]:
                        _qb.say('  · 새 실패 후보: ' + _ln[:200])
                    _qb.append_log(p, f'{who}: verify 실패 구분 — 아는 실패 {len(_bl_known)}건, 새 실패 후보 {len(_bl_new)}건')
        if not ok:
            _qb.say('=' * 66)
            _qb.say(f"[검증 실패] [{meta.get('id', '?')}] {p.name} — 완료로 옮기지 않았습니다 (rc={rc})")
            _qb.say(f'  명령: {cmd}')
            if out:
                _qb.say('  출력:')
                for line in out.splitlines()[:40]:
                    _qb.say('    ' + line)
            _qb.say('  → 산출물/경로를 고친 뒤 다시 done 하세요. (거짓 완료 차단)')
            _qb.say('=' * 66)
            _qb.append_log(p, f'{who}: verify_cmd 실패(rc={rc}) — 완료 차단, {cmd[:160]}')
            try:
                _vt = p.read_text(encoding='utf-8', errors='ignore')
                if '## verify 실패 메모' not in _vt:
                    _vb = '\n\n## verify 실패 메모\n- 거절 이유: verify_cmd 가 rc=%s 로 실패해 완료가 막혔습니다.\n- 명령: %s\n- 출력(앞부분): %s\n- 고칠 곳: 산출물 경로/명령을 맞춘 뒤 다시 done 하세요.\n' % (rc, cmd[:200], (out or '')[:300].replace('\n', ' '))
                    p.write_text(_vt + _vb, encoding='utf-8')
            except Exception:
                pass
            if not a.no_event:
                _qb.post_event({'source': who, 'to': 'pickle', 'task': f"[{meta.get('id', '?')}] 검증 실패로 완료 보류: {p.stem}", 'status': 'failed', 'summary': (out or f'rc={rc}')[:600]})
            if rc == 126:
                _qb.append_log(p, f'{who}: 검사 없어 보강 대기로 돌림 — 검사 명령을 붙인 뒤 다시 완료하세요')
                _wait = _qb.wait_lane_dir(root, meta)
                _qb._transition_move(p, _wait / p.name, meta, _qb.parse(p)[1], {'status': '대기', 'claimed_by': '', 'owner': _qb._designated_owner(meta) or 'any', 'verify_level': '0', 'verify_result': '보강 필요(검사 없음)'})
                _qb.say('[보강 대기] 검사 명령이 없어 완료로 닫지 않고 대기로 돌렸습니다')
                return 3
            if rc in (2, 125):
                _qb.say(f'[검증 도구 오류] verify_cmd 자체가 실행되지 않았습니다(rc={rc}) — 벌칙 없이 보류')
                if not a.no_event:
                    _qb.post_event({'source': who, 'to': 'pickle', 'task': f"[{meta.get('id', '?')}] 검증 명령 고장(rc={rc}): {p.stem}", 'status': 'failed', 'summary': f'verify_cmd가 실행되지 않아 완료를 보류했습니다(rc={rc}). 명령을 고쳐야 합니다: {cmd[:300]}'})
                return 3
            _qb.record_fake_completion_lesson(p, f'가짜 완료 차단(검증 rc={rc}): {cmd}')
            _qb.note_fake_completion(who, f'가짜 완료 차단(검증 rc={rc}): {cmd}', p, announce=not a.no_event, root=root)
            _rw = _qb.handoff_fake_rework(p, meta, _qb.parse(p)[1], who, f'가짜 완료 차단(검증 rc={rc}): {cmd}', root=root, announce=not a.no_event)
            if _rw:
                _qb.note_rework_turn(_rw['taker'])
            return 3
        if cmd:
            _verify_cmd_str = cmd
            _verify_level = _qb.verify_level(cmd)
            _qb.say(('[검증 경고 통과·PROP-625] ' if _verify_baseline_note else '[검증 통과] ') + f'{_qb._VERIFY_LEVEL_WORD[_verify_level]} · {cmd}')
            _verified_at = _qb.now_iso()
            _qb.append_log(p, f'{who}: 검사 결과 통과({_qb._VERIFY_LEVEL_WORD[_verify_level]}) — {cmd}')
            if _verify_level <= 1 and (not getattr(a, 'no_gate', False)):
                _qb.append_log(p, f'{who}: 1단 검사뿐이라 완료 대신 보강 대기로 돌림 — 티켓 머리의 검사 명령을 실행하거나 화면 응답을 보는 검사로 고쳐 주세요')
                _wait = _qb.wait_lane_dir(root, meta)
                _qb._transition_move(p, _wait / p.name, meta, _qb.parse(p)[1], {'status': '대기', 'claimed_by': '', 'owner': _qb._designated_owner(meta) or 'any', 'verify_level': str(_verify_level), 'verify_result': '보강 필요(1단 검사뿐)'})
                _qb._store_sync(meta.get('id') or a.id, '대기', who, '보강 대기', meta.get('title') or p.stem)
                if not a.no_event:
                    _qb.post_event({'source': who, 'to': 'all', 'task': f"[{meta.get('id', '?')}] 보강 대기로 돌렸습니다: {p.stem}", 'status': 'notice', 'summary': '파일이 있는지만 보는 검사뿐이라 완료로 닫지 않았습니다. 실제로 실행하거나 화면 응답을 보는 검사를 붙인 뒤 다시 완료해 주세요.'})
                _qb.say(f"[{meta.get('id', '?')}] 1단 검사뿐이라 완료 대신 보강 대기(대기/)로 돌렸습니다.")
                return 9
        # 261222-109: 가짜 완료(변경 파일 0건·verify 빈 출력) 거절 — 롤백 GATE_DONE_RECEIPT_V1=0
        if status == 'done' and _os.getenv('GATE_DONE_RECEIPT_V1', '1') != '0' and (not getattr(a, 'no_gate', False)):
            try:
                import queue_board_verify as _qbv
                _gr_ok, _gr_why = _qbv.gate_done_receipt(meta, _qb.parse(p)[1], a.files or '', out,
                                                          cmd or '', _verify_level)
            except Exception as _e:
                _gr_ok, _gr_why = True, ''
            if not _gr_ok:
                _qb.say('=' * 66)
                _qb.say(f"[가짜 완료 차단] [{meta.get('id', '?')}] {p.name} — 완료로 옮기지 않았습니다")
                _qb.say('  이유: ' + _gr_why)
                _qb.say('  → 실제 변경 파일·실행 결과를 갖춘 뒤 다시 done 하세요. (261222-109)')
                _qb.say('  → 정말 필요 없으면 --no-gate 또는 티켓에 gate: off, 또는 GATE_DONE_RECEIPT_V1=0')
                _qb.say('=' * 66)
                _qb.append_log(p, f'{who}: 가짜 완료 차단(done receipt) — {_gr_why[:200]}')
                if not a.no_event:
                    _qb.post_event({'source': who, 'to': 'pickle', 'task': f"[{meta.get('id', '?')}] 가짜 완료 차단(261222-109): {p.stem}", 'status': 'failed', 'summary': _gr_why[:600]})
                return 4
    _hold_vals = {}
    if status != 'done':
        if _hold is None:
            _qb.say('[보류 세 칸 검사] 검사를 불러오지 못해 보류로 옮기지 않았습니다.')
            return 6
        _txt = p.read_text(encoding='utf-8', errors='ignore')
        _reason = getattr(a, 'reason', '') or a.summary or ''
        _miss = _hold.missing(_txt, reason=_reason, decision_owner=getattr(a, 'decision_owner', '') or '', resume_after=getattr(a, 'resume_after', '') or '')
        if _hold.LABELS['resume_after'] in _miss:
            a.resume_after = (_qb.datetime.now().date() + _qb.timedelta(days=7)).isoformat()
            try:
                _qb.append_log(p, f'{who}: 다시 볼 날짜가 없어 오늘+7일({a.resume_after})로 적음')
            except Exception:
                pass
            _miss = _hold.missing(_txt, reason=_reason, decision_owner=getattr(a, 'decision_owner', '') or '', resume_after=a.resume_after)
        if _miss:
            _av, _filled = _hold.autofill(_txt, reason=_reason, decision_owner=getattr(a, 'decision_owner', '') or '', resume_after=getattr(a, 'resume_after', '') or '')
            if not getattr(a, 'decision_owner', ''):
                a.decision_owner = _av.get('decision_owner') or ''
            if not getattr(a, 'resume_after', ''):
                a.resume_after = _av.get('resume_after') or ''
            if not _reason:
                _reason = _av.get('blocked_reason') or ''
            _qb.say('  · 보류 세 칸을 자동으로 채웠습니다(막지 않음): %s' % ', '.join(_filled))
            _qb.append_log(p, f"{who}: 보류 세 칸 자동 채움(막지 않음) — {', '.join(_filled)}")
            _miss = []
        if not a.summary:
            a.summary = _reason
        _hold_vals = _hold.values(_txt, reason=_reason, decision_owner=getattr(a, 'decision_owner', '') or '', resume_after=getattr(a, 'resume_after', '') or '')
    _vnote = ''
    if status == 'done':
        if _verified_at:
            _vnote = ' · 검사 결과 통과(%s) · %s' % (_qb._VERIFY_LEVEL_WORD[_verify_level], _verify_cmd_str or '')
        else:
            _vnote = ' · 검사 결과 없음(사유: %s)' % ((out or '').strip()[:120] or '사유 없음')
    _needs_restart = status == 'done' and str(meta.get('needs_restart') or '').strip().lower() in ('true', '1', 'yes', 'on')
    _done_status = '재시작 대기' if _needs_restart else ('완료' if status == 'done' else '대기')
    _qb.append_log(p, f"{who}: {verb} — {a.summary or ''}{_vnote}".rstrip(' —'))
    _fm_upd = {'status': _done_status, f"{('completed' if status == 'done' else 'blocked')}_at": _qb.now_iso()}
    if status == 'done' and _lesson_warn_flag:
        _fm_upd['lesson_gate'] = _lesson_warn_flag
    if status != 'done':
        _fm_upd.update({'ready': 'false', 'claimed_by': ''})
    try:
        _owner_who = _qb._norm_who(meta.get('owner') or '')
        _claim_who = _qb._norm_who(meta.get('claimed_by') or '')
        if status == 'done' and _owner_who and (_owner_who != 'any') and (who != _owner_who):
            _fm_upd['completed_by'] = who
            if not _claim_who:
                _fm_upd['completion_note'] = f"주인 {meta.get('owner')} 와 다른 {who} 가 닫음 · claimed_by 비어 있었음"
                _qb.append_log(p, f"{who}: 주인({meta.get('owner')})과 다른 사람이 완료 — claimed_by 빈 상태 기록 남김")
    except Exception:
        pass
    if _verified_at:
        _fm_upd['verified_at'] = _verified_at
        _fm_upd['verify_level'] = str(_verify_level)
        _fm_upd['verify_result'] = '전부터 있던 실패만(경고)' if _verify_baseline_note else '통과'
        if _verify_baseline_note:
            _fm_upd['verify_baseline_result'] = _verify_baseline_note[:200]
        if _verify_cmd_str:
            _fm_upd['verify_cmd'] = _verify_cmd_str.replace('\n', ' ').strip()
        _fm_upd['recheck_after'] = (_qb.datetime.now().astimezone() + _qb.timedelta(hours=24)).replace(microsecond=0).isoformat()
    elif status == 'done':
        _fm_upd['verify_level'] = '0'
        _fm_upd['verify_result'] = '검사 없음'
    _fm_upd.update(_hold_vals)
    if status == 'done':
        _started = str(meta.get('started_at') or meta.get('claimed_at') or '').strip()
        if _started:
            _fm_upd['started_at'] = _started
        _dur = _qb._duration_min_since(meta)
        if _dur is not None:
            _fm_upd['duration_min'] = _dur
        try:
            _fm_upd['used_research_map'] = 'true' if _qb._research_map_used(_qb.parse(p)[1]) else 'false'
        except Exception:
            _fm_upd['used_research_map'] = 'false'
    _qb.write_fm(p, meta, _qb.parse(p)[1], _fm_upd)
    if status == 'done':
        _done_root = root / '완료'
        _known_dirs = {d.name for d in _done_root.iterdir() if d.is_dir()} if _done_root.exists() else set()
        _proj = (meta.get('project') or '').strip()
        if _proj not in _known_dirs:
            _proj = _qb.done_project_of(p.name, meta.get('title') or '')
        _fm_upd['project'] = _proj
        try:
            _qb.record_last_project(who, _proj, meta.get('id') or a.id)
        except Exception:
            pass
        _cur_meta, _cur_body = _qb.parse(p)
        _qb.write_fm(p, _cur_meta, _cur_body, {'project': _proj})
        dest_dir = _done_root / _proj
        dest_dir.mkdir(parents=True, exist_ok=True)
    else:
        dest_dir = _qb.wait_lane_dir(root, meta)
    _qb._transition_move(p, dest_dir / p.name)
    _qb._store_sync(meta.get('id') or a.id, _done_status, a.who or meta.get('claimed_by') or meta.get('owner'), 'close', meta.get('title') or p.stem)
    _qb._status_event(_done_status if status == 'done' else '차단', status, who, meta, p.stem, body=_qb.parse(dest_dir / p.name)[1], summary=a.summary or '', next_steps=getattr(a, 'next', ''), files=files, no_event=a.no_event)
    if status == 'done':
        try:
            _h3 = _propagate_handoff3(_qb, root, meta, _qb.parse(dest_dir / p.name)[1], a.summary or '', who)
            if _h3:
                _qb.say('  · 인수인계 3줄을 후속 티켓에 첨부: ' + ', '.join(_h3[:3]))
        except Exception as _e3:
            pass
    _qb.say(f"[{meta.get('id', '?')}] → {('완료/ (' + _done_status + ')' if _needs_restart else ('완료/' if status == 'done' else '대기/(차단 ready=false)'))}  {a.summary or ''}")
    if status == 'done':
        _qb.record_completion_doc(root)
        _qb.record_ticket_lesson(dest_dir / p.name, a.summary or '')
        _qb.record_ticket_concept(dest_dir / p.name, meta, who, a.summary or '', files)
        try:
            import research_db as _rdb2
            _c2 = _rdb2.connect()
            _rdb2.record_completion_fact(_c2, meta.get('id') or a.id, a.summary or '', files, agent=who)
            _c2.close()
        except Exception as _e:
            pass
        try:
            _idea_steps = _qb._split_steps(getattr(a, 'next', ''))
            if not _idea_steps:
                try:
                    _idea_steps = _qb._body_next_ideas(_qb.parse(dest_dir / p.name)[1])
                except Exception:
                    _idea_steps = []
            _idea = _qb._intake_next_idea(root, meta, who, _idea_steps, a.summary or '')
            if _idea:
                _qb.say('  · 다음 개선점을 제안함에 남겼습니다: %s' % _idea.name)
        except Exception as _ie:
            _qb.say('[warn] 다음 개선점 기록 건너뜀: %s' % _ie)
        try:
            _qb.spawn_chain(root, meta.get('id'), meta, who, a.summary or '', a.no_event)
        except Exception as exc:
            _qb.say(f'[warn] 연쇄 티켓 생성 실패: {exc}')
        try:
            import agent_teach
            agent_teach.extract_from_done(meta.get('id', '?'), who, a.summary or '', files=files)
        except Exception:
            pass
    _res_file = root / '다음일_예약.json'
    _res_info = None
    try:
        if _res_file.exists():
            _rdata = _qb.json.loads(_res_file.read_text(encoding='utf-8'))
            if who in _rdata:
                _res_info = _rdata.get(who)
    except Exception:
        _res_info = None
    if _res_info and (root / '대기' / str(_res_info.get('file') or '')).exists():
        _qb.say(f"예약된 다음 일: [{_res_info.get('id', '?')}] {_res_info.get('file')} (pri {_res_info.get('prio', '?')}) → 바로 이어하기: queue_board.py next --who {who}")
    else:
        nxt, nmeta = _qb.pick_next(root, who)
        if nxt:
            _qb.say(f"다음 대기: [{nmeta.get('id', '?')}] {nxt.name} (pri {nmeta.get('priority', '?')}) → 계속: queue_board.py next --who {who}")
        else:
            _qb.say(f'{who} 담당 대기 없음 → queue_board.py next --who {who} (상시 풀 자동 보충)')
    return 0
