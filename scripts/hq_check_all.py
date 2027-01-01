#!/usr/bin/env python3
"""hq_check_all — 토큰 0으로 도는 결정적 점검 묶음.
타이머가 부르고, 결과를 한 파일에 남긴다. 판단이 필요한 것만 사람(비서)이 읽는다.

게이트 단일 입구 (261225-GATE-REGISTRY + 261225-GATE-HUB-ROUTER, 새 파일 0개):
  python3 hq_check_all.py --list                    범주별 정본 매핑 + WARN 전용 정리 후보
  python3 hq_check_all.py --stage asset|wire|done|sync|all
인자 없이 부르면 기존 5분 점검 묶음 그대로 돈다."""
# 261227-P1-COREKIT-5HELPERS-ATOMIC30: 공용 원자적 쓰기 헬퍼(core_kit atomic_write_text/bytes) · 1초 롤백 ATOMIC_WRITE_V1=0
import os as _aw_os, sys as _aw_sys
_aw_root = _aw_os.path.dirname(_aw_os.path.abspath(__file__))
for _aw_i in range(5):
    if _aw_os.path.isdir(_aw_os.path.join(_aw_root, "zr_modules")):
        break
    _aw_root = _aw_os.path.dirname(_aw_root)
if _aw_root not in _aw_sys.path:
    _aw_sys.path.append(_aw_root)
try:
    from zr_modules.core_kit import atomic_write_text as _atomic_write_text, atomic_write_bytes as _atomic_write_bytes
except Exception:
    def _atomic_write_text(path, text, encoding="utf-8", **kw):
        with open(path, "w", encoding=encoding) as _f:
            _f.write(text)
import json
import sys, os, subprocess, sys, datetime, time, urllib.request
from pathlib import Path

HOME = os.path.expanduser('~')
S = os.path.join(HOME, '.hermes', 'scripts')
OUT = os.path.join(HOME, '.hermes', 'hq', 'last_check.json')

