#!/usr/bin/env python3
"""스킬 사용 기록 자동 집계 스크립트.

261227-40 REAL_SAVED_ONLY_V1: '실제 모델 회피 영수증' 게이트(소비자 측 보강).
  work_core_runs(또는 _archive)에 같은 티켓의 영수증이 실제로 있고
  slot_saved is True · verify.ok is True · outcome == CANDIDATE_DONE · status == READY_TO_CLOSE
  일 때만 '절감'으로 집계한다. work_core.py 는 건드리지 않는다.
  롤백: REAL_SAVED_ONLY_V1=0 → 옛처럼 게이트 없이 집계.

261227-363 GITBAP3 학습 폐루프(173·80·125·S39·S70):
  - 단순 조회(lookup_count) vs 실제 업무 해결(used_success_count) 분리 집계
  - 오추천(wrong_recommend_count)·놓친 누락(missed_count) 2카운터
  - 적중률(hit_rate)·우선순위 점수(priority_score) → ranked_skills()/rank_order()
  - 롤백: GITBAP3_LOOP_V1=0(전체) · SKILL_USAGE_SPLIT_V1=0(분리 집계만 옛 동작으로)

261228 구조개선-1: Game-Studios 알짜 3종 얇은 연결(zr_modules/game_studio_top3_wire.py 위임)
  - propagate_design_change(target) : 설계 변경 전파 체크(정적 인덱스 O(1) 영향 앱·워커·타이머)
  - skill_quality_rubric()          : 이 기록기(skill_usage.json) 기반 성공률·오탐률·미사용 기간 채점
  - hypothesis_gate(action, ...)    : 가설→실측→계속/폐기(keep/revise/drop) 게이트
  - CLI: --propagate <대상> · --skill-rubric [--json] · --top3 <하위명령...>
  - 롤백: PROPAGATE_DESIGN_CHANGE_V1=0 · SKILL_QUALITY_RUBRIC_V1=0 · HYPOTHESIS_GATE_V1=0 · GAME_STUDIO_TOP3_V1=0

261228 구조개선-6: YouTube 자가교정·세컨드브레인 4선 얇은 흡수(zr_modules/skill_learn_loop_wire.py 위임)
  - calibrate_scan()          : /calibrate 교정 스캔 — 오추천·누락·조회만 반복을 번호 매긴 제안으로
  - append_state_log(doc, s)  : 4C Second Brain — Current State(가변) + Log(추가 전용) 2단 분리
  - append_learning(text)     : learnings.md 추가 전용 자가학습 루프
  - self_grade(score, ...)    : Karpathy 자가채점(1~5) → 최근 20건 평균·다음 회차 지침
  - record_counter(wrong|missed) 가 note_feedback() 으로 교정 피드백 1줄을 남긴다(calibrate_scan 재료)
  - CLI: --learn-loop <하위명령...> · --calibrate [--write] · --self-grade <1~5> · --learnings add "<문장>"
  - 롤백: SKILL_LEARN_LOOP_V1=0(전체) · CALIBRATE_SCAN_V1=0 · CURRENTSTATE_LOG_V1=0 · LEARNINGS_LOOP_V1=0 · SELF_GRADE_V1=0
"""
import hashlib
import json
import os
import sys
from pathlib import Path
from datetime import datetime, timezone

SKILL_USAGE_PATH = Path.home() / '.hermes/runtime/state/skill_usage.json'
SESSION_LOG_PATH = Path.home() / '.hermes/runtime/state/skill_usage_session.jsonl'
WORK_CORE_RUNS_DIR = Path.home() / '.hermes/state/work_core_runs'
REAL_SAVED_ENV = 'REAL_SAVED_ONLY_V1'
SPLIT_ENV = 'SKILL_USAGE_SPLIT_V1'
GITBAP3_ENV = 'GITBAP3_LOOP_V1'
SPLIT_COUNTERS = ('lookup_count', 'used_success_count', 'wrong_recommend_count', 'missed_count')
# 261228 P10 토큰 귀속: llm-usage 티켓 귀속 (P10_TOKEN_ATTRIB_V1=0 롤백)
TOKEN_ATTRIB_FLAG = 'P10_TOKEN_ATTRIB_V1'
TOKEN_ATTRIB_PATH_ENV = 'HERMES_LLM_USAGE_PATH'
TOKEN_ATTRIB_MAX_BYTES = 4 * 1024 * 1024


# ══════════════════ 261228 KODEX3 V1.1 P0-4: 실소비 계약 (consumption.py 순수 판정 흡수) ══════════════════
#   추천→전달→읽음→사용→검증(또는 과거 검증 재사용→검증) 사슬을 인정된 정본 영수증으로만 판정한다.
#   allow_close 는 계약 적합성만 나타낸다(완료·종결 판정은 기존 공식 큐·검증이 다시 확인).
#   증거가 없으면 USAGE_UNKNOWN — 사용량 미확인을 0으로 집계하지 않는다.
#   롤백(1초): V11_CONSUMPTION_CONTRACT_V1=0 → 판정 없음(기존 동작 그대로).
V11_CONSUMPTION_FLAG = "V11_CONSUMPTION_CONTRACT_V1"
KEYS = ("ticket_id", "attempt_id", "lease_epoch", "input_rev", "source_rev", "scope_sha", "rule_rev", "auth_scope", "worker")
EQUIV = ("input_rev", "source_rev", "scope_sha", "rule_rev", "auth_scope")


def v11_consumption_on():
    return os.environ.get(V11_CONSUMPTION_FLAG, "1").strip().lower() not in ("0", "false", "off", "no")


def _v11c_sha(s):
    return isinstance(s, str) and len(s) == 64 and all(c in "0123456789abcdef" for c in s)


def _v11c_word(s):
    return isinstance(s, str) and bool(s.strip())


def _v11c_rc0(v):
    return type(v) is int and v == 0


def contract(expected, events, meter, verified_original=None):
    """consumption.py contract 원문 로직 — 작업코어·무토큰 실제 소비 계약(허가가 아니라 적합성 판정)."""
    def hold(reason):
        return {"allow_close": False, "reason": reason, "class": "UNKNOWN"}

    def bound(obj):
        return isinstance(obj, dict) and all(k in obj and type(obj[k]) is type(expected[k]) and obj[k] == expected[k] for k in KEYS)

    if not isinstance(expected, dict) or any(k not in expected for k in KEYS):
        return hold("BINDING_MISSING")
    if (type(expected["lease_epoch"]) is not int or expected["lease_epoch"] < 0
            or any(not _v11c_word(expected[k]) for k in KEYS if k != "lease_epoch")
            or not _v11c_sha(expected["scope_sha"])):
        return hold("INVALID_BINDING")
    if not isinstance(events, list) or len(events) < 2 or not all(bound(e) for e in events):
        return hold("ATTEMPT_OR_SCOPE_MISMATCH")
    ids = [e.get("receipt_id") for e in events]
    seq = [e.get("seq") for e in events]
    if (any(not _v11c_word(i) for i in ids) or len(set(ids)) != len(ids)
            or any(type(s) is not int or s < 0 for s in seq) or any(a >= b for a, b in zip(seq, seq[1:]))):
        return hold("REPLAY_OR_ORDER")
    stages = [e.get("stage") for e in events]
    reuse = stages == ["reuse", "verify"]
    if not reuse and stages != ["recommend", "deliver", "read", "use", "verify"]:
        return hold("CONSUMPTION_CHAIN_MISSING")
    action, verify = events[-2:]
    artifact = action.get("artifact_sha")
    if not _v11c_sha(artifact) or verify.get("artifact_sha") != artifact:
        return hold("ARTIFACT_MISMATCH")
    if not _v11c_rc0(action.get("rc")) or not _v11c_rc0(verify.get("rc")) or verify.get("semantic") != "PASS":
        return hold("EXEC_OR_VERIFY_FAILED")
    reviewer = verify.get("reviewer")
    actor = expected["worker"]
    if not _v11c_word(reviewer) or reviewer == actor:
        return hold("INDEPENDENT_REVIEW_MISSING")
    if reuse:
        old = verified_original
        if (not isinstance(old, dict) or old.get("independent_pass") is not True or old.get("artifact_sha") != artifact
                or not _v11c_word(action.get("original_receipt_id")) or old.get("receipt_id") != action.get("original_receipt_id")
                or not all(k in old and type(old[k]) is type(expected[k]) and old[k] == expected[k] for k in EQUIV)):
            return hold("STALE_OR_UNVERIFIED_ORIGINAL")
    elif not _v11c_word(action.get("recipe_rev")) or not all(e.get("recipe_rev") == action.get("recipe_rev") for e in events):
        return hold("RECIPE_VERSION_MISMATCH")
    known = bound(meter) and meter.get("coverage_complete") is True and type(meter.get("model_calls")) is int and meter["model_calls"] >= 0
    calls = meter["model_calls"] if known else None
    classification = ("REUSED_NO_NEW_MODEL" if reuse else "EXECUTED_NO_MODEL") if calls == 0 else ("REUSED_MODEL_CALLS" if reuse else "EXECUTED_MODEL_CALLS") if calls is not None else "USAGE_UNKNOWN"
    return {"allow_close": True, "reason": "PASS", "class": classification, "new_model_calls": calls, "recipe_executed": not reuse}


