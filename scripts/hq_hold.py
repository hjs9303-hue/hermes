#!/usr/bin/env python3
"""hq_hold — '막혔다'를 보고하는 그 순간, 티켓을 보류로 옮기고 다음 일을 받는다.

규칙(2026-12-13 지우님): 보류를 보고하면 **손에서 놓는다**. 들고 있으면 1인1티켓
규칙 때문에 그 일꾼은 아무 일도 못 한다(피클3가 40분 멈춘 원인).

사용
  hq_hold.py --id 261212-283 --who pickle_3 --reason "관리자 로그인·재부팅 승인 필요"
  hq_hold.py --id 261212-283 --who pickle_3 --reason "..." --no-next   (다음 일은 안 받음)
  hq_hold.py --id 261212-283 --who pickle_3 --reason "..." --ask-agent keyring_2
      (보류 처리 후 지정한 한 명에게만 조언을 묻는다. 답장은 같은 쪽지 실로 연결)

하는 일
  1. 진행중/<who>/ 에서 티켓을 찾아 보류/로 옮긴다(.bak 남김, 내용은 그대로)
  2. frontmatter: status=보류, blocked_at, blocked_reason, blocked_by
  3. /events 에 한 줄 (막힌 이유 + 다음 일 받았는지)
  4. 이어서 self_take.py --who <who> 로 다음 티켓 1건을 집는다
"""
import os, re, sys, glob, shutil, json, argparse, subprocess, urllib.request, datetime

Q = os.environ.get('HQ_QUEUE_ROOT', '/home/fred9303/.hermes/local_queue/백로그_큐')
sys.path.insert(0, os.path.expanduser('~/.hermes/scripts'))
import hold_three as _hold  # 보류 세 칸 강제(2026-12-14)
SCRIPTS = os.path.expanduser('~/.hermes/scripts')
BR = 'https://musewave.tail62e386.ts.net'
def _load_bridge_token():
    import os as _os
    _v = _os.environ.get('PICKLE_BRIDGE_TOKEN')
    if _v:
        return _v
    try:
        with open(_os.path.expanduser('~/.hermes/.env'), encoding='utf-8') as _f:
            for _l in _f:
                if _l.startswith('PICKLE_BRIDGE_TOKEN='):
                    return _l.split('=',1)[1].strip().strip(chr(34)).strip(chr(39))
    except OSError:
        pass
    return ''
TOK = _load_bridge_token()


def find_ticket(tid, who=None):
    pats = [os.path.join(Q, '진행중', who, '*%s*' % tid)] if who else [os.path.join(Q, '진행중', '*', '*%s*' % tid)]
    for p in glob.glob(pats[0]):
        b = os.path.basename(p)
        if '.bak' in b or b.startswith('.'):
            continue
        return p
    return None


def _next_label(out):
    """self_take 출력에서 '다음에 할 티켓 이름'만 뽑는다.
    예전엔 마지막 줄을 그대로 썼는데, 그 줄이 '끝나면: queue_board.py done --id ...'
    같은 안내문이라 팀 알림에 명령어가 그대로 새어 나갔다(2026-12-14 수리)."""
    if not out:
        return ''
    if '[못 가져감]' in out or '[가져감 없음]' in out:
        return ''
    m = re.search(r'\[가져옴\]\s*\[([A-Za-z0-9_\-]+)\]\s*([^\n→]*)', out)
    if m:
        return ('%s %s' % (m.group(1), m.group(2).strip())).strip()[:80]
    for line in reversed(out.splitlines()):
        s = line.strip()
        if not s or s.startswith(('끝나면', '10분 규칙', '규모', '[건너뜀]', '[못 가져감]')):
            continue
        m = re.match(r'\[([A-Za-z0-9_\-]+)\]\s*(.*)$', s)
        if m:
            tid, rest = m.group(1), m.group(2)
            if '·' in rest:                      # pri=2 · 규모=… · owner=any · 제목
                rest = rest.rsplit('·', 1)[-1].strip()
            return ('%s %s' % (tid, rest)).strip()[:80]
    return ''


def notify(who, summary):
    if os.environ.get('HQ_HOLD_NO_NOTIFY'):
        return
    # N100 안에서 자기 tailscale 주소로 부르면 TLS 오류가 나는 일이 있다. 로컬을 먼저 시도한다.
    body = json.dumps({'source': who if who else 'pickle_4', 'to': 'all',
                       'status': 'blocked', 'summary': summary}).encode('utf-8')
    for base in ('http://127.0.0.1:8090', BR):
        try:
            req = urllib.request.Request(base + '/events', data=body,
                                         headers={'Authorization': 'Bearer ' + TOK,
                                                  'Content-Type': 'application/json'})
            urllib.request.urlopen(req, timeout=10).read()
            return
        except Exception as e:
            last = e
    print('  (알림 실패: %s)' % str(last)[:50])