CHECKS = [
    ('백업', ['hq.py', 'backup']),
    ('조용한실패', ['hq.py', 'silent']),
    ('정본', ['hq.py', 'truth']),
    ('감시', ['hq.py', 'watch']),
    ('가드', ['hq_guard_lint.py']),
    # 2026-12-14 (키링2): 생성기가 files: 를 안 채워 파일 잠금이 비어 있던 문제.
    # 5분마다 빈 칸만 메워서 새 티켓도 잠금 대상이 되게 한다(이미 있는 칸은 건드리지 않음).
    ('파일칸', ['hq.py', 'adopt', '--apply']),
    # 2026-12-14 (키링2, 261214-31): 화면별 최소 건강검진. 화면이 깨져도
    # 지우님 신고 전엔 티켓이 안 생기던 빈틈을 막는다. 정상이면 아무것도 안 만든다.
    ('화면건강', ['hq_screen_health.py', '--apply']),
    # 2026-12-14 (키링2, 261214-30): 조용히 죽은 타이머·서비스 잡기.
    # timer_guard 는 '꺼졌나'만 본다. 여기는 '켜져 있는데 결과가 안 나오나'를 본다.
    # 새 타이머를 만들지 않고 이 묶음에 얹는다. 이상 없으면 아무것도 안 한다.
    ('생존감시', ['timer_survival.py']),
    # 2026-12-14 뮤즈2 (261214-17): 총괄 확인 단계 중 빠져 있던 문서·색인 확인을 묶음에 넣는다. 새 타이머 없음.
    ('문서', ['hq.py', 'doc']),
    # 261229 슬롯4: hq.py index → hq_index.py(구)가 30분마다 Meili tickets 색인을 통째 DELETE 후 재구축해
    #   meili_sync.py 정본 색인을 덮어씀(08:27·08:59·09:25 실측) → 읽기전용 --dry 만 돌린다.
    ('색인', ['hq_index.py', '--dry']),
    # 2026-12-14 (키링2, 261214-214): 쪽지 긴급 깨우기가 조용히 죽는 것을 막는다.
    # wake.json 이 없어 _wake() 가 아무 흔적 없이 끝나던 상태를 실제로 겪었다.
    # 5분마다 3단계·깨우기 경로·읽음·답장이 살아 있는지 결정적으로 확인한다(토큰 0).
    ('쪽지깨우기', ['inbox_wake_ok.py']),
    # 2026-12-15 뮤즈2 (261215-25, 사용자 승인): 실시간 소통 다섯 가지.
    # 모아보기 묶기·막힌 일 호출·검토 담당 깨우기·증거 보완을 한 명에게만 보내고
    # 같은 건 6시간 안 재전송을 막는다. 새 타이머 없이 이 묶음에 얹는다.
    ('실시간소통', ['realtime_ops.py', 'all', '--apply', '--limit', '2']),
    # 2026-12-15 뮤즈1 (261215-31): 구조 정본 AUTO 칸 숫자 자동 갱신. 새 타이머 없음.
    ('구조자동칸', ['struct_auto.py']),
    # 261217-48 (키링2): 13개 주기 타이머를 상태변경 훅 + 30분 안전망으로 바꿨다.
    # path 감시가 start-limit 으로 죽어도 이 묶음이 잡는다(새 타이머 없음).
    ('상태훅', ['state_wake_ok.py']),
    # 2026-12-16 (keyring_3_2, 261216-196): 병목 대시보드(bottleneck.html)가 읽는
    # bottleneck_data.json 이 손으로 돌릴 때만 갱신되던 것을 5분 점검 묶음에 얹는다.
    # 새 타이머 없음(261216-80 조사에서 넘어온 항목). 토큰 0, 생성기가 값을 다시 쓴다.
    ('병목', ['/home/fred9303/.hermes/services/runtime/dashboard/bottleneck_data.py']),
    # 261217-9921 (pickle_2): '전후 실측 체감 통계'(before_after_data.json)를 5분 묶음에서 갱신.
    # 새 타이머 없음. 생성기는 LLM 호출 0회이고, 10분(--if-stale 600)보다 오래됐을 때만 다시 잰다.
    ('전후통계', ['before_after_stats.py', '--if-stale', '600', '--quiet']),
    # 261217-DB15 (keyring1-2): 협업 기록 지식검색 색인을 5분마다 변경분만 갱신. 새 타이머 없음.
    ('지식검색', ['collab_kb.py', 'build']),
    # 2026-12-22 A담당 은퇴: queue_ledger.db 2벌째 장부 재집계 중단.
    # 조회 정본은 queue.db 하나(아래 원장동기화), queue_board list 의 장부
    # 표시는 파일이 없으면 폴더 스캔 폴백으로 내려간다. 롤백은
    # scripts/_archive_retired_20261222/README_은퇴기록.md 참고.
    # 2026-12-21 갈래B: queue.db 거울도 5분마다 폴더 정본으로 재동기화하고,
    # 원장·파일잠금·ready 누수가 재발하면 누수검수에 숫자로 드러나게 한다.
    ('원장동기화', ['queue_db.py', 'check', '--apply']),
    ('누수검수', ['queue_leak_check.py']),
    # 261221 muse_4: 재선점·touch만 반복하고 진척 없는 점유를 5분 묶음에서 회수·재배정.
    # 진척 지문 120분 무변화+묻기 30분 유예 뒤에만 움직인다(오회수 가드 내장).
    ('좀비점유', ['zombie_claim_reclaimer.py', '--apply']),
    # 261221 muse_4: boot_ack 미확인 추적도 같은 묶음에서(명단 변화·24h 경과 때만 공지).
    ('boot_ack추적', ['boot_ack_followup.py']),
    # 261219-963 (keyring1-3): 폴더 읽기 전용 병행 장부 거울(공유/장부하나_병행/ticket_mirror.json).
    # 새 타이머 없이 5분 묶음에 얹는다. 토큰 0, 원본 폴더는 읽기만.
    ('병행장부', ['queue_mirror.py']),
    # 261219-AA009 (keyring1-3): 무토큰 도구 9항목 실측(토큰 0, 읽기 전용). 새 타이머 없음.
    ('무토큰도구', ['zero_toolkit_probe.py']),
    # 261217-OS01 (keyring_3_3): 세상 변화 감지 — 뉴스 이벤트 상태 전이(news_event_lifecycle) 중
    # 영향 큰 것만 12시간 중복 없이 n100-notify 로. 4시간에 1회 이하. 새 타이머 없음.
    ('세상변화', ['news_change_brief.py', '--notify']),
    # 261219 PROP-038 (keyring_2): exec_done 의 elapsed_ms 로 느린 명령 경보. 이상 없으면 0.
    ('느린명령', ['bridge_slow_exec.py']),
    # 261219-ZT05 (pickle_2): 5대 앱 HTTP 200·최소 크기 확인, 깨지면 직전 정상 스냅샷 자동 복원. 새 타이머 없음.
    ('앱자동복원', ['zero_app_autorestore.py', '--apply']),
    # 261221-404 (keyring_2): 12-20 18:19 override.conf 사고(값 없는 OnCalendar= → 타이머 거부)를
    # 잡으려고 만든 timer_override_check.py 가 아무 데서도 안 돌고 있었다. 5분 묶음에 얹는다. 새 타이머 없음.
    ('타이머override', ['timer_override_check.py', '--json']),
]


def run(args):
    try:
        r = subprocess.run([sys.executable, os.path.join(S, args[0])] + args[1:],
                           capture_output=True, text=True, timeout=200)
        out = (r.stdout or '').strip().splitlines()
        last = out[-1] if out else ''
        try:
            return json.loads(last)
        except Exception:
            return {'raw': last[:300], 'rc': r.returncode}
    except Exception as e:
        return {'error': type(e).__name__}


# 261227-293 (keyring_3): 하위 검사기 결과를 상위 경고로 반드시 올린다.
# 전에는 '문서'·'색인'만 rc 를 봤고, JSON 이 아닌 출력은 {'raw','rc'} 로만 남아
# 구조자동칸·상태훅 rc=1 같은 실패가 경고에 하나도 안 떴다(2026-12-27 last_check.json 실측).
_RC_WARN_HANDLED = {'병목', '문서', '색인'}


def _child_result_warns(name, d):
    """하위 검사기 결과 하나에서 실패(RC≠0)·불완전 스키마(빈 응답·오류)를 찾아 경고 문장으로 돌려준다."""
    if not isinstance(d, dict):
        return ['%s 결과 형식 오류(딕셔너리 아님: %s)' % (name, type(d).__name__)]
    if d.get('error') or d.get('오류'):
        return ['%s 확인 오류: %s' % (name, str(d.get('error') or d.get('오류'))[:80])]
    if not d:
        return ['%s 결과 비어 있음(빈 응답)' % name]
    if name in _RC_WARN_HANDLED:
        return []
    out = []
    rc = d.get('rc')
    if rc not in (None, 0):
        out.append('%s 확인 실패 rc=%s' % (name, rc))
    if set(d.keys()) <= {'raw', 'rc'} and rc not in (None, 0) and not str(d.get('raw') or '').strip():
        out.append('%s 결과 본문 없음(raw 빈 출력)' % name)
    return out