def v11_consumption_check(receipt=None, expected=None, events=None, meter=None, verified_original=None):
    """작업코어 영수증(dict)의 정본 소비 사슬(receipt['consumption'])을 계약으로 판정. 없으면 USAGE_UNKNOWN."""
    if not v11_consumption_on():
        return None
    try:
        if isinstance(receipt, dict):
            blk = receipt.get("consumption")
            if isinstance(blk, dict):
                if expected is None:
                    expected = blk.get("expected")
                if events is None:
                    events = blk.get("events")
                if meter is None:
                    meter = blk.get("meter")
                if verified_original is None:
                    verified_original = blk.get("verified_original")
        if expected is not None and events is not None:
            return contract(expected, events, meter, verified_original)
    except Exception as exc:
        return {"allow_close": False, "reason": "ADAPTER_ERROR:" + type(exc).__name__, "class": "UNKNOWN"}
    return {"allow_close": False, "reason": "EVIDENCE_MISSING", "class": "USAGE_UNKNOWN"}


# ══════════════════ 261228-5MAPS 슬롯4: 성과지도(map5) 얇은 연결 ══════════════════
#   집계(record_saved_skills) 시 소비 판정에서 billing_class·model_calls 를 분리하고
#   CANDIDATE→VERIFIED→LIVE 2주기 승격을 five_maps_guard.map5_outcome_gate 로만 허용한다.
#   - free(무료 API 호출) ≠ 0토큰, unknown(호출 수 미확인) ≠ 0 → 승격 불가
#   - LIVE 승격은 VERIFIED + 자연 2주기 + 독립 판정 + 실소비 영수증 + is_true_zero_token 모두 충족 때만
#   - 부품 import 실패 또는 MAP5_PACK_V1=0 → None(기존 동작 그대로, 추가 필드 없음)
MAP5_FLAG = 'MAP5_PACK_V1'
MAP5_MANIFEST_PATH = Path.home() / '.hermes/runtime/state/skill_usage_map5_manifest.json'
MAP5_STATES = ('CANDIDATE', 'VERIFIED', 'LIVE')


def map5_enabled():
    """261228-5MAPS: 기본 ON. MAP5_PACK_V1=0(롤백)이면 기존 동작 그대로."""
    return str(os.environ.get(MAP5_FLAG, '1')).strip().lower() not in ('0', 'false', 'off', 'no')


def _map5_guard():
    """five_maps_guard 부품 지연 import. 롤백/import 실패 → None(기존 동작 유지)."""
    if not map5_enabled():
        return None
    try:
        here = str(Path(__file__).resolve().parent)
        if here not in sys.path:
            sys.path.insert(0, here)
        from zr_modules import five_maps_guard as _g
        if not _g.is_enabled():
            return None
        return _g
    except Exception:
        return None


def map5_classify_consumption(v11c):
    """소비 계약 판정(v11_consumption_check)에서 (billing_class, model_calls) 분리.
    무료(free) 호출은 0토큰이 아니고, 확인 안 된 호출 수(unknown)는 0으로 보지 않는다."""
    if not isinstance(v11c, dict):
        return 'unknown', None
    calls = v11c.get('new_model_calls')
    if type(calls) is not int or calls < 0:
        return 'unknown', None
    cls = str(v11c.get('class') or '')
    if calls == 0 and cls in ('REUSED_NO_NEW_MODEL', 'EXECUTED_NO_MODEL'):
        return 'zero_token', 0
    return 'free', calls


def map5_outcome_check(current_state, target_state, billing_class, model_calls,
                       cohort_match=True, natural_cycles_passed=0,
                       has_independent_verdict=False, has_actual_consume_receipt=False):
    """map5_outcome_gate 얇은 래퍼. 부품 불가(롤백/실패)면 None → 호출자는 기존 동작 유지."""
    g = _map5_guard()
    if g is None:
        return None
    try:
        return g.map5_outcome_gate(current_state, target_state, billing_class, model_calls,
                                   cohort_match, natural_cycles_passed,
                                   has_independent_verdict, has_actual_consume_receipt)
    except Exception:
        return None


def map5_write_manifest_snapshot(g=None):
    """승격이 실제로 일어났을 때만 build_manifest() 결과를 flock 원자적 쓰기로 스냅샷에 남긴다."""
    g = g or _map5_guard()
    if g is None:
        return None
    try:
        payload = g.build_manifest()
        res = g.atomic_write_json_flock(MAP5_MANIFEST_PATH, Path(str(MAP5_MANIFEST_PATH) + '.lock'), payload)
        return {'ok': bool(res.get('ok')), 'path': res.get('path'), 'sha256': res.get('sha256')}
    except Exception as exc:
        return {'ok': False, 'error': type(exc).__name__}


def map5_record_promotion(data, skill_names, v11c, vr, now):
    """261228-5MAPS: 새 영수증(자연 주기 1회)마다 스킬 승격 상태를 map5_outcome_gate 로만 전이한다.
    CANDIDATE → VERIFIED(호출 수 확인) → LIVE(VERIFIED + 자연 2주기 + 독립 판정 + 실소비 영수증 + 진짜 0토큰).
    부품 불가(롤백/import 실패)면 None → 기존 동작 그대로(추가 필드 없음)."""
    g = _map5_guard()
    if g is None:
        return None
    billing_class, model_calls = map5_classify_consumption(v11c)
    independent_ok = bool(vr.get('verified') is True and (vr.get('receipt_sha') or vr.get('receipt_id')))
    consume_ok = bool(isinstance(v11c, dict) and v11c.get('allow_close') is True)
    skills = data.get('skills') if isinstance(data.get('skills'), dict) else {}
    promoted = []
    states = {}
    for nm in skill_names:
        e = skills.get(nm)
        if not isinstance(e, dict):
            continue
        state = str(e.get('m5_state') or 'CANDIDATE').upper()
        if state not in MAP5_STATES:
            state = 'CANDIDATE'
        cycles = int(e.get('m5_cycles') or 0) + 1
        e['m5_cycles'] = cycles
        verdict = None
        if state == 'CANDIDATE':
            verdict = map5_outcome_check('CANDIDATE', 'VERIFIED', billing_class, model_calls,
                                         cohort_match=True, natural_cycles_passed=cycles,
                                         has_independent_verdict=independent_ok,
                                         has_actual_consume_receipt=consume_ok)
            if isinstance(verdict, dict) and verdict.get('allow') is True:
                state = 'VERIFIED'
                promoted.append(nm)
        elif state == 'VERIFIED':
            verdict = map5_outcome_check('VERIFIED', 'LIVE', billing_class, model_calls,
                                         cohort_match=True, natural_cycles_passed=cycles,
                                         has_independent_verdict=independent_ok,
                                         has_actual_consume_receipt=consume_ok)
            if isinstance(verdict, dict) and verdict.get('allow') is True and verdict.get('is_true_zero_token') is True:
                state = 'LIVE'
                promoted.append(nm)
            elif isinstance(verdict, dict) and verdict.get('allow') is True:
                verdict = dict(verdict, allow=False, reason='not_true_zero_token')
        e['m5_state'] = state
        if isinstance(verdict, dict):
            e['m5_last_gate'] = {'at': now, 'billing_class': billing_class, 'model_calls': model_calls,
                                 'allow': verdict.get('allow') is True, 'reason': str(verdict.get('reason') or ''),
                                 'is_true_zero_token': verdict.get('is_true_zero_token')}
        states[nm] = state
    manifest = map5_write_manifest_snapshot(g) if promoted else None
    return {'billing_class': billing_class, 'model_calls': model_calls,
            'promoted': promoted, 'states': states, 'manifest': manifest}


def split_enabled():
    """261227-363: 기본 ON. GITBAP3_LOOP_V1=0 또는 SKILL_USAGE_SPLIT_V1=0 이면 옛 동작(롤백)."""
    if str(os.environ.get(GITBAP3_ENV, '1')).strip() == '0':
        return False
    return str(os.environ.get(SPLIT_ENV, '1')).strip() != '0'



def real_saved_only_enabled():
    """기본 ON(1). REAL_SAVED_ONLY_V1=0 이면 옛 동작(롤백)."""
    return str(os.environ.get(REAL_SAVED_ENV, '1')).strip() != '0'


def _receipt_paths(runs_dir=None):
    base = Path(runs_dir) if runs_dir else WORK_CORE_RUNS_DIR
    for d in (base, base / '_archive'):
        try:
            if d.is_dir():
                for p in sorted(d.glob('run_*.json')):
                    yield p
        except OSError:
            continue


def consume_receipt_strict_enabled():
    """261228 CONSUME_RECEIPT_STRICT_V1(기본 1, =0 롤백): '실제 소비' 영수증에 lease_id + input_sha256 + runner rc==0 증거를 요구.
    없으면 PLAN_ONLY_NOT_CONSUMED 로 거부(used_success_count·절감 집계 0)."""
    return str(os.environ.get('CONSUME_RECEIPT_STRICT_V1', '1')).strip().lower() not in ('0', 'false', 'off', 'no')