def _valid_helper(name):
    """명부에 실제 등록된 한 명인지 확인. 오타로 유령 인박스를 만들지 않는다."""
    try:
        sys.path.insert(0, "/home/fred9303")
        from bridge_modules import team_roster
        wanted = team_roster.norm(name)
        roster = team_roster.load()
        known = {team_roster.norm(m) for members in roster.get("teams", {}).values() for m in members}
        return wanted if wanted in known else ""
    except Exception:
        return ""


def _help_text(tid, reason):
    """도움 요청에는 작업 ID와 짧은 사유만 싣고, 상태 변경 권한은 주지 않는다."""
    why = re.sub(r"(?i)(token|password|비밀번호|api[_ -]?key|secret)\s*[:=]\s*[^\s,;]+", r"\1=[가림]", str(reason or ""))
    why = why[:180]
    return ("도움 요청: 티켓 %s 가 막혔습니다. 이유: %s. "
            "가능한 해결 조언만 이 쪽지에 답장해 주세요. 티켓 상태나 파일은 직접 바꾸지 마세요." % (tid, why))


def _ask_helper(who, helper, tid, reason):
    target = _valid_helper(helper)
    if not target:
        print("  도움 요청 안 보냄: 명부에서 받는 사람을 확인할 수 없습니다: %s" % helper)
        return False
    if target == _valid_helper(who):
        print("  도움 요청 안 보냄: 자기 자신은 조언 수신자로 지정할 수 없습니다")
        return False
    cli = os.path.join(SCRIPTS, "inbox.py")
    text = _help_text(tid, reason)
    try:
        r = subprocess.run(["python3", cli, who, "--send", target, text, "--level", "next"],
                           capture_output=True, text=True, timeout=20)
        if r.returncode == 0:
            print("  도움 쪽지 보냄: %s · %s" % (target, r.stdout.strip()[:120]))
            return True
        print("  도움 쪽지 실패: %s" % ((r.stderr or r.stdout or "전송 실패").strip()[:160]))
    except Exception as e:
        print("  도움 쪽지 실패: %s" % str(e)[:160])
    return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--id', required=True)
    ap.add_argument('--who', required=True)
    ap.add_argument('--reason', required=True)
    ap.add_argument('--decision-owner', '--decider', dest='decision_owner', default='',
                    help='결정할 사람 (보류 세 칸 중 하나)')
    ap.add_argument('--resume-after', '--resume-date', dest='resume_after', default='',
                    help='다시 시작할 날짜 YYYY-MM-DD (보류 세 칸 중 하나)')
    ap.add_argument('--depends-on', '--after-id', dest='depends_on', default='',
                    help='선행 티켓 id(쉼표로 여럿). 그 티켓이 완료되면 자동 재개')
    ap.add_argument('--wait-file', dest='wait_file', default='',
                    help='파일 점유 대기. 아무도 안 잡으면 자동 재개 (예: music.html)')
    ap.add_argument('--wait-human', dest='wait_human', action='store_true',
                    help='사람 결정 대기. 결정 전에는 절대 자동 재개하지 않음')
    ap.add_argument('--no-next', action='store_true')
    ap.add_argument('--ask-agent', default='',
                    help='보류 처리 후 특정 에이전트 한 명에게 조언 요청 쪽지를 보냄(자동 깨우기 없음)')
    a = ap.parse_args()

    p = find_ticket(a.id, a.who) or find_ticket(a.id)
    if not p:
        print('티켓을 못 찾음: %s (진행중에 없음)' % a.id)
        return 1

    t = open(p, encoding='utf-8').read()
    _miss = _hold.missing(t, reason=a.reason, decision_owner=a.decision_owner,
                          resume_after=a.resume_after)
    _esc_auto = ''  # 261225-STAGE3: 자동 채움은 decision_owner 대신 escalated_to 로 분리
    if _miss:
        # 2026-12-14 지우님: "조건때문에 일이 ... 종료되지 못하게 해줘"
        # 세 칸이 비었다고 보류를 막지 않는다. 아는 값으로 채우고 넘긴다.
        _av, _filled = _hold.autofill(t, reason=a.reason,
                                      decision_owner=a.decision_owner,
                                      resume_after=a.resume_after)
        _esc_auto = _av.get('escalated_to') or ''
        if not a.decision_owner:
            a.decision_owner = _av.get('decision_owner') or ''
        if not a.resume_after:
            a.resume_after = _av.get('resume_after') or ''
        if not a.reason:
            a.reason = _av.get('blocked_reason') or ''
        print('  · 보류 세 칸을 자동으로 채웠습니다(막지 않음): %s' % ', '.join(_filled))
    _hv = _hold.values(t, reason=a.reason, decision_owner=a.decision_owner,
                       resume_after=a.resume_after)
    now = datetime.datetime.now().astimezone().strftime('%Y-%m-%dT%H:%M:%S+09:00')
    t2 = re.sub(r'^status:.*$', 'status: "대기"', t, count=1, flags=re.M)  # 2026-12-22 보류 폐지: 대기+blocked_reason
    if 'status:' not in t2[:800]:
        t2 = t2.replace('---\n', '---\nstatus: "대기"\n', 1)
    add = ''
    for key, val in (('blocked_at', now), ('blocked_by', a.who), ('blocked_reason', a.reason), ('ready', 'false')):
        if not re.search(r'^%s:' % key, t2, re.M):
            add += '%s: "%s"\n' % (key, val.replace('"', "'"))
    if add:
        t2 = re.sub(r'^---\n', '---\n' + add, t2, count=1, flags=re.M)
    # 2026-12-14: 상태 조건을 머리에 적는다(시간이 아니라 원인으로 풀리게).
    _cond = ''
    if a.depends_on:
        _cond += 'depends_on: "%s"\n' % a.depends_on.replace('"', '')
    if a.wait_file:
        _cond += 'wait_file: "%s"\n' % a.wait_file.replace('"', '')
    if a.wait_human:
        _cond += 'wait_human: "yes"\n'
    if _cond:
        t2 = re.sub(r'(?m)^depends_on:.*$', '', t2)
        t2 = re.sub(r'(?m)^wait_file:.*$', '', t2)
        t2 = re.sub(r'(?m)^wait_human:.*$', '', t2)
        t2 = re.sub(r'^---\n', '---\n' + _cond, t2, count=1, flags=re.M)
    t2 = _hold.apply_fields(t2, reason=_hv['blocked_reason'],
                            decision_owner=_hv['decision_owner'],
                            resume_after=_hv['resume_after'],
                            escalated_to=_esc_auto)
    _conds = []
    if a.depends_on:
        _conds.append('선행 티켓 완료: %s' % a.depends_on)
    if a.wait_file:
        _conds.append('파일 비기: %s' % a.wait_file)
    if a.wait_human:
        _conds.append('사람 결정')
    t2 += ('\n## ⛔ 막힘·대기 (hq_hold · %s)\n- 이유: %s\n- 결정할 사람: %s\n- 다시 시작할 날짜: %s\n'
           '- 재개 조건: %s\n'
           '- 재개 조건이 풀리면 감독관이 자동으로 `대기/` 로 되돌린다(상태 기반).\n'
           % (now, _hv['blocked_reason'], _hv['decision_owner'] or '-', _hv['resume_after'],
              (' · '.join(_conds) if _conds else '시간(안전망)만 — 원인을 적어 두면 더 정확히 풀린다')))
    if _esc_auto:
        t2 += '- 에스컬레이션: %s\n' % _esc_auto

    shutil.copy2(p, p + '.bak_hold')
    _dst = os.path.join(Q, '대기', os.path.basename(p))  # 보류 폐지
    open(_dst, 'w', encoding='utf-8').write(t2)
    if os.path.abspath(_dst) != os.path.abspath(p):
        os.remove(p)
    print('대기(막힘)로 옮김: %s' % os.path.basename(p))

    nxt = ''
    if not a.no_next:
        out = subprocess.run(['python3', os.path.join(SCRIPTS, 'self_take.py'), '--who', a.who],
                             capture_output=True, text=True, timeout=60).stdout.strip()
        nxt = _next_label(out)
        print('다음 일: %s' % (nxt[:120] or '없음'))

    notify(a.who, '대기(막힘)로 손에서 놓았습니다 — %s (%s). %s' %
           (os.path.basename(p)[:40], a.reason[:60], ('다음 일: ' + nxt[:60]) if nxt else '다음 일 없음'))
    # opt-in only: existing broadcast remains unchanged; one selected helper gets a replyable inbox thread.
    # level=next deliberately does not trigger wakeups. It asks for advice, not ticket/file changes.
    if a.ask_agent:
        _ask_helper(a.who, a.ask_agent, a.id, a.reason)
    return 0


if __name__ == '__main__':
    sys.exit(main())