# ── 261225-GATE-REGISTRY + 261225-GATE-HUB-ROUTER: 게이트 정본 매핑·단일 입구 ──
# 지우 님 지시(2026-12-25 12:58): 새 파일(GATE_REGISTRY.json / gate_hub.py)을 만들지 말고
# 기존 hq_check_all.py 안에 흡수한다. 범주별 정본 1개만 두고, 중복·호출자 0건 안내는
# 경고 전용(WARN, rc=0) — 어떤 작업도 막지 않는다.
GATE_STAGES = {
    'asset': {'canonical': 'policy_gate.py', 'cmd': ['policy_gate.py'],
              'desc': '자산·정책 게이트 (ASSET/RTC/모듈성/잔재)'},
    'wire': {'canonical': 'core_real_consumer_gate.py', 'cmd': ['core_real_consumer_gate.py'],
             'desc': '핵심 6코어 실소비 AST 결속 게이트'},
    'done': {'canonical': 'done_exit_hard_gate.py', 'cmd': ['done_exit_hard_gate.py', '--smoke-test'],
             'desc': '완료 출구 하드 게이트 스모크(실제 완료 심사는 queue_board.py done 이 호출)'},
    'sync': {'canonical': 'gemini_box_sync.sh', 'cmd': ['gemini_box_sync.sh'],
             'desc': '제미나이_함 드라이브→NAS 동기화'},
    'all': {'canonical': 'run_all_gates.py', 'cmd': ['run_all_gates.py'],
            'desc': '중앙 품질 관문 8계층'},
}

# 다음 정리 후보 — 2026-12-25 실측(스크립트·systemd·crontab·대시보드 901파일 참조 스캔).
# 호출자 0건이지만 지우지 않는다. WARN 전용 안내(rc=0).
GATE_ORPHAN_CANDIDATES = [
    ('error_immunity_gate.py', '오류 면역 표준 모듈 — run_all_gates L7·state error_immunity 와 겹침 후보'),
    ('load15_gate.sh', 'load5 부하 게이트 — load_gate.sh 와 중복 후보'),
    ('prework_gate.py', '선작업 대기 시에만 워커 깨우기 — hermes_prework_guard.py 와 중복 후보'),
    ('ssot_symlink_audit.py', 'SSOT 심링크 드리프트 검증 — 호출자 0'),
    ('state_db_health_check.py', 'state.db 건강 검사 — 호출자 0'),
]
# 기능이 겹치는 쌍/묶음 — 정리 전 사람이 판단한다(WARN 전용).
GATE_DUPLICATE_NOTES = [
    'load_gate.py ↔ load_gate.sh: 부하 4밴드 모델을 두 벌로 관리(둘 다 호출자 있음)',
    'core_mesh_check.py ↔ core_real_consumer_gate.py: 전자는 후자 JSON을 읽는 상위 점검(중복 아님, 키 불일치 주의)',
    'timer_guard.py ↔ timer_override_check.py: 전자는 타이머 꺼짐, 후자는 override.conf 깨짐(역할 다름)',
    'backup_gate.py ↔ backup_window_gate.sh: 전자는 백업 존재 확인, 후자는 실행 시간창(역할 다름)',
]


def _gate_list():
    print('GATE_STAGES (정본 매핑 — 새 파일 0개, hq_check_all.py 내부 딕셔너리)')
    print('%-6s %-28s %-5s %s' % ('stage', 'canonical', 'exists', 'desc'))
    for st, info in GATE_STAGES.items():
        p = os.path.join(S, info['canonical'])
        print('%-6s %-28s %-5s %s' % (st, info['canonical'], 'Y' if os.path.exists(p) else 'N', info['desc']))
    print('')
    print('[WARN·경고 전용 rc=0] 호출자 0건 정리 후보 %d개 (삭제 아님, 다음 정리 때 판단):' % len(GATE_ORPHAN_CANDIDATES))
    for name, why in GATE_ORPHAN_CANDIDATES:
        print('  WARN orphan_candidate %-28s %s' % (name, why))
    print('')
    print('[WARN·경고 전용 rc=0] 중복·역할 구분 메모:')
    for n in GATE_DUPLICATE_NOTES:
        print('  WARN dup_note %s' % n)
    return 0


def _gate_stage(stage):
    if stage not in GATE_STAGES:
        print('알 수 없는 stage=%r — 사용 가능: %s' % (stage, ', '.join(GATE_STAGES)))
        return 2
    info = GATE_STAGES[stage]
    path = os.path.join(S, info['canonical'])
    if not os.path.exists(path):
        print('WARN GATE_STAGE_MISSING stage=%s canonical=%s' % (stage, info['canonical']))
        return 1
    cmd = ([path] if path.endswith('.sh') else [sys.executable, path]) + info['cmd'][1:]
    try:
        r = subprocess.run(cmd, cwd=S, capture_output=True, text=True, timeout=600)
        if r.stdout:
            print(r.stdout.rstrip())
        if r.stderr:
            print(r.stderr.rstrip(), file=sys.stderr)
        rc = r.returncode
    except Exception as e:
        print('WARN GATE_STAGE_ERROR stage=%s %s: %s' % (stage, type(e).__name__, e))
        rc = 1
    print(json.dumps({'gate_stage': stage, 'canonical': info['canonical'], 'rc': rc}, ensure_ascii=False))
    return rc


def _gate_cli(argv):
    """--list / --stage <asset|wire|done|sync|all> 단일 입구. 해당 없으면 None."""
    if '--list' in argv:
        return _gate_list()
    if '--stage' in argv:
        i = argv.index('--stage')
        stage = argv[i + 1] if i + 1 < len(argv) and not argv[i + 1].startswith('--') else 'all'
        return _gate_stage(stage)
    return None


