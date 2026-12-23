"""Web transport for the existing Book core and job ledger (no new stores)."""
import asyncio
import hashlib
import json
import threading
import time
import uuid
import sqlite3
from pathlib import Path
from contextlib import closing

from scripts.knowledge_base.book import jobs
from scripts.knowledge_base.book.command_router import BookCommandRouter, BookRequest

OWNER = 'web-dashboard'
PROFILE = 'hermes_codex_bot'
LEASE = 90
OVERVIEW_READING_PROMPT_SECONDS = 12 * 60 * 60


def _missing_source_hint(result):
    """Give the reader a short, actionable request without exposing source text."""
    chapters = result.get('missing_source_chapters') or []
    labels = []
    for item in chapters[:3]:
        if not isinstance(item, dict):
            continue
        index = item.get('index')
        title = str(item.get('title') or '').strip()
        if isinstance(index, int) or str(index).isdigit():
            labels.append(f"{index}장" + (f" {title}" if title else ""))
    if not labels:
        return '장별 근거 부족 · 본문 발췌나 독서 메모를 보충해 주세요.'
    remaining = max(0, len(chapters) - len(labels))
    suffix = f" 외 {remaining}장" if remaining else ''
    return '자료 보충 필요 · ' + ', '.join(labels) + suffix + '의 본문 발췌나 독서 메모를 추가해 주세요.'


def _rows():
    # _connect owns the existing schema; the web transport adds no tables.
    conn = jobs._connect()
    conn.row_factory = sqlite3.Row
    return conn


def _read_rows():
    conn = sqlite3.connect(jobs._PATH.resolve().as_uri() + '?mode=ro', uri=True, timeout=2)
    conn.row_factory = sqlite3.Row
    return conn