def _consume_receipt_evidence(d):
    """work_core 영수증 dict의 소비 증거 3종 검사 → (ok, reason).
    lease_id(lease_token·lease_epoch>=1) + input_sha256(input_rev/stable_input_rev) + runner rc==0(rc 또는 verify.rc)."""
    if not isinstance(d, dict):
        return False, 'not_dict'
    if not str(d.get('lease_token') or '').strip():
        return False, 'lease_id_missing'
    if not (type(d.get('lease_epoch')) is int and d.get('lease_epoch') >= 1):
        return False, 'lease_epoch_missing'
    _ir = str(d.get('input_rev') or d.get('stable_input_rev') or '').strip().lower()
    if _ir.startswith('sha256:'):
        _ir = _ir[7:]
    if not _v11c_sha(_ir):
        return False, 'input_sha256_missing'
    _v = d.get('verify') if isinstance(d.get('verify'), dict) else {}
    _rcs = (d.get('rc'), _v.get('rc'))
    if any(_x is not None and not (type(_x) is int and _x == 0) for _x in _rcs):
        return False, 'runner_rc_nonzero'
    if not any(type(_x) is int and _x == 0 for _x in _rcs):
        return False, 'runner_rc_missing'
    return True, 'ok'


def verify_saved_receipt(ticket, lease_token=None, runs_dir=None):
    """같은 티켓의 '실제 무토큰 검증 완료' work_core 영수증이 있는지 확인한다.

    조건: ticket 일치(+ lease_token 이 주어지면 일치), slot_saved is True,
          verify.ok is True, outcome == 'CANDIDATE_DONE', status == 'READY_TO_CLOSE'.
    최신 영수증부터 본다. 반환 dict: verified / reason / receipt / receipt_name.
    """
    tk = str(ticket or '').strip()
    if not tk:
        return {"verified": False, "reason": "no_ticket", "receipt": None, "receipt_name": None}
    lt = str(lease_token or '').strip()
    found_any = False
    lease_ok_any = False
    saw_slot_saved = False
    consume_miss = None
    for p in sorted(_receipt_paths(runs_dir), key=lambda x: x.name, reverse=True):
        try:
            _raw = p.read_bytes()
            d = json.loads(_raw.decode('utf-8', 'replace'))
        except Exception:
            continue
        if not isinstance(d, dict):
            continue
        if str(d.get('ticket') or '').strip() != tk:
            continue
        found_any = True
        if lt and str(d.get('lease_token') or '').strip() != lt:
            continue
        lease_ok_any = True
        if d.get('slot_saved') is not True:
            continue
        saw_slot_saved = True
        if d.get('status') != 'READY_TO_CLOSE' or d.get('outcome') != 'CANDIDATE_DONE':
            continue
        v = d.get('verify')
        if not (isinstance(v, dict) and v.get('ok') is True):
            continue
        if consume_receipt_strict_enabled():  # 261228 CONSUME_RECEIPT_STRICT_V1: lease + input_sha256 + runner rc==0 영수증만 소비로 인정
            _ev_ok, _ev_why = _consume_receipt_evidence(d)
            if not _ev_ok:
                consume_miss = _ev_why
                continue
        return {"verified": True, "reason": "ok", "receipt": str(p), "receipt_name": p.name,
                "receipt_id": str(d.get('receipt_id') or d.get('run_id') or '').strip(),
                "receipt_sha": hashlib.sha256(_raw).hexdigest()}
    if not found_any:
        return {"verified": False, "reason": "receipt_missing", "receipt": None, "receipt_name": None}
    if lt and not lease_ok_any:
        return {"verified": False, "reason": "lease_token_mismatch", "receipt": None, "receipt_name": None}
    if not saw_slot_saved:
        return {"verified": False, "reason": "slot_saved_not_true", "receipt": None, "receipt_name": None}
    if consume_miss:
        return {"verified": False, "reason": "PLAN_ONLY_NOT_CONSUMED:" + consume_miss, "receipt": None, "receipt_name": None}
    return {"verified": False, "reason": "receipt_not_verified", "receipt": None, "receipt_name": None}


def ensure_file(path: Path):
    path.parent.mkdir(parents=True, exist_ok=True)
    if not path.exists():
        path.write_text(json.dumps({"version":1,"last_updated":datetime.now(timezone.utc).isoformat(),"total_skills":0,"skills":{}}, ensure_ascii=False))

def load_usage(path: Path) -> dict:
    ensure_file(path)
    return json.loads(path.read_text())

def save_usage(path: Path, data: dict):
    """운영 파일 보호장치를 적용해 저장한다."""
    # 보호 1: 운영 경로 검증
    expected = (Path.home() / '.hermes/runtime/state/skill_usage.json').resolve()
    if path.resolve() != expected:
        raise ValueError(f"운영 파일 경로 위반: {path} (expected: {expected})")

    # 보호 2: 빈 덮어쓰기 차단
    if not data.get('skills'):
        raise ValueError("운영 파일 덮어쓰기 차단: skills가 비어있음")

    # 보호 3: 쓰기 전 백업
    backup_path = path.parent / (path.name + '.bak')
    if path.exists():
        backup_path.write_bytes(path.read_bytes())

    path.write_text(json.dumps(data, ensure_ascii=False, indent=2))


def record_skills(skill_names, kind='lookup'):
    """운영 skill_usage.json에 사용 기록을 추가한다.

    261227-363: 분리 집계 ON 이면 kind='lookup'(기본)은 lookup_count 만, kind='used_success'는
    used_success_count 와 last_used_at 을 올린다. 롤백(SPLIT_ENV=0 / GITBAP3_LOOP_V1=0)이면 옛 동작 그대로.
    """
    # 보호 4: 시험 데이터 필터
    skill_names = [n for n in skill_names if not str(n).startswith('test_')]
    if not skill_names:
        return
    if kind not in ('lookup', 'used_success'):
        kind = 'lookup'
    split = split_enabled()

    data = load_usage(SKILL_USAGE_PATH)
    now = datetime.now(timezone.utc).isoformat()
    data['last_updated'] = now
    data['version'] = 2  # 갈래A 정본 스키마
    if split:
        data['usage_split_version'] = 1
    for name in skill_names:
        entry = data['skills'].setdefault(name, {
            'view_count': 0,
            'last_viewed_at': None,
            'last_used_at': None,
            'first_seen_at': now,
            'source': 'auto'
        })
        entry['view_count'] = entry.get('view_count', 0) + 1
        entry['last_viewed_at'] = now
        if split:
            _ensure_split_fields(entry)
            if kind == 'used_success':
                entry['used_success_count'] += 1
                entry['last_used_at'] = now
                entry['last_used_success_at'] = now
            else:
                entry['lookup_count'] += 1
            _ensure_split_fields(entry)
        else:
            entry['last_used_at'] = now
    data['total_skills'] = len(data['skills'])
    save_usage(SKILL_USAGE_PATH, data)
    # append session log
    with SESSION_LOG_PATH.open('a', encoding='utf-8') as f:
        row = {'ts': now, 'skills': skill_names}
        if split:
            row['kind'] = kind
        f.write(json.dumps(row, ensure_ascii=False) + '\n')


def _split_counts(entry):
    e = entry if isinstance(entry, dict) else {}
    def _i(k):
        try:
            return int(e.get(k) or 0)
        except (TypeError, ValueError):
            return 0
    return _i('lookup_count'), _i('used_success_count'), _i('wrong_recommend_count'), _i('missed_count')


def skill_hit_rate(entry):
    """적중률 = 실제 업무 해결 / (실제 해결 + 오추천). 기록이 없으면 0.0."""
    _lookup, used, wrong, _missed = _split_counts(entry)
    denom = used + wrong
    return round(used / denom, 4) if denom else 0.0


def skill_priority_score(entry):
    """적중률 높은 레시피·스킬을 상단으로 올리는 우선순위 점수.

    베이즈 평활 적중률 (해결+1)/(해결+오추천+2)×100 + 실제 해결 가산 − 놓친 누락 감점.
    """
    _lookup, used, wrong, missed = _split_counts(entry)
    smoothed = (used + 1.0) / (used + wrong + 2.0)
    return round(smoothed * 100.0 + min(used, 100) * 0.5 - min(missed, 100) * 1.0, 3)


def _ensure_split_fields(entry):
    """기존 v2 엔트리에 분리 집계 필드를 추가하고 적중률·우선순위를 갱신한다."""
    for k in SPLIT_COUNTERS:
        try:
            entry[k] = int(entry.get(k) or 0)
        except (TypeError, ValueError):
            entry[k] = 0
    entry['hit_rate'] = skill_hit_rate(entry)
    entry['priority_score'] = skill_priority_score(entry)
    return entry


def record_counter(skill_names, kind, reason=''):
    """오추천(wrong)·놓친 누락(missed) 카운터를 기록한다(261227-363·80·125·S39·S70).

    kind='wrong'  : 추천·조회했지만 실제 업무 해결로 이어지지 않은 오추천
    kind='missed' : 기존 레시피·스킬이 있었는데 추천·사용되지 않은 놓친 누락
    롤백: GITBAP3_LOOP_V1=0 또는 SKILL_USAGE_SPLIT_V1=0 이면 기록하지 않는다.
    """
    if kind not in ('wrong', 'missed'):
        raise ValueError('kind must be wrong|missed')
    if not split_enabled():
        return {'recorded': False, 'split': False, 'kind': kind, 'reason': 'rollback_switch'}
    names = [n for n in (skill_names or []) if not str(n).startswith('test_')]
    if not names:
        return {'recorded': False, 'split': True, 'kind': kind, 'reason': 'no_skills'}
    field = 'wrong_recommend_count' if kind == 'wrong' else 'missed_count'
    data = load_usage(SKILL_USAGE_PATH)
    now = datetime.now(timezone.utc).isoformat()
    data['last_updated'] = now
    data['usage_split_version'] = 1
    for name in names:
        entry = data['skills'].setdefault(name, {
            'view_count': 0, 'last_viewed_at': None, 'last_used_at': None,
            'first_seen_at': now, 'source': 'auto'})
        _ensure_split_fields(entry)
        entry[field] += 1
        entry['last_wrong_at' if kind == 'wrong' else 'last_missed_at'] = now
        if reason:
            entry['last_counter_reason'] = str(reason)[:160]
        _ensure_split_fields(entry)
    data['total_skills'] = len(data['skills'])
    save_usage(SKILL_USAGE_PATH, data)
    # 261228 구조개선-6: 오추천·누락을 교정 피드백 1줄로 남긴다(calibrate_scan 재료, 실패해도 기록은 그대로).
    try:
        _m = _learn_loop_wire()
        if _m is not None:
            _m.note_feedback(kind, names, reason=reason)
    except Exception:
        pass
    return {'recorded': True, 'split': True, 'kind': kind, 'field': field, 'skills': names}