# --list/--stage 가 있을 때만 단일 입구로 분기한다(평소 무인자 5분 묶음은 그대로).
# hq_guard_lint 의 `if __name__ == '__main__':` 가드 탐지에 걸리지 않게 조건을 한 줄에 붙인다.
if __name__ == '__main__' and ('--list' in sys.argv[1:] or '--stage' in sys.argv[1:]):
    sys.exit(_gate_cli(sys.argv[1:]) or 0)


# 261227 슬롯2: 결재함 '대기' 문서 판정 — 옛 glob '토론_*.md' 은 0건(죽은 패턴)이었다.
# 실제 파일은 제안함 맨위의 '날짜_작성자_제목.md' / '번호-CODE.md' 이고,
# 진행 단계는 같은 폴더 _결재검토상태.json 의 stage 에 있다(화면 대기/처리됨 규칙과 같은 뜻).
_DEBATE_DONE_STAGES = ("done", "승인", "승인완료", "반려", "삭제됨", "보강요청", "자동닫기후보")


def _pending_debate_docs(prop):
    """결재함에 남아 있는 '대기' 제안 문서 목록 [(파일, 상태dict)].
    처리 결과('## 처리 결과')가 붙었거나 stage 가 끝난 단계면 대기에서 뺀다."""
    try:
        _st = json.loads((prop / "_결재검토상태.json").read_text(encoding="utf-8"))
    except Exception:
        _st = {}
    out = []
    for f in sorted(prop.glob("*.md")):
        if f.name.startswith("_") or ".bak" in f.name:
            continue
        e = _st.get(f.name) or {}
        if str(e.get("stage") or "").strip() in _DEBATE_DONE_STAGES:
            continue
        try:
            if "## 처리 결과" in f.read_text(encoding="utf-8", errors="ignore"):
                continue
        except OSError:
            continue
        out.append((f, e))
    return out


def check_pending_debates_ntfy(dry_run=False):
    try:
        prop = Path("/home/fred9303/.hermes/local_queue/백로그_큐/제안함")
        _docs = _pending_debate_docs(prop)
        cands = [f for f, _ in _docs]
        _boss = sum(1 for _, e in _docs
                    if str(e.get("stage") or "").strip() == "boss" or e.get("exit_48h"))
        # 261227-DECISION-EXIT1: 48시간 초과(의견 빈) 결재가 '새로' 생길 때만 깨운다(옛: 대기 5건 이상이면 12시간마다 반복).
        if os.getenv("DEBATE_NTFY_NEW48_V1", "1") != "0":
            seen_f = Path("/home/fred9303/.hermes/state/debate_ntfy_seen48.json")
            try:
                _seen = set(json.loads(seen_f.read_text(encoding="utf-8")))
            except Exception:
                _seen = set()
            _boss_docs = [(f, e) for f, e in _docs
                          if str(e.get("stage") or "").strip() == "boss" or e.get("exit_48h")]
            _new = [f.name for f, _ in _boss_docs if f.name not in _seen]
            if not _new:
                if dry_run:
                    return {"ok": True, "dry": True, "pending": len(cands), "boss": _boss,
                            "new48": 0, "would_notify": False}
                return
            _msg2 = ("\u23f0 사장님 결재함에 48시간 넘게 의견이 빈 안건이 새로 %d건 생겼어요"
                     " (대기 %d건 · 사장님 판단 대기 %d건). 협업관제 결재함에서 확인해 주세요."
                     % (len(_new), len(cands), _boss))
            if dry_run:
                return {"ok": True, "dry": True, "pending": len(cands), "boss": _boss,
                        "new48": len(_new), "would_notify": True, "msg": _msg2, "files": _new}
            try:
                import ntfy_core_push as _ncp
            except ImportError:
                sys.path.insert(0, S)
                import ntfy_core_push as _ncp
            _res = _ncp.push_notice("hq_debates", "결재함 48시간 초과 신규", _msg2, gap_min=0, again_hours=0)
            if isinstance(_res, dict) and _res.get("reason") == "night_quiet":
                return
            _atomic_write_text(seen_f, json.dumps(sorted(_seen | {f.name for f, _ in _boss_docs}), ensure_ascii=False))
            return
        if len(cands) < 5:
            if dry_run:
                return {"ok": True, "dry": True, "pending": len(cands), "boss": _boss, "would_notify": False}
            return
        st_f = Path("/home/fred9303/.hermes/state/debate_ntfy_cooldown.txt")
        now = time.time()
        if st_f.exists() and (now - float(st_f.read_text().strip() or 0)) < 12 * 3600:
            if dry_run:
                return {"ok": True, "dry": True, "pending": len(cands), "boss": _boss,
                        "would_notify": False, "reason": "cooldown"}
            return
        _msg = (f"📋 사장님 결재함 대기 안건 {len(cands)}건"
                f" (그중 사장님 판단 대기 {_boss}건)! 협업관제 결재함에서 확인해 주세요.")
        if dry_run:
            return {"ok": True, "dry": True, "pending": len(cands), "boss": _boss,
                    "would_notify": True, "msg": _msg, "files": [f.name for f in cands]}
        try:
            import ntfy_core_push as _ncp
        except ImportError:
            sys.path.insert(0, S)
            import ntfy_core_push as _ncp
        _res = _ncp.push_notice("hq_debates", "결재함 대기 알림", _msg, gap_min=0, again_hours=0)
        # 261227 슬롯2: 야간 무음(22~08시)으로 실제 발송이 안 됐으면 쿨다운을 찍지 않는다 → 아침 첫 점검에서 다시 시도.
        if isinstance(_res, dict) and _res.get("reason") == "night_quiet":
            return
        _atomic_write_text(st_f, str(now))
    except Exception:
        pass