def remember_candidates(query, candidates):
    identity = uuid.uuid4().hex
    now = time.time()
    with closing(_rows()) as conn:
        conn.execute('INSERT INTO book_jobs(job_id,chat_id,kind,title,status,progress,payload,error,created_at,updated_at,lease_until) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                     (identity, OWNER, 'web_catalogue', query, 'catalogued', '도서 후보 조회', json.dumps({'candidates':candidates},ensure_ascii=False), '', now, now, 0))
        conn.commit()
    return identity


def candidate_for(token):
    try:
        identity, index = token.split(':')
        with closing(_rows()) as conn:
            row = conn.execute("SELECT payload,created_at FROM book_jobs WHERE job_id=? AND kind='web_catalogue' AND chat_id=?", (identity, OWNER)).fetchone()
        if row is None or time.time() - row['created_at'] > 86400:
            raise ValueError('검색 결과가 만료되었습니다. 다시 검색해 주세요.')
        candidates = json.loads(row['payload'])['candidates']
        if not index.isdigit() or int(index) >= len(candidates):
            raise ValueError('선택한 판본을 확인할 수 없습니다.')
        return candidates[int(index)]
    except (KeyError, TypeError, IndexError):
        raise ValueError('선택한 판본을 확인할 수 없습니다.') from None


def saved_match(candidate):
    from scripts.knowledge_base.book_report_service import library
    from scripts.knowledge_base.book_report_validator import LOCAL_BASE
    meta = candidate.get('book_meta') or {}
    def norm(value):
        return ''.join(str(value or '').casefold().split())
    for row in library():
        folder = Path(row['folder']).resolve()
        path = folder/'메타.json'
        try:
            if LOCAL_BASE.resolve() not in folder.parents or path.resolve().parent != folder:
                continue
            saved = json.loads(path.read_text())
            sections = saved.get('report_sections') or {}
            # A partial publication is a preserved checkpoint, not a finished
            # edition.  Reusing it here prevented a later web request from
            # running the existing research supplementation path.
            if sections.get('release_scope') != 'full_textbook':
                continue
            if any((sections.get(name) or {}).get('passed') is not True
                   for name in ('chapter_validation', 'claim_evidence_validation')):
                continue
            identity = sections.get('book_identity') or {}
            isbn = identity.get('isbn') or (sections.get('edition') or {}).get('isbn')
            exact = bool(meta.get('isbn') and isbn and norm(meta['isbn']) == norm(isbn))
            if not meta.get('isbn') and not isbn:
                exact = all(meta.get(k) and norm(meta[k]) == norm(saved.get(k)) for k in ('title', 'author', 'publisher'))
            if exact and (folder/'리포트.md').is_file():
                return hashlib.sha256(str(folder).encode()).hexdigest()
        except (OSError, ValueError, AttributeError):
            continue
    return None


def submit(token, source='', launch=True, retry_from=None):
    resume_path = None
    if retry_from:
        with closing(_rows()) as conn:
            prior = conn.execute("SELECT payload,status FROM book_jobs WHERE job_id=? AND kind='web_report' AND chat_id=?", (retry_from, OWNER)).fetchone()
        if prior is None:
            raise ValueError('재시도할 요청을 확인할 수 없습니다.')
        previous = json.loads(prior['payload'])
        if prior['status'] == 'web_needs_source' and not source:
            raise ValueError('장별 본문이나 독서 메모를 보충해 주세요.')
        candidate = previous['candidate']
        token = previous['selection']
        if not source:
            source = previous.get('source_material', '')
            resume_path = (((previous.get('stages') or {}).get('report_pipeline_finished') or {}).get('result') or {}).get('saved', {}).get('local_path')
    else:
        candidate = candidate_for(token)
    if not isinstance(source, str) or len(source) > 50000 or (source.strip() and len(source.strip()) < 200):
        raise ValueError('보충 자료는 200~50,000자로 입력해 주세요.')
    if not source.strip() and not retry_from:
        saved_id = saved_match(candidate)
        if saved_id:
            return {'saved_id': saved_id, 'reused': True}
    title = str(candidate.get('title') or '')
    if not title or candidate.get('provisional_identity') or candidate.get('evidence_only'):
        raise ValueError('판본이 확인된 후보를 선택해 주세요.')
    from scripts.knowledge_base.book.identity import resolve_book_identity
    edition = resolve_book_identity(title, candidate).book_id
    mode = 'grounded' if source.strip() else 'quick'
    key = jobs.request_key(edition, mode, edition, source, OWNER)
    now = time.time()
    with closing(_rows()) as conn:
        conn.execute('BEGIN IMMEDIATE')
        rows = conn.execute("SELECT job_id,payload,status,lease_until FROM book_jobs WHERE kind='web_report' AND chat_id=? ORDER BY created_at DESC", (OWNER,)).fetchall()
        for row in rows:
            payload = json.loads(row['payload'])
            if payload.get('request_key') == key:
                if row['status'] in {'web_queued', 'web_running'} and row['lease_until'] > now:
                    conn.commit()
                    return {'job_id': row['job_id'], 'reused': True}
                if row['status'] == 'web_saved':
                    conn.commit()
                    return {'job_id': row['job_id'], 'reused': True}
        job_id = uuid.uuid4().hex
        payload = {'request_key': key, 'candidate': candidate, 'source_material': source, 'mode': mode,
                   'user_id': OWNER, 'selection': token, 'resume_path': resume_path}
        conn.execute('INSERT INTO book_jobs(job_id,chat_id,kind,title,status,progress,payload,error,created_at,updated_at,lease_until) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                     (job_id, OWNER, 'web_report', title, 'web_queued', '독서 요청 접수', json.dumps(payload,ensure_ascii=False), '', now, now, now+LEASE))
        conn.commit()
    if launch:
        threading.Thread(target=run, args=(job_id,), daemon=True).start()
    return {'job_id': job_id, 'reused': False}


def run(job_id, router=None):
    router = router or BookCommandRouter(PROFILE)
    with closing(_rows()) as conn:
        row = conn.execute("SELECT * FROM book_jobs WHERE job_id=? AND kind='web_report' AND chat_id=?", (job_id, OWNER)).fetchone()
    if row is None:
        return
    payload = json.loads(row['payload'])
    stop = threading.Event()
    def heartbeat():
        while not stop.wait(20):
            with closing(_rows()) as conn:
                conn.execute('UPDATE book_jobs SET lease_until=? WHERE job_id=?', (time.time()+LEASE, job_id))
                conn.commit()
            jobs.refresh_execution_slot(job_id, LEASE)
    thread = threading.Thread(target=heartbeat, daemon=True)
    thread.start()
    try:
        started = time.monotonic()
        while jobs.claim_execution_slot(job_id, LEASE) is None:
            if time.monotonic()-started > 600:
                raise RuntimeError('대기 시간이 길어 요청을 보존했습니다. 잠시 후 다시 시도해 주세요.')
            time.sleep(2)
        jobs.update(job_id, 'web_running', '자료 조사 중')
        labels = {'research_started':'자료 조사 중','research_completed':'조사 완료 · 집필 준비',
                  'writing_started':'집필 중','writing_completed':'집필 결과 확인 중',
                  'validation_started':'근거·구성 검증 중','saving_started':'검증 결과 저장 중'}
        def progress(stage):
            if isinstance(stage, str) and stage.startswith('writing_chapter:'):
                parts = stage.split(':')
                if len(parts) == 3 and parts[1].isdigit():
                    state = '완료' if parts[2] == 'completed' else '집필 중'
                    jobs.checkpoint(job_id, f'chapter_{parts[1]}', {'state': parts[2]})
                    jobs.update(job_id, 'web_running', f'{parts[1]}장 {state} · 근거를 확인하며 이어서 처리 중')
                    return
            if stage in labels:
                jobs.update(job_id, 'web_running', labels[stage])
        request = BookRequest(row['title'], mode=payload.get('mode', 'full'), source_material=payload['source_material'],
                              candidate=payload['candidate'], user_id=OWNER)
        if payload.get('resume_path'):
            jobs.update(job_id, 'web_running', '기존 저장본 검증·지식 저장 복구 중')
            result = asyncio.run(router.recover(payload['resume_path'], OWNER))
        else:
            result = asyncio.run(router.generate(request, progress_callback=progress))
        saved = result.get('saved') or {}
        scope = ((result.get('meta') or {}).get('report_sections') or {}).get('release_scope')
        sections = (result.get('meta') or {}).get('report_sections') or {}
        knowledge = (result.get('knowledge') or {}).get('verified') is True
        jobs.checkpoint(job_id, 'report_pipeline_finished', {
            'ok': bool(result.get('ok')), 'saved': saved, 'release_scope': scope,
            'chapter_validation': (sections.get('chapter_validation') or {}).get('passed'),
            'claim_evidence_validation': (sections.get('claim_evidence_validation') or {}).get('passed'),
            'knowledge_verified': knowledge, 'needs_material': bool(result.get('needs_material')),
            'missing_source_chapters': result.get('missing_source_chapters') or [],
        })
        if result.get('ok') and saved.get('local_path'):
            checked = asyncio.run(router.saved_report(saved['local_path'], OWNER))
            if not checked.get('ok'):
                jobs.update(job_id,'web_failed','저장 파일 검증 실패 · 재시도 필요')
            elif scope == 'full_textbook' and knowledge:
                jobs.update(job_id, 'web_saved', '전체 교재 저장·검증 완료 · 웹에서 열람 가능')
            elif scope == 'overview':
                jobs.update(job_id, 'web_overview', '입문 학습 가이드 저장 · 원문을 더하면 장별 교재로 확장 가능')
            elif scope == 'partial_textbook':
                jobs.update(job_id, 'web_needs_source', '부분 교재 저장 · 장별 자료 보충 필요')
            elif not knowledge:
                jobs.update(job_id, 'web_failed', '파일 보존 · 지식 저장 확인 필요')
            else:
                jobs.update(job_id, 'web_needs_source', '저장본 보존 · 전체 범위 근거 보충 필요')
        elif result.get('needs_material') or result.get('error_code') == 'BOOK_CHAPTER_EVIDENCE_REQUIRED':
            jobs.update(job_id, 'web_needs_source', _missing_source_hint(result))
        elif result.get('retryable'):
            jobs.update(job_id, 'web_failed', '일시적인 집필 제한으로 보류했습니다 · 완료 장과 근거는 보존되어 다시 쓰지 않습니다.')
        else:
            jobs.update(job_id, 'web_failed', '생성·품질 검증을 완료하지 못했습니다. 자료 보충 후 다시 시도해 주세요.')
    except Exception:
        jobs.update(job_id, 'web_failed', '처리가 중단되었습니다. 요청 기록은 보존했습니다.')
    finally:
        stop.set()
        thread.join(timeout=2)
        jobs.release_execution_slot(job_id)


def list_requests():
    if not jobs._PATH.exists():
        return []
    with closing(_read_rows()) as conn:
        rows = conn.execute("SELECT * FROM book_jobs WHERE kind='web_report' AND chat_id=? ORDER BY created_at DESC LIMIT 30", (OWNER,)).fetchall()
    output=[]
    for row in rows:
        payload=json.loads(row['payload'])
        status=row['status']
        interrupted=status in {'web_queued','web_running'} and row['lease_until'] < time.time()
        saved=((payload.get('stages') or {}).get('report_pipeline_finished') or {}).get('result',{}).get('saved') or {}
        folder=saved.get('local_path')
        report = ((payload.get('stages') or {}).get('report_pipeline_finished') or {}).get('result') or {}
        scope = str(report.get('release_scope') or '')
        if status == 'web_saved':
            reader_state = '전체 교재 완료'
        elif scope == 'partial_textbook' or (status == 'web_needs_source' and '부분 교재' in str(row['progress'])):
            reader_state = '부분 교재 · 자료 보충 필요'
        elif scope == 'overview' or status == 'web_overview':
            reader_state = '입문 가이드 · 메모 추가 가능'
        elif status == 'web_needs_source':
            reader_state = '근거 자료 필요'
        else:
            reader_state = ''
        output.append({'id':row['job_id'],'title':row['title'], 'status':'interrupted' if interrupted else status,
                       'message':'실행 중단 · 요청 보존 · 다시 시도할 수 있습니다.' if interrupted else row['progress'],
                       'selection':payload['selection'], 'updated_at':row['updated_at'],
                       'saved_id':hashlib.sha256(str(Path(folder).resolve()).encode()).hexdigest() if folder else None,
                       'release_scope': scope, 'reader_state': reader_state,
                       'chapter_validation': report.get('chapter_validation'),
                       'claim_evidence_validation': report.get('claim_evidence_validation'),
                       'knowledge_verified': report.get('knowledge_verified')})
    return output


def refresh_overview_prompts(now=None, limit=30):
    """Surface the next reading step for saved starters without creating work.

    An overview is deliberately not auto-expanded: only the reader can supply
    lawful excerpts or notes.  The existing ledger carries the one-time prompt
    so the scheduled Book sync and dashboard show the same next action.
    """
    current = float(now if now is not None else time.time())
    prompted = 0
    with closing(_rows()) as conn:
        rows = conn.execute(
            "SELECT job_id,payload,updated_at FROM book_jobs "
            "WHERE kind='web_report' AND chat_id=? AND status='web_overview' "
            "AND updated_at<=? ORDER BY updated_at ASC LIMIT ?",
            (OWNER, current - OVERVIEW_READING_PROMPT_SECONDS, limit),
        ).fetchall()
        for row in rows:
            try:
                payload = json.loads(row['payload'] or '{}')
            except json.JSONDecodeError:
                payload = {}
            stages = payload.setdefault('stages', {})
            if (stages.get('overview_reading_prompt') or {}).get('completed'):
                continue
            stages['overview_reading_prompt'] = {
                'completed': True,
                'updated_at': current,
                'result': {'message': '읽은 문장이나 메모를 더하면 확인된 장만 심층 교재로 확장합니다.'},
            }
            conn.execute(
                "UPDATE book_jobs SET payload=?,progress=?,updated_at=? WHERE job_id=?",
                (json.dumps(payload, ensure_ascii=False),
                 '읽은 문장·메모를 추가하면 심층 교재로 자동 확장 준비', current, row['job_id']),
            )
            prompted += 1
        conn.commit()
    return prompted