def _read_usage_readonly():
    try:
        return json.loads(SKILL_USAGE_PATH.read_text(encoding='utf-8'))
    except Exception:
        return {}


def ranked_skills(limit=None, min_used=0, prefix=None):
    """적중률·우선순위 높은 순으로 스킬·레시피를 돌려준다(261227-363·173). 읽기 전용."""
    data = _read_usage_readonly()
    skills = data.get('skills') if isinstance(data, dict) else {}
    if not isinstance(skills, dict):
        skills = {}
    rows = []
    for name, entry in skills.items():
        if not isinstance(entry, dict):
            continue
        if prefix and not str(name).startswith(prefix):
            continue
        lookup, used, wrong, missed = _split_counts(entry)
        if used < int(min_used or 0):
            continue
        rows.append({
            'name': name,
            'priority_score': skill_priority_score(entry),
            'hit_rate': skill_hit_rate(entry),
            'used_success_count': used,
            'lookup_count': lookup,
            'wrong_recommend_count': wrong,
            'missed_count': missed,
            'last_used_at': entry.get('last_used_at'),
        })
    rows.sort(key=lambda r: (-r['priority_score'], -r['used_success_count'], -r['hit_rate'], r['name']))
    if limit:
        rows = rows[:int(limit)]
    return rows


def rank_order(names):
    """후보 이름 목록을 적중률·우선순위 높은 순으로 정렬한다(모르는 이름·동점은 원래 순서 유지).

    261227-363(173): recipe_exec_engine 등 추천·매칭 소비자가 적중률 높은 레시피를 상단에 두게 한다.
    """
    names = list(names or [])
    data = _read_usage_readonly()
    skills = data.get('skills') if isinstance(data, dict) else {}
    if not isinstance(skills, dict):
        skills = {}
    scored = []
    for idx, nm in enumerate(names):
        entry = skills.get(nm) if isinstance(skills.get(nm), dict) else {}
        scored.append((-float(skill_priority_score(entry)), -int(entry.get('used_success_count') or 0), idx, nm))
    scored.sort()
    return [nm for _s, _u, _i, nm in scored]


def format_ranking(rows):
    if not rows:
        return '[skill_rank] 기록 없음'
    lines = ['[skill_rank] 적중률·우선순위 높은 순 (lookup=단순조회 · used=실제해결 · wrong=오추천 · missed=누락)']
    for i, r in enumerate(rows, 1):
        lines.append(f"  {i}. {r['name']} — score={r['priority_score']} hit={r['hit_rate']} · "
                     f"used={r['used_success_count']} lookup={r['lookup_count']} "
                     f"wrong={r['wrong_recommend_count']} missed={r['missed_count']}")
    return '\n'.join(lines)


def receipt_idempotent_enabled():
    """261228 SKILL_RECEIPT_IDEMPOTENT_V1(기본 1, =0 롤백): 영수증 멱등 지문(receipt_id/sha) 중복 집계 차단 + 호출 직렬화."""
    return str(os.environ.get('SKILL_RECEIPT_IDEMPOTENT_V1', '1')).strip().lower() not in ('0', 'false', 'off', 'no')


def _receipt_fp(vr):
    """같은 영수증을 파일명이 달라도 알아보는 지문 — receipt_id 우선, 없으면 영수증 파일 sha256."""
    rid = str((vr or {}).get('receipt_id') or '').strip()
    if rid:
        return 'id:' + rid
    sha = str((vr or {}).get('receipt_sha') or '').strip()
    if sha:
        return 'sha:' + sha
    return ''


def record_saved_skills(skill_names, ticket, lease_token=None, runs_dir=None):
    """261227-40: 영수증이 확인된 무토큰 작업만 '절감'으로 집계한다.

    REAL_SAVED_ONLY_V1=0(롤백)이면 영수증 없이도 옛처럼 기록한다.
    같은 (ticket, receipt) 세대는 한 번만 센다(재호출 중복 0).
    """
    names = [n for n in (skill_names or []) if not str(n).startswith('test_')]
    tk = str(ticket or '').strip()
    gate_on = real_saved_only_enabled()
    vr = {"verified": None, "reason": "gate_off", "receipt": None, "receipt_name": None}
    if gate_on:
        vr = verify_saved_receipt(tk, lease_token=lease_token, runs_dir=runs_dir)
        if not vr.get("verified"):
            return {"recorded": False, "gated": True, "reason": vr.get("reason"),
                    "ticket": tk, "receipt": None}
    elif not tk:
        return {"recorded": False, "gated": False, "reason": "no_ticket", "ticket": tk, "receipt": None}
    if not names:
        return {"recorded": False, "gated": gate_on, "reason": "no_skills", "ticket": tk,
                "receipt": vr.get("receipt_name")}

    _idem = receipt_idempotent_enabled()
    _lock_fh = None
    _fcntl = None
    if _idem:
        import fcntl as _fcntl
        _lock_fh = open(str(SKILL_USAGE_PATH) + '.lock', 'a')
        _fcntl.flock(_lock_fh.fileno(), _fcntl.LOCK_EX)
    try:
        # 261227-437: 같은 (ticket, receipt) 재호출은 used_success 도 중복 집계 0
        _pre = load_usage(SKILL_USAGE_PATH)
        _pre_items = ((_pre.get('savings') or {}).get('items') or {}) if isinstance(_pre.get('savings'), dict) else {}
        _key = "%s|%s" % (tk, vr.get('receipt_name') or 'no_receipt')
        _fp = _receipt_fp(vr) if (gate_on and _idem) else ''
        _rid = str(vr.get('receipt_id') or '').strip()
        _dup_by_fp = False
        if _fp:
            for _v in _pre_items.values():
                if not isinstance(_v, dict):
                    continue
                if _v.get('receipt_fp') == _fp or (_rid and str(_v.get('receipt_id') or '').strip() == _rid):
                    _dup_by_fp = True
                    break
        if _key in _pre_items or _dup_by_fp:
            _dupres = {"recorded": True, "gated": gate_on, "new_saving": False,
                       "savings_count": int((_pre.get('savings') or {}).get('count') or 0),
                       "ticket": tk, "receipt": vr.get('receipt_name'), "duplicate": True}
            if _dup_by_fp:
                _dupres["duplicate_by"] = "receipt_fp"
                _dupres["receipt_fp"] = _fp
            return _dupres
        # 261228 KODEX3 V1.1 P0-4 V11_CONSUMPTION_CONTRACT_V1: 영수증의 소비 사슬을 계약으로 판정(계약 위반 영수증만 차단, 증거 없으면 USAGE_UNKNOWN).
        _v11c = None
        if v11_consumption_on():
            try:
                _rd = None
                _rp = vr.get('receipt')
                if _rp:
                    _rd = json.loads(Path(_rp).read_text(encoding='utf-8', errors='replace'))
            except Exception:
                _rd = None
            _v11c = v11_consumption_check(receipt=_rd)
            if isinstance(_v11c, dict) and _v11c.get('allow_close') is False and _v11c.get('reason') != 'EVIDENCE_MISSING':
                return {'recorded': False, 'gated': True, 'reason': 'v11_consumption:' + str(_v11c.get('reason')),
                        'class': _v11c.get('class'), 'ticket': tk, 'receipt': vr.get('receipt_name'),
                        'consumption': _v11c}
        record_skills(names, kind='used_success')

        data = load_usage(SKILL_USAGE_PATH)
        sav = data.get('savings')
        if not isinstance(sav, dict):
            sav = {}
            data['savings'] = sav
        items = sav.get('items')
        if not isinstance(items, dict):
            items = {}
            sav['items'] = items
        now = datetime.now(timezone.utc).isoformat()
        key = "%s|%s" % (tk, vr.get('receipt_name') or 'no_receipt')
        newly = key not in items
        _m5 = None
        if newly:
            # 261228-5MAPS 성과지도(map5): 새 영수증(자연 주기 1회)마다 CANDIDATE→VERIFIED→LIVE 승격 판정.
            _m5 = map5_record_promotion(data, names, _v11c, vr, now)
        if newly:
            items[key] = {
                "ticket": tk,
                "receipt": vr.get("receipt_name"),
                "receipt_path": vr.get("receipt"),
                "skills": names,
                "at": now,
                "lease_token_checked": bool(str(lease_token or '').strip()),
            }
            if _idem and _fp:
                items[key]["receipt_fp"] = _fp
            if _idem and _rid:
                items[key]["receipt_id"] = _rid
            if token_attribution_on():
                try:
                    items[key]["token_attribution"] = ticket_token_attribution(tk)
                except Exception:
                    pass
            if _m5 is not None:
                items[key]["map5"] = {"billing_class": _m5.get("billing_class"),
                                      "model_calls": _m5.get("model_calls"),
                                      "promoted": _m5.get("promoted")}
            sav['count'] = int(sav.get('count') or 0) + 1
            sav['last_at'] = now
            sav['version'] = 1
            sav['mode'] = 'receipt_verified' if gate_on else 'gate_off'
            for nm in names:
                e = data.get('skills', {}).get(nm)
                if isinstance(e, dict):
                    e['saved_count'] = int(e.get('saved_count') or 0) + 1
            save_usage(SKILL_USAGE_PATH, data)
        _res = {"recorded": True, "gated": gate_on, "new_saving": newly,
                "savings_count": int(sav.get('count') or 0), "ticket": tk,
                "receipt": vr.get("receipt_name")}
        if _fp:
            _res["receipt_fp"] = _fp
        if _v11c is not None:
            _res["consumption"] = _v11c
        if _m5 is not None:
            _res["map5"] = {"billing_class": _m5.get("billing_class"),
                            "model_calls": _m5.get("model_calls"),
                            "promoted": _m5.get("promoted"),
                            "states": _m5.get("states"),
                            "manifest": _m5.get("manifest")}
        return _res
    finally:
        if _lock_fh is not None:
            try:
                _fcntl.flock(_lock_fh.fileno(), _fcntl.LOCK_UN)
            except Exception:
                pass
            _lock_fh.close()