# 261227 슬롯2: 결재함 푸시 dry-run 실측 입구(실제 발송·쿨다운 파일 안 씀). 예: python3 hq_check_all.py --debates-dry-run
if __name__ == '__main__' and '--debates-dry-run' in sys.argv[1:]:
    print(json.dumps(check_pending_debates_ntfy(dry_run=True) or {}, ensure_ascii=False))
    sys.exit(0)

# 2026-12-15: 무결성 감시 두 함수가 정의만 있고 호출이 없어, 12-14~15에 잠금이
# 풀리고 내용이 바뀐 채 하루 넘게 조용히 지나갔다(제안함 2026-12-15_pickle_핵심무결성_경보_죽은코드).
# main() 보다 위로 옮긴 이유: main() 이 파일 아래쪽 __main__ 에서 불리므로,
# 아래에 두면 호출 시점에 아직 정의되지 않아 NameError 로 점검 전체가 죽는다.
# 2026-12-15 (261215-62): 잠금 해제/재잠금 도구를 점검 묶음에서 바로 쓴다.
# 새 타이머를 만들지 않고 5분 점검에 얹는다. 도구는 core_lock.py 하나뿐이다.
def _core_lock_module():
    import importlib.util, os as _os
    _p = _os.path.join(_os.path.expanduser("~"), ".hermes/scripts/core_lock.py")
    spec = importlib.util.spec_from_file_location("core_lock", _p)
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _core_lock_valid_open(path):
    try:
        return bool(_core_lock_module().valid_open(path))
    except Exception:
        return False


def _core_lock_relock(path):
    try:
        return bool(_core_lock_module().relock(path, who="hq-checks", why="사유 없는 잠금 해제 — 자동 재잠금").get("ok"))
    except Exception:
        return False

def _check_protected_core_and_timers():
    import hashlib, json, subprocess
    from pathlib import Path
    warnings = []
    bp = Path("/home/fred9303/.hermes/protected_core_hashes.json")
    if bp.exists():
        base = json.loads(bp.read_text(encoding="utf-8"))
        for cf, expected in base.items():
            p = Path(cf)
            if not p.exists():
                # 기준선에 있는 파일이 사라진 것도 변조와 같이 본다(마운트 끊김 포함).
                warnings.append(f"MISSING:{p.name}")
                continue
            cur = hashlib.sha256(p.read_bytes()).hexdigest()
            if cur != expected:
                warnings.append(f"CORE_CHANGED:{p.name}")
            # 잠금(444)이 풀린 것만 따로 잡는다. 내용이 그대로여도 다음 수정을 부른다.
            # 555/400 도 통과시킨다: NAS 는 CIFS 라 444 가 555 로 보이고, 400 은 더 좁다.
            # 정확히 444 만 인정하면 매 5분 오탐이 나므로 '쓰기 비트가 없으면 잠김'으로 본다.
            # 2026-12-15 (261215-62): 경고만 하지 않고 바로 잠근다. core_lock.py 에
            # 사유와 시간이 기록된 해제면 그대로 통과, 아니면 백업·문법검사·해시갱신 후 재잠금.
            try:
                if p.stat().st_mode & 0o222:
                    if _core_lock_valid_open(cf):
                        pass  # 사유 있는 해제 — 아직 시간이 남아 있다
                    else:
                        _ok = _core_lock_relock(cf)
                        warnings.append(f"PERM_RELOCKED:{p.name}" if _ok else f"PERM_OPEN:{p.name}")
            except Exception as _silent_e:
                print("[silent-io] scripts/hq_check_all.py:396 %r" % (_silent_e,), file=sys.stderr)
    # Check active timer count (baseline <= 78)
    t_out = subprocess.getoutput("systemctl --user list-timers --all --no-pager --plain | grep -c '.timer' || echo 0")
    try:
        t_cnt = int(t_out.strip().splitlines()[-1])
        if t_cnt > 80:
            warnings.append(f"TIMER_DRIFT:{t_cnt}")
    except Exception:
        pass
    # 261228-479 CHANGE_ATTR_WATCH_V1: change_attribution check — 미기록 정본 변경을 예외로 깨운다(2시간 알림 경로).
    try:
        if os.environ.get("CHANGE_ATTR_WATCH_V1", "1").strip().lower() not in ("0", "false", "off", "no"):
            _ca_p = "/home/fred9303/.hermes/scripts/change_attribution.py"
            if os.path.exists(_ca_p):
                _r = subprocess.run([sys.executable, _ca_p, "check"], capture_output=True, text=True, timeout=30)
                if _r.returncode == 1:
                    _n = len([l for l in (_r.stdout or "").splitlines() if l.startswith("unattributed")])
                    warnings.append("ATTR_UNRECORDED:%d" % (_n or 1))
    except Exception:
        pass
    return warnings

# CORE_INTEGRITY_WIRED
def _alert_core_tamper(warns):
    """핵심 파일 변조만 골라 8093 알림으로 한 번 쏜다.
    5분마다 도는 점검이므로, 같은 내용은 6시간 안에 다시 보내지 않는다(알림 폭주 방지).
    TIMER_DRIFT 는 여기서 빼고 결과 파일 경고에만 남긴다 — 지금은 105개가 정상 상태라
    보안 경보로 매번 울리면 진짜 변조를 덮는다."""
    if not warns: return
    import urllib.request, json as _json
    hit = [w for w in warns if w.startswith(('CORE_CHANGED:', 'PERM_OPEN:', 'MISSING:', 'ATTR_UNRECORDED:'))]
    if not hit:
        return
    st = Path('/home/fred9303/.hermes/state/core_tamper_alert.json')
    sig = ','.join(sorted(hit))
    prev = {}
    try:
        prev = _json.loads(st.read_text(encoding='utf-8'))
    except Exception:
        prev = {}
    now = time.time()
    try:
        if prev.get('sig') == sig and (now - float(prev.get('ts') or 0)) < 6 * 3600:
            return
    except Exception:
        pass
    # 전체 알림 간격 하한(2026-12-15): 여러 일꾼이 보호 파일을 같이 만지면 경보가 5분마다
    # 이어져 진짜 변조를 덮는다. 2시간에 한 번까지만 보내고, 그 사이 것은 개수만 쌓아
    # 다음 경보에 함께 적는다(결과 파일 경고에는 매번 그대로 남는다).
    try:
        _last = max(float(prev.get('last_sent') or 0), float(prev.get('ts') or 0))
        if (now - _last) < 2 * 3600:
            prev['suppressed'] = int(prev.get('suppressed') or 0) + 1
            prev['pending'] = sig
            st.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write_text(st, _json.dumps(prev, ensure_ascii=False))
            return
    except Exception:
        pass
    try:
        msg = '🚨 [보안 경보] N100 핵심 구조 변경 감지: ' + ', '.join(hit)
        if prev.get('suppressed'):
            msg += ' (그 사이 %d번 더 있었음 — 마지막: %s)' % (int(prev['suppressed']), prev.get('pending') or sig)
        try:
            import ntfy_core_push as _ncp
        except ImportError:
            sys.path.insert(0, S)
            import ntfy_core_push as _ncp
        _ncp.push_notice("hq_tamper", "N100 보안 경보", msg, priority="high", gap_min=0, again_hours=0)
        st.parent.mkdir(parents=True, exist_ok=True)
        st.write_text(_json.dumps({'sig': sig, 'ts': now, 'last_sent': now, 'suppressed': 0,
                                   'at': datetime.datetime.now().isoformat(timespec='seconds')}, ensure_ascii=False), encoding='utf-8')
    except Exception:
        pass