# ══════════════════ 261230 ROUTER_3AXIS_EXEC_V1: 추천 → 사용 영수증 자동 연결 ══════════════════
#  왜: 추천(skill_routing_ledger.jsonl) 48h ~1,000건 대비 used_success_count 합 1건(12-27 수동 1건).
#      used_success_count 를 올리는 곳은 record_skills(kind='used_success') 의 entry['used_success_count'] += 1
#      한 줄뿐이고, 그걸 부르는 입구는 --ticket CLI(record_saved_skills) 하나뿐인데 자동 호출자가 0이었다.
#      게다가 그 게이트는 slot_saved is True 인 영수증만 통과시켜 최신 work_core 영수증 대부분을 거부했다.
#  해법(새 DB·새 코어·새 데몬 0): work_core 완료 영수증(run_*.json)에 이미 실측으로 박혀 있는
#      skill_real_use.counted(has_lease·artifact_sha256·rc==0 → VERIFIED_REAL_USE) 만 읽어
#      skill_usage.json 의 used_success_count 로 자동으로 올린다. counted_n == 0 이면 아무것도 올리지 않는다.
#  멱등: 같은 (run_id|스킬) 은 한 번만 센다 → skill_usage.json['router_3axis_exec']['seen'].
#  롤백(1초): ROUTER_3AXIS_EXEC_V1=0 → 아무것도 하지 않음(flag_off).
ROUTER_3AXIS_EXEC_FLAG = 'ROUTER_3AXIS_EXEC_V1'
ROUTER_3AXIS_SEEN_MAX = 1000


def router_3axis_exec_enabled():
    """기본 ON. ROUTER_3AXIS_EXEC_V1=0 이면 롤백(이 다리는 아무것도 하지 않는다)."""
    return str(os.environ.get(ROUTER_3AXIS_EXEC_FLAG, '1')).strip().lower() not in ('0', 'false', 'off', 'no')


def _r3e_receipt_ok(d):
    """완료 영수증 dict 가 '실측 사용'을 증명하는지 — 기존 slot_saved 게이트와 별개로
    skill_real_use.counted(work_core stamp_skill_real_use 실측)만 근거로 본다."""
    if not isinstance(d, dict):
        return False, 'not_dict'
    if d.get('status') != 'READY_TO_CLOSE':
        return False, 'status:' + str(d.get('status'))
    if d.get('outcome') != 'CANDIDATE_DONE':
        return False, 'outcome:' + str(d.get('outcome'))
    v = d.get('verify') if isinstance(d.get('verify'), dict) else {}
    if v.get('ok') is not True:
        return False, 'verify_not_ok'
    rc = d.get('rc')
    if type(rc) is int and rc != 0:
        return False, 'rc_nonzero'
    if rc is None and v.get('rc') != 0:
        return False, 'rc_missing'
    sru = d.get('skill_real_use')
    if not isinstance(sru, dict) or not sru.get('measured'):
        return False, 'skill_real_use_missing'
    try:
        if int(sru.get('counted_n') or 0) <= 0:
            return False, 'counted_zero'
    except (TypeError, ValueError):
        return False, 'counted_invalid'
    return True, 'ok'


def _r3e_receipt_files(runs_dir=None):
    base = Path(runs_dir) if runs_dir else WORK_CORE_RUNS_DIR
    out = []
    for d in (base, base / '_archive'):
        try:
            if d.is_dir():
                out.extend(d.glob('run_*.json'))
        except OSError:
            continue
    return out