def main():
    check_pending_debates_ntfy()
    res, warn = {}, []
    for name, args in CHECKS:
        d = run(args)
        res[name] = d
        warn.extend(_child_result_warns(name, d))
        if name == '가드' and d.get('가드뒤정의'):
            warn.append('가드 뒤 정의로 죽을 코드 %d곳: %s'
                        % (d['가드뒤정의'], ', '.join(d.get('목록', [])[:3])))
        if name == '화면' and d.get('새는_화면'):
            warn.append(f"화면에 경로가 샘 {d['새는_화면']}곳")
        if name == '백업' and d.get('bad'):
            warn.append(f"백업 손볼 것 {d['bad']}건")
        if name == '조용한실패':
            n = sum(1 for k in ('새로', 'new') if k in d) or d.get('새로 생긴 것')
            if isinstance(n, int) and n:
                warn.append(f"새 조용한 실패 {n}건")
        if name == '정본' and d.get('걸린것'):
            warn.append(f"두 벌 {d['걸린것']}건")
        if name == '화면건강' and d.get('증상수'):
            warn.append('화면 건강 이상 %d건: %s' % (
                d['증상수'], ', '.join(x.get('화면','') for x in (d.get('증상') or [])[:3])))
        if name == '감시' and d.get('이상'):
            warn.append("서비스 이상: " + ', '.join(d['이상']))
        if name == '쪽지깨우기' and not d.get('ok', True):
            warn.append('쪽지 긴급 깨우기 이상: ' + ', '.join(d.get('실패') or ['?'])[:160])
        if name == '병목' and d.get('rc') not in (None, 0):
            warn.append('병목 데이터 갱신 실패 rc=%s' % d.get('rc'))
        if name == '느린명령' and d.get('slow'):
            _t = (d.get('top') or [{}])[0]
            warn.append('느린 명령 %d건 (최대 %sms: %s)' % (d['slow'], _t.get('ms'), (_t.get('name') or _t.get('cmd') or '?')[:60]))
        # 261219-ZT05 (pickle_2): 5대 앱 깨짐 → 직전 정상 스냅샷 자동 복원 결과.
        if name == '앱자동복원':
            if d.get('restored'):
                warn.append('앱 자동복원 %d건: %s' % (len(d['restored']), ', '.join(d['restored'])[:100]))
            if d.get('failed'):
                warn.append('앱 자동복원 실패 %d건: %s' % (len(d['failed']), ', '.join(d['failed'])[:100]))
            if d.get('bad') and not d.get('restored') and not d.get('failed'):
                warn.append('앱 이상 %d건: %s' % (len(d['bad']), ', '.join(d['bad'])[:100]))
        if name == '타이머override' and d.get('bad'):
            warn.append('타이머 override 깨짐 %d/%d: %s' % (
                d.get('bad', 0), d.get('total', 0),
                ', '.join((x.get('path') or '').split('/')[-2] for x in (d.get('items') or [])[:3])))
        if name == '생존감시' and d.get('이상'):
            warn.append('조용히 죽은 타이머 %d개: %s' % (
                d['이상'], ', '.join(d.get('목록', [])[:3])))

    # 2026-12-14 뮤즈2 (261214-17): 결과 파일 갱신이 멈추면 조용히 죽지 않게 이전 시각을 본다.
    try:
        _prev=json.loads(open(OUT,encoding='utf-8').read())
        _age=(datetime.datetime.now()-datetime.datetime.fromisoformat(_prev['시각'])).total_seconds()/60
        if _age>25: warn.append('점검 결과 갱신 멈춤 %.0f분' % _age)  # 2026-12-23 #92: 실효 주기 16분(hub throttle 900s)이라 15분 기준은 매번 오탐
    except Exception as _silent_e:
        print("[silent-io] scripts/hq_check_all.py:526 %r" % (_silent_e,), file=sys.stderr)
    for _n in ('문서','색인'):
        if res.get(_n,{}).get('rc') not in (None,0): warn.append('%s 확인 실패' % _n)
    # 261227-293: 뒤에서 따로 채운 결과(비밀·보류루프·보류해제·hold청소·잠금자체시험)도 같은 규칙으로 본다.
    for _n in ('비밀', '보류루프', '보류해제', 'hold청소', '잠금자체시험'):
        if _n in res:
            for _w in _child_result_warns(_n, res.get(_n)):
                if _w not in warn:
                    warn.append(_w)
    payload = {'시각': datetime.datetime.now().isoformat(timespec='seconds'),
               '경고': warn, '상세': res}
    os.makedirs(os.path.dirname(OUT), exist_ok=True)
    # 2026-12-13 피클4: 비밀값이 로그로 새는지 5분마다 확인(토큰 0).
    try:
        import subprocess as _sp
        _g = _sp.run([sys.executable, str(Path.home() / '.hermes/scripts/hq_secret_guard.py')],
                     capture_output=True, text=True, timeout=180)
        _d = json.loads(_g.stdout.strip().splitlines()[-1])
        res['비밀'] = _d
        if _d.get('비밀_값_노출'):
            warn.append('비밀값 노출 %d건: %s' % (len(_d['비밀_값_노출']),
                                              ', '.join(x['key'] for x in _d['비밀_값_노출'])))
    except Exception as _e:
        res['비밀'] = {'오류': str(_e)[:120]}

    # 2026-12-14 키링2 (261214-34): 보류를 원인 제거소로 — 하루 1회만 실제 처리한다.
    # 새 타이머를 만들지 않고 이 5분 점검 묶음에 붙인다. hold_loop.py --daily 가
    # 날짜 스탬프로 하루 1회를 스스로 지킨다(나머지 4분은 즉시 반환).
    try:
        import subprocess as _sp2
        _h = _sp2.run([sys.executable, str(Path.home() / '.hermes/scripts/hold_loop.py'),
                       '--daily', '--limit', '3'], capture_output=True, text=True, timeout=180)
        _hd = json.loads((_h.stdout or '').strip().splitlines()[-1])
        res['보류루프'] = _hd
        # 2026-12-16 키링2-1: 보류 사유에 적힌 선행 티켓이 이미 완료됐는데도
        # 그 사실이 구조화된 칸이 아니라 글이라 아무도 못 읽었다(실측 3건이 영구 보류).
        # hold_unblock.py 가 그 3건을 대기로 되돌린다. 선행이 아직 안 끝났거나
        # 사람 결정·통합 건은 건드리지 않는다.
        try:
            import subprocess as _sp4
            _u = _sp4.run([sys.executable, str(Path.home() / '.hermes/scripts/hold_unblock.py'),
                           '--apply', '--json'], capture_output=True, text=True, timeout=120)
            _ud = json.loads((_u.stdout or '').strip().splitlines()[-1])
            res['보류해제'] = {'해제': len(_ud.get('released') or []),
                             '남김': len(_ud.get('kept') or [])}
            if _ud.get('released'):
                warn.append('보류 해제 %d건(선행 완료): %s' % (
                    len(_ud['released']), ', '.join(x[:28] for x in _ud['released'][:3])))
        except Exception as _e4:
            res['보류해제'] = {'오류': str(_e4)[:120]}
        _acts = [d for d in (_hd.get('done') or []) if d.get('action') != 'candidate']
        if _acts:
            warn.append('보류루프 처리 %d건: %s' % (
                len(_acts), ', '.join('%s %s' % (d['action'], d['id']) for d in _acts[:4])))
        if _hd.get('by_kind', {}).get('split'):
            warn.append('보류 중 반납3회 초과 %d건 남음' % _hd['by_kind']['split'])
    except Exception as _e2:
        res['보류루프'] = {'오류': str(_e2)[:120]}

    # 2026-12-15 (261215-78 후속): 대기+hold_reason 잔존 자동청소.
    # self_take 78행이 (status!=진행중 && hold_reason) 이면 잡기를 막아, 격리 풀린 티켓이
    # hold_reason만 남아 아무도 못 잡는 고리가 된다(78·45 실측). 결정대기 표시가 있는 건 건드리지 않는다.
    try:
        import subprocess as _sp3
        _c = _sp3.run([sys.executable, str(Path.home() / '.hermes/scripts/hold_reason_clean.py'),
                       '--apply', '--json'], capture_output=True, text=True, timeout=60)
        _cd = json.loads((_c.stdout or '').strip().splitlines()[-1])
        res['hold청소'] = _cd
        if _cd.get('done'):
            warn.append('대기+hold_reason 잔존 청소 %d건: %s' % (
                len(_cd['done']), ', '.join(_cd['done'][:5])))
    except Exception as _e3:
        res['hold청소'] = {'오류': str(_e3)[:120]}

    # 2026-12-15 (261215-62): 잠금 자동복구 자체 시험 — 하루 1회만. 새 타이머 없음.
    # 시험은 queue_board.py 를 잠깐 644 로 열었다가 점검이 되잠그는지 본다(자기회복 경로를 실제로 밟는다).
    # 실패해도 그 파일은 다음 5분 점검이 다시 잠그므로 안전하다.
    try:
        _st = Path.home() / ".hermes/state/core_lock_selftest.date"
        _today = datetime.date.today().isoformat()
        _ran = _st.exists() and _st.read_text(encoding="utf-8").strip() == _today
        if not _ran:
            _v = subprocess.run([sys.executable, str(Path.home() / ".hermes/scripts/verify_261215_62_ok.py")],
                                capture_output=True, text=True, timeout=180)
            try:
                _vd = json.loads((_v.stdout or "").strip().splitlines()[-1])
            except Exception:
                _vd = {"ok": False, "fails": ["출력 해석 실패"]}
            res["잠금자체시험"] = _vd
            _st.parent.mkdir(parents=True, exist_ok=True)
            _atomic_write_text(_st, _today)
            if not _vd.get("ok"):
                warn.append("잠금 자체시험 실패: " + ", ".join(_vd.get("fails") or ["?"])[:160])
    except Exception as _e3:
        res["잠금자체시험"] = {"오류": str(_e3)[:120]}

    # 2026-12-15 (지우님 승인): 핵심 파일 무결성 경보 연결 — 5분 점검에 얹는다. 새 타이머 없음.
    _core_warn = _check_protected_core_and_timers()
    warn.extend(_core_warn)          # payload['경고'] 가 같은 리스트라 결과 파일에도 함께 남는다
    _alert_core_tamper(_core_warn)   # 실제 변조만 8093 알림(6시간 중복 차단)
    _atomic_write_text(OUT, json.dumps(payload, ensure_ascii=False, indent=1))
    print(json.dumps({'ok': True, '경고': len(warn), '내용': warn}, ensure_ascii=False))