def record_real_use_from_receipts(runs_dir=None, usage_path=None, max_receipts=400, dry_run=False):
    """work_core 영수증의 skill_real_use.counted → skill_usage.json used_success_count 자동 연결.

    반환: {ok, flag, recorded, recorded_events:[{ticket,skill,receipt}], scanned_receipts,
           already_seen, usage_path, saved, reason?}
    롤백: ROUTER_3AXIS_EXEC_V1=0 → flag_off · recorded 0 (아무 파일도 건드리지 않는다).
    """
    if not router_3axis_exec_enabled():
        return {'ok': False, 'flag': ROUTER_3AXIS_EXEC_FLAG, 'flag_off': True,
                'recorded': 0, 'recorded_events': [], 'scanned_receipts': 0, 'already_seen': 0}
    up = Path(usage_path) if usage_path else SKILL_USAGE_PATH
    op = up.resolve() == (Path.home() / '.hermes/runtime/state/skill_usage.json').resolve()
    lock_fh = None
    try:
        if op:
            import fcntl as _fcntl
            lock_fh = open(str(up) + '.lock', 'a')
            _fcntl.flock(lock_fh.fileno(), _fcntl.LOCK_EX)
        try:
            data = json.loads(up.read_text(encoding='utf-8'))
        except Exception:
            data = {'version': 1, 'last_updated': datetime.now(timezone.utc).isoformat(),
                    'total_skills': 0, 'skills': {}}
        if not isinstance(data, dict) or not isinstance(data.get('skills'), dict):
            return {'ok': False, 'flag': ROUTER_3AXIS_EXEC_FLAG, 'reason': 'usage_json_invalid',
                    'recorded': 0, 'recorded_events': [], 'scanned_receipts': 0, 'already_seen': 0,
                    'usage_path': str(up)}
        state = data.get('router_3axis_exec')
        if not isinstance(state, dict):
            state = {}
        seen = [str(x) for x in (state.get('seen') or []) if str(x).strip()]
        seen_set = set(seen)
        files = _r3e_receipt_files(runs_dir)
        try:
            files.sort(key=lambda p: p.stat().st_mtime, reverse=True)
        except OSError:
            pass
        scanned = 0
        already = 0
        events = []
        now_iso = datetime.now(timezone.utc).isoformat()
        split = split_enabled()
        for p in files[:int(max_receipts or 400)]:
            try:
                d = json.loads(p.read_text(encoding='utf-8', errors='replace'))
            except Exception:
                continue
            ok, _why = _r3e_receipt_ok(d)
            if not ok:
                continue
            scanned += 1
            rid = str(d.get('run_id') or p.stem)
            ticket = str(d.get('ticket') or '')
            counted = [str(x).strip() for x in ((d.get('skill_real_use') or {}).get('counted') or [])
                       if str(x).strip()]
            for nm in counted:
                if nm.startswith('test_'):
                    continue
                key = rid + '|' + nm
                if key in seen_set:
                    already += 1
                    continue
                entry = data['skills'].setdefault(nm, {
                    'view_count': 0, 'last_viewed_at': None, 'last_used_at': None,
                    'first_seen_at': now_iso, 'source': 'auto'})
                if split:
                    _ensure_split_fields(entry)
                    entry['used_success_count'] = int(entry.get('used_success_count') or 0) + 1
                    entry['last_used_success_at'] = now_iso
                    entry['last_used_at'] = now_iso
                    _ensure_split_fields(entry)
                else:
                    entry['last_used_at'] = now_iso
                entry['last_real_use_receipt'] = p.name
                entry['last_real_use_ticket'] = ticket
                seen_set.add(key)
                seen.append(key)
                events.append({'ticket': ticket, 'skill': nm, 'receipt': p.name})
        if events and not dry_run:
            state['version'] = 1
            state['flag'] = ROUTER_3AXIS_EXEC_FLAG
            state['last_run_at'] = now_iso
            state['last_recorded'] = events[-20:]
            state['recorded_total'] = int(state.get('recorded_total') or 0) + len(events)
            state['seen'] = seen[-ROUTER_3AXIS_SEEN_MAX:]
            data['router_3axis_exec'] = state
            data['last_updated'] = now_iso
            data['total_skills'] = len(data['skills'])
            if op:
                try:
                    (up.parent / (up.name + '.bak')).write_bytes(up.read_bytes())
                except OSError:
                    pass
            tmp = up.with_name('.%s.%d.tmp' % (up.name, os.getpid()))
            with tmp.open('wb') as tf:
                tf.write((json.dumps(data, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))
                tf.flush()
                os.fsync(tf.fileno())
            os.replace(tmp, up)
        return {'ok': True, 'flag': ROUTER_3AXIS_EXEC_FLAG, 'recorded': len(events),
                'recorded_events': events, 'scanned_receipts': scanned, 'already_seen': already,
                'usage_path': str(up), 'saved': bool(events and not dry_run), 'dry_run': bool(dry_run)}
    except Exception as exc:
        return {'ok': False, 'flag': ROUTER_3AXIS_EXEC_FLAG,
                'reason': 'error:' + type(exc).__name__ + ':' + str(exc)[:80],
                'recorded': 0, 'recorded_events': [], 'scanned_receipts': 0, 'already_seen': 0}
    finally:
        if lock_fh is not None:
            try:
                import fcntl as _fcntl2
                _fcntl2.flock(lock_fh.fileno(), _fcntl2.LOCK_UN)
            except Exception:
                pass
            lock_fh.close()


# ══════════════════ 261228 P10 토큰 귀속: perf.tokens ↔ llm-usage 티켓 귀속 ══════════════════
#   티켓 ID 귀속 필드: llm-usage.jsonl 의 row["ticket"] (llm_proxy LASTSHOT-2 / BOUNDARY_TRACE3_V1 기록).
#   엄격 분리: 측정 근거가 불완전하면 tokens=None · state='UNKNOWN' (0 으로 집계하지 않는다).
#   0 은 complete=True · expected_calls(int) · 측정 호출 수 == expected_calls · 합계 0 일 때만 MEASURED.
#   est=True(문자수/4 추정) 행은 measured 에서 빼고 estimate 로 분리, skipped/ok=False 행은 호출 수에서 뺀다.
#   롤백(1초): P10_TOKEN_ATTRIB_V1=0 → 귀속 필드를 붙이지 않는다(CLI --tokens 는 명시 호출만).


def token_attribution_on():
    return str(os.environ.get(TOKEN_ATTRIB_FLAG, '1')).strip().lower() not in ('0', 'false', 'off', 'no')


def _token_attribution_path(usage_path=None):
    return Path(usage_path) if usage_path else Path(
        os.environ.get(TOKEN_ATTRIB_PATH_ENV) or (Path.home() / '.hermes/logs/llm-usage.jsonl'))


def _iter_usage_rows(usage_path=None, max_bytes=TOKEN_ATTRIB_MAX_BYTES):
    """llm-usage.jsonl 꼬리(max_bytes)에서 dict 행만 순서대로 읽는다(읽기 전용)."""
    p = _token_attribution_path(usage_path)
    try:
        size = p.stat().st_size
        with p.open('rb') as fh:
            if size > max_bytes:
                fh.seek(size - max_bytes)
                fh.readline()
            for raw in fh:
                try:
                    row = json.loads(raw.decode('utf-8', 'ignore'))
                except Exception:
                    continue
                if isinstance(row, dict):
                    yield row
    except OSError:
        return


def ticket_token_attribution(ticket, usage_path=None, expected_calls=None, complete=False):
    """티켓 ID 로 llm-usage 행을 귀속한 perf.tokens 값. unknown(None) 과 측정 0 을 엄격히 분리한다."""
    tk = str(ticket or '').strip()
    out = {
        'ticket': tk, 'ticket_id': tk, 'field': 'ticket', 'source': 'llm-usage.jsonl',
        'state': 'UNKNOWN', 'tokens': None, 'in': None, 'out': None,
        'measured_calls': 0, 'skipped_calls': 0, 'invalid_calls': 0,
        'billed_failed_calls': 0, 'duplicate_rows': 0,
        'estimate': None, 'estimated_calls': 0,
        'measured_tokens': None, 'rows_scanned': 0, 'attributed_rows': 0,
        'expected_calls': expected_calls if type(expected_calls) is int else None,
        'complete': bool(complete is True), 'reason': 'no_ticket_id',
    }
    if not tk:
        return out
    in_sum = out_sum = est_sum = 0
    # 261230 P0-2 TOKEN_ATTRIB_DEDUP_BILLED_V1: (1) 같은 호출 행이 두 번 기록된 중복(재시도·스트림 최종본 재기록)은
    #   1건으로 센다 — 행 전체 지문(같은 ts·같은 수치)이 같을 때만. (2) ok=False 라도 provider 가 사용량을
    #   보고한 과금 실패(in+out>0·est 아님)는 버리지 않고 실측 합계에 남긴다. 롤백(1초): =0 → 종전 동작 그대로.
    _db_on = os.environ.get('TOKEN_ATTRIB_DEDUP_BILLED_V1', '1').strip().lower() not in ('0', 'false', 'off', 'no', '')
    _seen_fp = set()
    for row in _iter_usage_rows(usage_path):
        out['rows_scanned'] += 1
        if os.getenv("V02_USAGE_CONTEXT", "1") != "0" and "attribution_state" in row:
            if tk not in (row.get("ticket"), row.get("ticket_id")):
                continue
            if (row.get("attribution_ok") is not True or not row.get("caller")
                    or row.get("caller") in ("UNKNOWN","EMPTY_AGENT")
                    or row.get("ticket_id") != tk
                    or row.get("attribution_state") not in ("JOB","TICKET")
                    or (row.get("attribution_state") == "TICKET" and str(row.get("ticket") or row.get("ticket_id") or "").strip() != tk)
                    or (row.get("attribution_state") == "JOB" and not tk.startswith("job."))):
                out["invalid_calls"] += 1
                out["attributed_rows"] += 1
                continue
            if row.get("attribution_state") == "JOB":
                row = dict(row, ticket=tk)
        if str(row.get('ticket') or row.get('ticket_id') or '').strip() != tk:
            continue
        out['attributed_rows'] += 1
        if _db_on:
            try:
                _fp = json.dumps(row, ensure_ascii=False, sort_keys=True, separators=(',', ':'))
            except Exception:
                _fp = None
            if _fp is not None:
                if _fp in _seen_fp:
                    out['duplicate_rows'] += 1
                    continue
                _seen_fp.add(_fp)
        if row.get('skipped') is True:
            out['skipped_calls'] += 1
            continue
        a, b = row.get('in'), row.get('out')
        if row.get('ok') is False:
            if (_db_on and row.get('est') is not True
                    and type(a) is int and type(b) is int and a >= 0 and b >= 0 and (a + b) > 0):
                # 과금 실패(provider 가 usage 를 보고) — 실측 합계·호출 수에 남긴다(0 치환 아님).
                out['measured_calls'] += 1
                out['billed_failed_calls'] += 1
                in_sum += a
                out_sum += b
            else:
                out['skipped_calls'] += 1
            continue
        if row.get('est') is True:
            if type(a) is int and type(b) is int and a >= 0 and b >= 0:
                out['estimated_calls'] += 1
                est_sum += a + b
            else:
                out['invalid_calls'] += 1
            continue
        if type(a) is int and type(b) is int and a >= 0 and b >= 0:
            out['measured_calls'] += 1
            in_sum += a
            out_sum += b
        else:
            out['invalid_calls'] += 1
    if out['measured_calls'] > 0:
        out['measured_tokens'] = in_sum + out_sum
    if out['estimated_calls'] > 0:
        out['estimate'] = est_sum
    exp = out['expected_calls']
    if out['attributed_rows'] == 0 and not (out['complete'] and exp == 0):
        out['reason'] = 'no_ticket_rows'
        return out
    if not (out['complete'] and exp is not None and exp >= 0):
        out['reason'] = 'completeness_unverified'
        return out
    if out['invalid_calls'] > 0:
        out['reason'] = 'invalid_rows'
        return out
    if out['estimated_calls'] > 0:
        out['reason'] = 'estimate_only_or_mixed'
        return out
    if out['measured_calls'] != exp:
        out['reason'] = 'expected_calls_mismatch'
        return out
    out.update({'state': 'MEASURED', 'tokens': in_sum + out_sum, 'in': in_sum, 'out': out_sum,
                'reason': 'measured_complete'})
    return out


# ══════════════════ 261230-178 P0: 생산자 모델 호출 근거(token_call_evidence) ══════════════════
#   문제: 워커/러너가 실제로 만든 모델 호출 수·수집 완전성 근거를 영수증에 남기지 않아
#         stats_core 가 token_usage 를 EXACT 로 판정할 근거가 0건(EXACT=0)이었다.
#   해결: 모델을 실제로 부르는 생산자(backlog_worker_modules* exec_lanes.ask_llm 계열)가 자기 호출을 세어
#         state/token_call_evidence/<ticket>.json 에 expected_calls·complete 를 남기고,
#         combo_wave3_loops._c6_token_call_evidence 가 report 에 없을 때 이 파일을 읽는다.
#         · llm-usage 티켓 행 1개가 확실한 응답(프록시 비캐시 응답)만 기대 호출 수에 센다(캐시 히트=행 0개는 안 셈).
#         · /ask-smart 경유처럼 티켓 귀속이 보장되지 않는 경로가 섞이면 complete=False(→ 소비자가 안 씀).
#         · 양수 호출이 없으면 파일 자체를 만들지 않는다(0 위장 금지 · TRUE_ZERO 는 소비 계약이 증명할 때만).
#   롤백(1초): TOKEN_PRODUCER_EVIDENCE_V1=0 → 기록·조회 전부 비활성(기존 동작 그대로).
TOKEN_PRODUCER_EVIDENCE_FLAG = 'TOKEN_PRODUCER_EVIDENCE_V1'
TOKEN_CALL_EVIDENCE_DIR_ENV = 'TOKEN_CALL_EVIDENCE_DIR'
TOKEN_CALL_EVIDENCE_SCHEMA = 'token_call_evidence_v1'
_TOKEN_EV_KINDS = ('proxy_ok', 'free_rr_ok', 'cache_hit', 'smart', 'fail')
_TOKEN_EV_PROC = {'by_ticket': {}}


def token_producer_evidence_on() -> bool:
    return os.environ.get(TOKEN_PRODUCER_EVIDENCE_FLAG, '1').strip().lower() not in ('0', 'false', 'off', 'no', '')


def _token_call_evidence_dir() -> Path:
    d = os.environ.get(TOKEN_CALL_EVIDENCE_DIR_ENV) or ''
    if d.strip():
        return Path(d.strip())
    return Path.home() / '.hermes' / 'state' / 'token_call_evidence'


def _token_call_evidence_path(ticket):
    tk = str(ticket or '').strip()
    if not tk:
        return None
    safe = ''.join(ch if (ch.isascii() and (ch.isalnum() or ch in '._-')) else '_' for ch in tk)[:80].strip('.') or 'ticket'
    if safe != tk:
        safe = safe + '_' + hashlib.sha1(tk.encode('utf-8')).hexdigest()[:8]
    return _token_call_evidence_dir() / (safe + '.json')


def _token_ev_cur_ticket(ticket=None) -> str:
    return str(ticket or os.environ.get('HERMES_TICKET_ID', '') or '').strip()


def token_call_evidence_note(kind, ticket=None) -> None:
    """생산자가 실제로 만든 모델 호출 1건을 이 프로세스의 티켓 카운터에 센다(파일 쓰기 0)."""
    try:
        if not token_producer_evidence_on():
            return
        tk = _token_ev_cur_ticket(ticket)
        if not tk:
            return
        k = str(kind or '').strip().lower()
        if k not in _TOKEN_EV_KINDS:
            return
        slot = _TOKEN_EV_PROC['by_ticket'].setdefault(tk, {'counts': {}, 'committed': False})
        c = slot['counts']
        c[k] = int(c.get(k) or 0) + 1
    except Exception:
        pass


def token_call_evidence_snapshot(ticket=None) -> dict:
    """이 프로세스가 지금까지 이 티켓에 실제로 만든 호출 수(종류별)."""
    tk = _token_ev_cur_ticket(ticket)
    slot = _TOKEN_EV_PROC['by_ticket'].get(tk) if tk else None
    c = (slot or {}).get('counts') or {}
    return {k: int(c.get(k) or 0) for k in _TOKEN_EV_KINDS}


def token_call_evidence_commit(ticket=None, worker=None, source=None) -> dict | None:
    """이 프로세스가 이 티켓에 실제로 만든 모델 호출 수·완전성 근거를 sidecar json 으로 남긴다.

    - proxy_ok(프록시 실응답 → llm-usage 티켓 행 1개) · free_rr_ok(무료 라운드로빈 응답 → 행 1개)만
      기대 호출 수(expected_calls)에 센다. cache_hit(0토큰 응답)은 행이 없어 세지 않는다.
    - smart(/ask-smart 경유)가 섞이면 티켓 귀속이 보장되지 않으므로 complete=False 로 남긴다(소비자가 안 씀).
    - 기대 호출 수가 0 이면 파일을 만들지 않는다(0 위장 금지).
    같은 티켓을 여러 주기가 처리하면 expected_calls 를 합산한다(llm-usage 행도 티켓 전체 합산과 대조됨).
    """
    try:
        if not token_producer_evidence_on():
            return None
        tk = _token_ev_cur_ticket(ticket)
        slot = _TOKEN_EV_PROC['by_ticket'].get(tk) if tk else None
        if not slot or slot.get('committed'):
            return None
        snap = token_call_evidence_snapshot(tk)
        expected = int(snap.get('proxy_ok') or 0) + int(snap.get('free_rr_ok') or 0)
        if expected <= 0:
            return None
        complete = int(snap.get('smart') or 0) == 0
        path = _token_call_evidence_path(tk)
        if path is None:
            return None
        old = {}
        try:
            if path.is_file():
                old = json.loads(path.read_text(encoding='utf-8')) or {}
        except Exception:
            old = {}
        if (not isinstance(old, dict) or old.get('schema') != TOKEN_CALL_EVIDENCE_SCHEMA
                or str(old.get('ticket') or '').strip() != tk):
            old = {}
        prev_exp = old.get('expected_calls') if type(old.get('expected_calls')) is int else 0
        prev_complete = bool(old.get('complete') is True) if old else True
        cycles = old.get('cycles') if isinstance(old.get('cycles'), list) else []
        now = datetime.now(timezone.utc).isoformat(timespec='seconds')
        who = worker or os.environ.get('HERMES_AGENT_NAME') or ''
        cycles.append({'at': now, 'pid': os.getpid(), 'expected_calls': expected,
                       'complete': bool(complete), 'counts': snap, 'worker': who})
        rec = {'schema': TOKEN_CALL_EVIDENCE_SCHEMA, 'flag': TOKEN_PRODUCER_EVIDENCE_FLAG,
               'ticket': tk, 'expected_calls': prev_exp + expected,
               'complete': bool(prev_complete and complete),
               'source': source or 'backlog_worker', 'worker': who,
               'updated_at': now, 'cycles': cycles[-20:]}
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = '%s.tmp.%d' % (str(path), os.getpid())
        with open(tmp, 'w', encoding='utf-8') as fh:
            fh.write(json.dumps(rec, ensure_ascii=False, indent=1))
        os.replace(tmp, str(path))
        try:
            os.chmod(str(path), 0o600)
        except OSError:
            pass
        slot['committed'] = True
        return rec
    except Exception:
        return None


def load_token_call_evidence(ticket) -> dict | None:
    """티켓의 생산자 호출 근거 sidecar 를 읽는다. 검증된 근거(complete·expected_calls>0)가 아니면 None."""
    try:
        if not token_producer_evidence_on():
            return None
        tk = str(ticket or '').strip()
        if not tk:
            return None
        path = _token_call_evidence_path(tk)
        if path is None or not path.is_file():
            return None
        d = json.loads(path.read_text(encoding='utf-8'))
        if not isinstance(d, dict):
            return None
        if d.get('schema') != TOKEN_CALL_EVIDENCE_SCHEMA:
            return None
        if str(d.get('ticket') or '').strip() != tk:
            return None
        if d.get('complete') is not True:
            return None
        exp = d.get('expected_calls')
        if type(exp) is not int or exp <= 0:
            return None
        return d
    except Exception:
        return None


# ══════════════════ 261228 구조개선-1: Game-Studios 알짜 3종 얇은 연결 ══════════════════
#   설계 변경 전파(propagate_design_change) · 스킬 품질 채점(skill_quality_rubric) ·
#   가설→실측→계속/폐기 게이트(hypothesis_gate)를 zr_modules/game_studio_top3_wire.py 에 위임한다.
#   부품 import 실패 또는 ENV=0 이면 {'ok': False, ...} 를 돌려주고 기존 기록 동작은 그대로다.
#   롤백: PROPAGATE_DESIGN_CHANGE_V1=0 · SKILL_QUALITY_RUBRIC_V1=0 · HYPOTHESIS_GATE_V1=0 · GAME_STUDIO_TOP3_V1=0
TOP3_WIRE_MODULE = 'zr_modules.game_studio_top3_wire'


def _top3_wire():
    """알짜 3종 부품을 지연 import 한다(기존 기록기 import 경로·비용에 영향 0)."""
    try:
        from zr_modules import game_studio_top3_wire as _m
        return _m
    except Exception:
        pass
    try:
        import importlib.util
        _zp = Path(__file__).resolve().parent / 'zr_modules' / 'game_studio_top3_wire.py'
        _spec = importlib.util.spec_from_file_location('game_studio_top3_wire', str(_zp))
        if _spec and _spec.loader:
            _m = importlib.util.module_from_spec(_spec)
            _spec.loader.exec_module(_m)
            return _m
    except Exception:
        pass
    return None


def propagate_design_change(target, **kw):
    """설계 변경 전파 체크 위임 — 정적 인덱스(state/design_propagation_index.json) O(1) 조회."""
    _m = _top3_wire()
    if _m is None:
        return {'ok': False, 'feature': 'propagate_design_change', 'error': 'top3_wire_unavailable'}
    return _m.propagate_design_change(target, **kw)


def skill_quality_rubric(**kw):
    """스킬 품질 채점 위임 — 이 기록기(skill_usage.json)의 성공률·오탐률·미사용 기간을 채점."""
    _m = _top3_wire()
    if _m is None:
        return {'ok': False, 'feature': 'skill_quality_rubric', 'error': 'top3_wire_unavailable'}
    if 'usage' not in kw and 'usage_path' not in kw:
        kw['usage_path'] = Path(os.environ.get('SKILL_USAGE_PATH') or SKILL_USAGE_PATH)
    return _m.skill_quality_rubric(**kw)


def hypothesis_gate(action='list', **kw):
    """가설→실측→계속/폐기 게이트 위임 — action=record|evaluate|list."""
    _m = _top3_wire()
    if _m is None:
        return {'ok': False, 'feature': 'hypothesis_gate', 'error': 'top3_wire_unavailable'}
    return _m.hypothesis_gate(action=action, **kw)


def _run_top3_cli(argv):
    """--top3 <하위명령...> · --propagate <대상> · --skill-rubric [--json] 를 알짜 3종 CLI 로 넘긴다."""
    _m = _top3_wire()
    if _m is None:
        print(json.dumps({'ok': False, 'error': 'top3_wire_unavailable'}, ensure_ascii=False))
        return 3
    a = list(argv)
    if a[0] == '--top3':
        sub = a[1:]
    elif a[0].startswith('--top3='):
        sub = [a[0].split('=', 1)[1]] + a[1:]
    elif a[0] == '--propagate' or a[0].startswith('--propagate='):
        base = ['propagate', a[0].split('=', 1)[1]] if a[0].startswith('--propagate=') else ['propagate']
        sub = base + a[1:]
    else:  # --skill-rubric
        sub = ['skill-rubric'] + a[1:]
    return int(_m.main(sub) or 0)


# ══════════════════ 261228 구조개선-6: YouTube 4선 자가교정·세컨드브레인 얇은 흡수 ══════════════════
#   /calibrate 교정 스캔 · 4C Current State/Log 분리 · learnings.md 자가학습 · 자가채점(self_grade)을
#   zr_modules/skill_learn_loop_wire.py 에 위임한다. 부품 import 실패 또는 ENV=0 이면 {'ok': False, ...}.
#   롤백: SKILL_LEARN_LOOP_V1=0 · CALIBRATE_SCAN_V1=0 · CURRENTSTATE_LOG_V1=0 · LEARNINGS_LOOP_V1=0 · SELF_GRADE_V1=0
LEARN_LOOP_MODULE = 'zr_modules.skill_learn_loop_wire'


def _learn_loop_wire():
    """4선 부품을 지연 import 한다(기존 기록기 import 경로·비용에 영향 0)."""
    try:
        from zr_modules import skill_learn_loop_wire as _m
        return _m
    except Exception:
        pass
    try:
        import importlib.util
        _zp = Path(__file__).resolve().parent / 'zr_modules' / 'skill_learn_loop_wire.py'
        _spec = importlib.util.spec_from_file_location('skill_learn_loop_wire', str(_zp))
        if _spec and _spec.loader:
            _m = importlib.util.module_from_spec(_spec)
            _spec.loader.exec_module(_m)
            return _m
    except Exception:
        pass
    return None


def calibrate_scan(**kw):
    """세션 끝 교정 스캔 위임 — 오추천·누락·피드백을 번호 매긴 제안으로."""
    _m = _learn_loop_wire()
    if _m is None:
        return {'ok': False, 'feature': 'calibrate_scan', 'error': 'learn_loop_wire_unavailable'}
    return _m.calibrate_scan(**kw)


def append_state_log(doc_path, entry, **kw):
    """4C Current State/Log 2단 분리 위임."""
    _m = _learn_loop_wire()
    if _m is None:
        return {'ok': False, 'feature': 'append_state_log', 'error': 'learn_loop_wire_unavailable'}
    return _m.append_state_log(doc_path, entry, **kw)


def append_learning(text, **kw):
    """learnings.md 자가학습 루프 위임."""
    _m = _learn_loop_wire()
    if _m is None:
        return {'ok': False, 'feature': 'append_learning', 'error': 'learn_loop_wire_unavailable'}
    return _m.append_learning(text, **kw)


def self_grade(score, **kw):
    """Karpathy 자가채점 위임."""
    _m = _learn_loop_wire()
    if _m is None:
        return {'ok': False, 'feature': 'self_grade', 'error': 'learn_loop_wire_unavailable'}
    return _m.self_grade(score, **kw)


def _run_learn_loop_cli(argv):
    """--learn-loop <하위명령...> · --calibrate · --self-grade · --learnings 를 4선 CLI 로 넘긴다."""
    _m = _learn_loop_wire()
    if _m is None:
        print(json.dumps({'ok': False, 'error': 'learn_loop_wire_unavailable'}, ensure_ascii=False))
        return 3
    a = list(argv)
    if a[0] == '--learn-loop':
        sub = a[1:]
    elif a[0].startswith('--learn-loop='):
        sub = [a[0].split('=', 1)[1]] + a[1:]
    elif a[0] in ('--calibrate',) or a[0].startswith('--calibrate='):
        sub = ['calibrate'] + ([a[0].split('=', 1)[1]] if '=' in a[0] else []) + a[1:]
    elif a[0] in ('--self-grade',) or a[0].startswith('--self-grade='):
        sub = ['self-grade'] + ([a[0].split('=', 1)[1]] if '=' in a[0] else []) + a[1:]
    else:  # --learnings ...
        sub = ['learnings'] + a[1:]
    return int(_m.main(sub) or 0)


def _parse_cli(argv):
    """옛 사용법(위치 인자만) 그대로 + 분리 집계·순위 플래그(261227-363)."""
    skills, ticket, lease = [], None, None
    opts = {'kind': None, 'wrong': False, 'missed': False, 'reason': '', 'rank': False,
            'json': False, 'limit': None, 'min_used': 0, 'prefix': None,
            'tokens': None, 'expected_calls': None, 'complete': False}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == '--ticket' and i + 1 < len(argv):
            ticket = argv[i + 1]; i += 2; continue
        if a.startswith('--ticket='):
            ticket = a.split('=', 1)[1]; i += 1; continue
        if a == '--lease-token' and i + 1 < len(argv):
            lease = argv[i + 1]; i += 2; continue
        if a.startswith('--lease-token='):
            lease = a.split('=', 1)[1]; i += 1; continue
        if a in ('--lookup', '--used-success'):
            opts['kind'] = 'lookup' if a == '--lookup' else 'used_success'; i += 1; continue
        if a == '--wrong':
            opts['wrong'] = True; i += 1; continue
        if a == '--missed':
            opts['missed'] = True; i += 1; continue
        if a in ('--rank', '--ranking'):
            opts['rank'] = True; i += 1; continue
        if a == '--json':
            opts['json'] = True; i += 1; continue
        if a == '--reason' and i + 1 < len(argv):
            opts['reason'] = argv[i + 1]; i += 2; continue
        if a == '--limit' and i + 1 < len(argv):
            opts['limit'] = int(argv[i + 1]); i += 2; continue
        if a == '--min-used' and i + 1 < len(argv):
            opts['min_used'] = int(argv[i + 1]); i += 2; continue
        if a == '--prefix' and i + 1 < len(argv):
            opts['prefix'] = argv[i + 1]; i += 2; continue
        if a == '--tokens' and i + 1 < len(argv):
            opts['tokens'] = argv[i + 1]; i += 2; continue
        if a.startswith('--tokens='):
            opts['tokens'] = a.split('=', 1)[1]; i += 1; continue
        if a == '--expected-calls' and i + 1 < len(argv):
            opts['expected_calls'] = int(argv[i + 1]); i += 2; continue
        if a == '--complete':
            opts['complete'] = True; i += 1; continue
        skills.append(a); i += 1
    return skills, ticket, lease, opts


if __name__ == '__main__':
    if len(sys.argv) < 2:
        print('Usage: python skill_usage_recorder.py [--lookup|--used-success|--wrong|--missed|--rank] skill1 skill2 ...\n'
              '       python skill_usage_recorder.py --ticket <티켓ID> [--lease-token <토큰>] skill1 ...')
        sys.exit(1)
    _a0 = sys.argv[1]
    if _a0 == '--from-receipts':
        _rd = None
        if len(sys.argv) > 2 and not str(sys.argv[2]).startswith('-'):
            _rd = sys.argv[2]
        _res = record_real_use_from_receipts(runs_dir=_rd)
        print(json.dumps(_res, ensure_ascii=False))
        sys.exit(0 if _res.get('ok') else 3)
    if _a0 in ('--top3', '--propagate', '--skill-rubric') or _a0.startswith(('--top3=', '--propagate=')):
        sys.exit(_run_top3_cli(sys.argv[1:]))
    if _a0 in ('--learn-loop', '--calibrate', '--self-grade', '--learnings') or _a0.startswith(('--learn-loop=', '--calibrate=', '--self-grade=')):
        sys.exit(_run_learn_loop_cli(sys.argv[1:]))
    skills, ticket, lease, opts = _parse_cli(sys.argv[1:])
    if opts['rank']:
        rows = ranked_skills(limit=opts['limit'], min_used=opts['min_used'], prefix=opts['prefix'])
        print(json.dumps(rows, ensure_ascii=False, indent=1) if opts['json'] else format_ranking(rows))
        sys.exit(0)
    if opts.get('tokens'):
        _ta = ticket_token_attribution(opts['tokens'], expected_calls=opts.get('expected_calls'),
                                       complete=bool(opts.get('complete')))
        print(json.dumps(_ta, ensure_ascii=False))
        sys.exit(0)
    if ticket is not None:
        res = record_saved_skills(skills, ticket, lease_token=lease)
        print(json.dumps(res, ensure_ascii=False))
        sys.exit(0 if res.get('recorded') else 3)
    if opts['wrong'] or opts['missed']:
        res = record_counter(skills, 'wrong' if opts['wrong'] else 'missed', reason=opts['reason'])
        print(json.dumps(res, ensure_ascii=False))
        sys.exit(0 if res.get('recorded') else 3)
    if not skills:
        print('Usage: python skill_usage_recorder.py [--lookup|--used-success|--wrong|--missed|--rank] skill1 ...')
        sys.exit(1)
    kind = opts['kind'] or 'lookup'
    record_skills(skills, kind=kind)
    print(f'recorded: {skills}' + (f' (kind={kind})' if split_enabled() else ''))