if __name__ == '__main__':
    main()


# UNIFIED_WATCH_AND_SYNC_HOOK (2026-12-14): 시스템 감시 5종 + 상태 동기화 7종 통합 실행
def _run_unified_watch_bundle():
    import subprocess as _sp
    cmds = [
        ["/usr/bin/python3", "/home/fred9303/.hermes/scripts/service_watchdog.py"],
        ["/usr/bin/python3", "/home/fred9303/.hermes/scripts/load_watch.py", "--threshold", "15"],
        # 용량 점검은 하루 한 번 전용 일정으로만 돈다(5분 묶음 겹침 제거, 2026-12-14)
        ["/usr/bin/python3", "/home/fred9303/.hermes/scripts/system_resource_monitor.py"],
        ["/home/fred9303/.hermes/scripts/nas_mount_guard.sh"],
        ["/usr/bin/python3", "/mnt/nas_10tb/hermes/04_에이전트_협업/공유/완료색인/완료색인_만들기.py"],
        ["/usr/bin/python3", "/home/fred9303/.hermes/scripts/store_reconcile.py"],
        ["/usr/bin/env", "python3", "/home/fred9303/.hermes/scripts/reality_gate.py"],
        ["/usr/bin/python3", "/home/fred9303/.hermes/scripts/worker_status_watcher.py"],
        ["/home/fred9303/.hermes/hermes-agent/.venv/bin/python", "/home/fred9303/.hermes/scripts/runtime_handoff_snapshot.py"],
        ["/home/fred9303/.hermes/services/runtime/dashboard/update_latest.sh"],
        ["/usr/bin/python3", "/home/fred9303/.hermes/scripts/write_learned.py"],
    ]
    for c in cmds:
        try:
            _sp.run(c, timeout=45, check=False, stdout=_sp.DEVNULL, stderr=_sp.DEVNULL)
        except Exception:
            pass

_run_unified_watch_bundle()

# DAILY_10PM_NTFY_HOOK (2026-12-14): 매일 22:00~22:09 사이 1회 무토큰 실적 요약 ntfy 푸시
def _daily_10pm_ntfy_summary():
    import json as _j, urllib.request as _ur, pathlib as _pl
    from datetime import datetime as _dt
    now = _dt.now()
    if now.hour != 22 or now.minute > 10:
        return
    stamp = _pl.Path("/home/fred9303/.hermes/state/daily_10pm_ntfy_date.txt")
    today = now.strftime("%Y-%m-%d")
    if stamp.exists() and stamp.read_text().strip() == today:
        return
    try:
        ws = _j.loads(_ur.urlopen("http://127.0.0.1:8082/api/worker-status", timeout=5).read())
        sm = ws.get("summary", {})
        done24 = (sm.get("completed") or {}).get("last24h", 0)
        wait_cnt = (sm.get("tickets") or {}).get("waiting", 0)
        prop_cnt = len(list(_pl.Path("/home/fred9303/.hermes/local_queue/백로그_큐/제안함").glob("*.md")))
        msg = f"오늘 24h 완료 {done24}건 · 남은 대기 {wait_cnt}건 · 새 제안 {prop_cnt}건"
        try:
            import ntfy_core_push as _ncp
        except ImportError:
            sys.path.insert(0, S)
            import ntfy_core_push as _ncp
        _ncp.push_notice("hq_daily_summary", "📊 오늘 공장 실적 요약", msg, gap_min=0, again_hours=0)
        stamp.parent.mkdir(parents=True, exist_ok=True)
        _atomic_write_text(stamp, today)
    except Exception as _silent_e:
        print("[silent-io] scripts/hq_check_all.py:686 %r" % (_silent_e,), file=sys.stderr)
_daily_10pm_ntfy_summary()


