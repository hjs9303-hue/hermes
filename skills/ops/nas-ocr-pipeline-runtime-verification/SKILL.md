> 공용 스킬: 키링·뮤즈·피클·큐잉이 함께 읽어요. 비밀 값은 적지 않아요. 헤르메스는 명시 선작업만 해요.

---
name: nas-ocr-pipeline-runtime-verification
description: "NAS OCR 파이프라인의 런타임 상태를 직접 실행 경로 기반으로 검증하고, timeout/환경/구조 결함을 구분해 최소 수정 범위를 제시한다."
index_description: "NAS OCR 런타임 검증, timeout 개선, backup 경로 점검, SIGKILL 원인 규명"
trigger:
  - NAS
  - OCR
  - 런타임
  - 검증
  - timeout
category: ops
metadata_version: 2
status: "L2 (Production Ready)"
related_skills:
  - knowledge-pipeline-closure-verification
  - youtube-pipeline-runtime-verification
  - local-llm-script-integration
  - systemd-operational-verification
  - news-knowledge-pipeline-operations
  - service-restart-loop-investigation
  - telegram-operational-verification
  - cron-operations
---

skill_view(name='5435-knowledge-quality-monitoring')

# NAS OCR Pipeline Runtime Verification

## 목적
NAS OCR 파이프라인의 **런타임 상태**를 직접 실행 경로 기반으로 검증하고,
timeout / 환경 / 구조 결함을 구분해 최소 수정 범위를 제시한다.

## 핵심 철학
- 코드 존재 ≠ 실행 성공. 실제 프로세스, 환경변수, DB write까지 확인한다.
- timeout은 환경 부하에 따라 가변적이다. 하드코딩 120/90초는 운영 환경에서 불안정할 수 있다.
- `pdf2image.convert_from_path()`는 **timeout 파라미터를 지원**한다. 미사용 시 내부 `pdftoppm`이 무한히 hanging될 수 있다.
- `pytesseract.image_to_string()`는 **timeout 파라미터를 지원**한다. 미적용 시 느린 이미지 처리 시 스레드가 blocking된다.
- 실제 실행 경로가 1개로 확인되면 정본을 고정하고 나머지는 deprecated 처리한다.
- 정본 경로는 `SSOT_REGISTRY.yaml` ownership과 `investigation_map`에 반드시 등록한다.
- 사용자가 `둘다해` 또는 `진행`을 입력하면, 필요한 검증과 구조 변경을 분리하지 않고 자율적으로 실행한다.
- 환경 차단을 코드 결함으로 오인하지 않는다.
- 죽은 코드를 정본으로 혼동하지 않는다. 호출자 참조가 있으면 정본, 없으면 잠재적 dead code.
- 새 구조를 만들기 전에 기존 정본의 실행 경로를 먼저 확정한다.

## 검증 순서

### 0. 사전 점검: venv 의존성 가용성
```bash
~/.hermes/hermes-agent/.venv/bin/python -c "import pytesseract; print(pytesseract.__version__)"
~/.hermes/hermes-agent/.venv/bin/python -c "from pdf2image import convert_from_path; print('ok')"
```

### 1. 실행 주체 확인
```bash
ps -eo pid,command | rg 'nas_ocr_pipeline_v2.py all'
systemctl --user show hermes-nas-ocr.service -p MainPID
```

### 1.1 배치 완료 후 메인 프로세스 미종료 감지
NAS OCR는 `batch_end` 이벤트를 기록한 뒤에도 메인 프로세스가 종료되지 않고 hanging될 수 있다. 다음 패턴이면 **닫히지 않은 파이프라인**으로 간주한다.

확인 방법:
```bash
# progress jsonl 마지막 이벤트 확인
tail -1 ~/.hermes/nas_learnings/ocr/nas_ocr_progress.jsonl

# /tmp 락 파일 상태 확인
ls -la /tmp/nas_ocr_pipeline_v2.lock
ls -lt /tmp/nas_ocr_*.txt.lock 2>/dev/null | head -10

# tesseract 하위 프로세스 존재 여부
pgrep -af 'tesseract' || echo 'NO_TESSERACT'
```

판정 규칙:
- `batch_end` 이벤트가 기록되어 있고 → **배치는 정상 종료**
- `/tmp/nas_ocr_pipeline_v2.lock`이 존재하지만 **크기 0**이고, `/tmp/nas_ocr_*.txt.lock`이 새로 생성되지 않고 있으면 → **정상 종료 후 hanging**
- tesseract 하위 프로세스가 없는데 python3 메인 PID가 남아 있으면 → **확정 stuck**
- batch_end 마지막 성공/실패 카운트를 기준으로 **ok+fail+skip == total**인지 검증한다. 일치하면 배치 완료, 불일치면 중간 끊김

#### 1.1.1 v3 전용: 실패 파일로 인한 정체 (stuck-by-failure)
v3는 `ocr_failed_both_passes`로 실패한 파일을 state json에 기록하지만, 그 파일을 큐에서 제거하지 않으면 다음 파일로 진행하지 못할 수 있다. 이 패턴이면:
1. `ocr_pipeline_v3_state.json`의 `failed` 항목 수가 증가하지 않는지 확인
2. 파일 수정시간이 갱신되지 않는지 확인
3. 둘 다 해당하면 **실패 파일 블록킹** → 프로세스 종료 후 `rerun_failed` 모드로 재시작
```bash
stat -c '%Y %y' /mnt/nas_10tb/hermes/헤르메스\ 학습\ 자료/헤르메스\ 처리자료/투자자료/연결정보/ocr_pipeline_v3_state.json
```

#### 1.1.1.a v3 전용: 2패스 속도 저하 패턴
v3의 적응형 2패스 전략은 Fast Scan(150 DPI)에서 품질 미달 파일이 많으면 Deep Scan(300 DPI) 비율이 높아져 전체 처리 시간이 2~3배 늘어날 수 있다. 예상 시간 계산:
- Fast Scan만: 약 3.5초/파일 → 2,367개 ≈ 2.3시간
- 2패스 혼합 (실제): 약 10초/파일 → 2,367개 ≈ 66시간
- Deep Scan만: 약 20초/파일 → 2,367개 ≈ 131시간

속도가 예상보다 느리면 상태 파일 mtime을 확인하여 정체 여부를 판별한다:
```bash
python3 -c "
import json, time
from pathlib import Path
st = Path('ocr_pipeline_v3_state.json')
d = json.loads(st.read_text())
p = len(d.get('processed', {}))
f = len(d.get('failed', {}))
mt = st.stat().st_mtime
print(f'진행: {p+f}/2367, ok: {p}, fail: {f}')
print(f'최근 수정: {time.ctime(mt)}')
print(f'갱신됨: {\"예\" if time.time() - mt < 120 else \"아니오 (정체 의심)\"}')
"
```.

### 1.2 배치 런타임 상한 패턴
배치가 전체 시스템 자원을 무한히 소모하지 않도록 하드 런타임 상한을 둔다.
시스템은 `NAS_OCR_BATCH_MAX_SECONDS` 환경변수를 읽고, 0이 아닌 경우 `SIGALRM`으로 배치를 강제 종료한다.

적용 예시:
```python
import signal

class _BatchTimeout(Exception):
    pass

def _on_batch_timeout(signum, frame):
    raise _BatchTimeout()

batch_max_seconds = int(os.environ.get('NAS_OCR_BATCH_MAX_SECONDS', '0'))  # 0=off
if batch_max_seconds > 0:
    signal.signal(signal.SIGALRM, _on_batch_timeout)
    signal.alarm(batch_max_seconds)
```

**필수 구현 규칙**:
- `results`, `timed_out`, `pdfs`, `batch_limit`은 `try` 블록 **밖**에서 미리 초기화한다.
- `try` 블록은 `pdfs` 수집 + `ThreadPoolExecutor` 실행만 감싸고, `except _BatchTimeout` 뒤 `finally`에서 `signal.alarm(0)`으로 해제한다.
- `NAS_OCR_BATCH_MAX_SECONDS`를 systemd unit에 기본 `0`으로 둔다. 운영 시 필요한 값만 env로 주입한다.
- 타임아웃 발생 시 `log_event({'event': 'batch_timeout', 'seconds': batch_max_seconds})`를 기록한다.

**완료 판정 규칙**:
- `overall_status`가 `PipelineStatus.SUCCESS` 또는 문자열 `'SUCCESS'`일 때만 `exit 0`으로 종료한다.
- `'success'` 소문자 비교는 사용하지 않는다. enum 값과 대소문자까지 일치시킨다.

### 1.3 /tmp 잠금 파일 잔여 정리
per-file 잠금 `.lock`은 파일 성공/실패와 관계없이 정상 흐름에서 해제되지만, 비정상 종료 시 잔존할 수 있다.
- `/tmp/nas_ocr_*.txt.lock`이 1시간 이상 갱신되지 않고 쌓이면 정리 대상이다.
- 정리 전 `ps`로 `nas_ocr_pipeline_v2.py` 프로세스가 없음을 확인한다.
- 단일 인스턴스 락 `/tmp/nas_ocr_pipeline_v2.lock`은 서비스 재시작 시 자동 갱신되므로 별도 조치가 필요 없다.

### 2. 환경변수 확인
```bash
systemctl --user show hermes-nas-ocr.service -p EnvironmentFile
ps eww -p <MainPID> | tr ' ' '\n' | rg 'NAS_OCR|HERMES_HOME'
```

### 2.1 env 주입 경로 역추적 (2026-09-16 추가)
배치 로그의 타임아웃 값이 코드 기본값과 다를 경우, env 주입 경로를 역추적한다.
- `systemctl --user cat hermes-nas-ocr.service`로 Environment 확인
- `cat /home/fred9303/.config/systemd/user/hermes-nas-ocr.service`로 실제 env값 확인
- 코드 내 `os.environ.get()` 호출 지점과 비교
- 동일 PDF가 연속 재시도되는 패턴 → 타임아웃 값이 처리 시간에 비해 부족

### 3. 서비스 상태 + 재시작 이력 확인
```bash
systemctl --user show hermes-nas-ocr.service -p ActiveState,SubState,RestartCounter,ExecMainExitTimestamp
journalctl --user -u hermes-nas-ocr.service -n 80 --no-pager
```

### 4. 최신 배치 결과 확인
```bash
tail -20 ~/.hermes/nas_learnings/ocr/nas_ocr_batch.log
tail -3 /mnt/nas_10tb/hermes/헤르메스 처리자료/투자자료/연결정보/pipeline_log.jsonl
```

### 5. 백업 경로 확인
```bash
systemctl --user list-timers | rg -i 'nas|backup'
journalctl --user -u hermes-weekly-backup.service --since "..." --no-pager
ls -la ~/.hermes/logs/nas_backup*.log ~/.hermes/logs/nas_backup*.trace
stat -c '%y %n %s bytes' ~/.hermes/runtime/locks/nas_backup_3day.lock
```

### 6. SIGKILL 원인 확인
```bash
# dmesg 권한 문제 시 대체:
journalctl --user -u hermes-nas-ocr.service --since "YYYY-MM-DD HH:MM" --until "YYYY-MM-DD HH:MM" --no-pager
# 시스템 저널도 확인:
journalctl --since "YYYY-MM-DD HH:MM" --no-pager | tail -80
```

## 외부 차단 vs 코드 결함 vs 환경 결함 구분

### 외부 차단 신호
- NAS 마운트 해제 또는 soft mount에서 응답 지연
- 동일 PDF가 시간 의존적으로 성공/실패가 변동
- 네트워크 오류가 로그에 명시적

### 코드 결함 신호
- 직접 호출과 내부 호출 결과가 일관되게 다름
- import 경로 오류 (ModuleNotFoundError)
- pdf2image.convert_from_path() 호출에 timeout 미전달
- pytesseract.image_to_string() 호출에 timeout 미적용으로 스레드 hang

### 환경 결함 신호
- import pytesseract → ModuleNotFoundError
- import pdf2image → ModuleNotFoundError
- venv 외부에서 실행되어 환경변수 미상속

### 죽은 코드 신호
- 정의는 있으나 호출자 0개 (rg -n "func_name(")
- systemd service inactive/dead
- 참조가 archive나 dead service에만 존재

## timeout 개선 패턴

### 환경변수 기반 timeout
```python
SUBPROCESS_TIMEOUT = int(os.environ.get('NAS_OCR_SUBPROCESS_TIMEOUT', '300'))  # seconds
TESSERACT_TIMEOUT = int(os.environ.get('NAS_OCR_TESSERACT_TIMEOUT', '180'))  # seconds
```

### pdf2image 호출부에 timeout 적용
```python
pages = convert_from_path(
    str(pdf_path),
    dpi=TESS_DPI,
    fmt=IMAGE_EXT,
    thread_count=1,
    timeout=SUBPROCESS_TIMEOUT,
)
```

### pytesseract hang 방지 패턴
`pytesseract.image_to_string()`는 **timeout 파라미터를 지원**하므로,
이미지 생성에 시간이 걸리는 경우에도 timeout으로 스레드 hang을 방지할 수 있다.
```python
text = pytesseract.image_to_string(img, lang=lang, config=cfg, timeout=TESSERACT_TIMEOUT)
```
- timeout 초과시 pytesseract.TesseractError 또는 subprocess kill로 복귀
- 너무 느린 PDF는 실패 처리 후 rerun_failed()로 재시도 큐잉

## 백업 로그 0바이트 해석
- nas_backup_3day.sh의 exec 2>... + tee -a는 실행 중에는 로그가 버퍼되지 않고 실시간 기록된다.
- nas_backup.log 0바이트 + nas_backup_3day_local.log 0바이트 + lock 0바이트라도,
  현재 백업이 실행 중이면 기록은 백업 완료 후에 생성된다.
- 잠금 파일의 mtime만으로 "사용되지 않음"을 단정하지 않는다.
- weekly-backup.service가 running 중이고 lock이 최근 mtime이면, 정상 실행 중일 가능성이 높다.

## SIGKILL 원인 분류
- Main process exited, code=killed, status=9/SIGKILL의 원인:
  1. systemd watchdog kill
  2. OOM killer
  3. 사용자/스크립트 kill
- 확인 우선순위:
  1. journalctl --user -u hermes-nas-ocr.service --since/--until로 자체 kill 로그 확인
  2. 시스템 저널에서 OOM 이벤트 확인
  3. ps로 실행 시간 + CPU/메모리 피크 확인
- 메모리 피크가 MemoryHigh=2G를 근접하면 memory pressure 가능성이 높다.
- 9월1일 사례: 18h53m CPU / 5h17m wall / 1.2G memory peak → 장시간 running으로 인한 시간 초과 또는 memory pressure 추정

## 완료 판정 기준
- timeout 개선: 환경변수 추가 + systemd service에 Environment= 적용 + 재시작 + env 노출 확인
- pdf2image timeout 적용: 코드 패치 + .pyc 삭제 + 배치 로그에서 timed out after 120 seconds 감소 확인
- pytesseract hang 방지: 코드 패치 + 개별 재실행 검증
- 백업 경로: 실제 tar 생성 + 로그 기록 + 3-2-1 검증 완료

## 정본 고정 패턴
실제 실행 경로가 1개로 확인되면 정본을 고정하고 나머지는 deprecated 처리한다.

### NAS OCR 정본 고정
```bash
# 실행 경로 확인
rg -l "nas_ocr_pipeline_v2.py|nas_batch_ocr_v3.py|..." ~/.hermes --glob '!**/__pycache__/**' --glob '!**/.trash/**'
# 실제 호출자만 필터: nas_job_wrapper.py → nas_ocr_pipeline_v2.py
```

### 백업 정본 고정
```bash
# 실제 실행 스크립트 확인
ps -eo pid,etimes,%cpu,%mem,rss,command | rg 'nas_backup_3day|weekly-backup'
systemctl --user show hermes-weekly-backup.service -p ActiveState,ExecMainExitTimestamp
```

### deprecated 파일 처리
- 삭제하지 않고 runtime/quarantine/scripts/로 이동
- .bak 파일은 버전 관리가 필요 없으므로 quarantine 이동
- 옛 경로 파일은 # DEPRECATED: use <canonical_path> 주석 추가 또는 메타데이터만 남기고 삭제

### registry 연결
```yaml
# SSOT_REGISTRY.yaml ownership에 정본 경로 등록
nas_ocr_pipeline: scripts/nas_ocr_pipeline_v2.py
nas_backup: scripts/nas_backup_3day.sh
nas_backup_env: runtime/config/services/weekly-backup.env
```

```json
// investigation_map.json에 canonical 항목 등록
investigation_map_register(area="nas", title="NAS OCR canonical 경로", path="scripts/nas_ocr_pipeline_v2.py", status="확인됨", last_verified="<ISO>")
investigation_map_register(area="nas", title="NAS 백업 canonical 경로", path="scripts/nas_backup_3day.sh", status="확인됨", last_verified="<ISO>")
```

### SSOT_REGISTRY.yaml 구조 주의
- governance/runtime/SSOT_REGISTRY.yaml은 runtime/registry/SSOT_REGISTRY.yaml의 심링크이다.
- 한쪽을 수정하면 다른 쪽도 같이 변경되므로, 실제 편집은 어느 쪽으로 해도 동일하다.
- 혼동을 피하려면 runtime/registry/SSOT_REGISTRY.yaml을 정본 경로로 인지하고 작업한다.

## NAS/OCR 관계 추출 런타임 검증
NAS OCR 배치 후 _save_extracted_to_5435() 경로의 concepts/topics/relations 저장이 실제로 닫혔는지 확인한다.

확인 방법:
```bash
PGPASSWORD=<비밀값은 적지 않음> psql -h 127.0.0.1 -p 5435 -U osuser -d personalos -Atc \
  "SELECT source, count(*) FROM relations WHERE source='ocr' GROUP BY source;"
```

판정 규칙:
- nas_ocr_pipeline_v2 source relations 카운트가 0이더라도 ocr source로 relations가 증가했다면 파이프라인은 정상 작동 중이다.
- relations 생성 전 concept이 DB에 없으면 _upsert_relation() 경로에서 0개로 저장된다. 추출된 concept/topic/ticker를 relation 생성 전에 먼저 DB에 upsert한다.
- nas_ocr_progress.jsonl의 batch_end 이벤트가 ok+fail+skip == total 이어도 relations 저장은 별도 경로이므로 별도 검증이 필요하다
- save_pdf_knowledge() → 개념 upsert → _upsert_relation() → conn.commit() 전체가 정상 호출되어야 relations row가 생성된다

### 검증 체크리스트
1. event_extractor.extract_knowledge_concepts() 직접 호출 → topics/concepts 반환 확인
2. concepts/topics/tickers가 DB concepts 테이블에 존재하는지 확인
3. relations source=ocr row 수 확인
4. nas_ocr_progress.jsonl 최신 타임스탬프가 service 재시작 이후인지 확인

### E2E 검증 체크리스트
1. event_extractor.extract_knowledge_concepts() 직접 호출 → topics/concepts 반환 확인
2. concepts/topics가 DB concepts 테이블에 존재하는지 확인
3. relations source=ocr row 수 확인
4. nas_ocr_progress.jsonl 최신 타임스탬프가 service 재시작 이후인지 확인

## NAS/OCR 관계 추출 클로저 패턴 (2026-09-03)
_save_extracted_to_5435()에서 concepts/topics/tickers를 relation 생성 전에 DB에 미리 저장해야 한다.

```python
def _ensure_concept(cid, cname, ctype='knowledge_concept'):
    # LLM이 반환하는 비표준 type을 정원 type으로 매핑한다.
    type_map = {
        'ticker': 'asset',
        'sector': 'knowledge_concept',
        'topic': 'knowledge_concept',
        'macro': 'knowledge_concept',
        'company': 'knowledge_concept',
        'metric': 'knowledge_concept',
    }
    canonical_type = type_map.get(ctype, 'knowledge_concept')
    with conn.cursor() as cur:
        cur.execute('SELECT 1 FROM concepts WHERE concept_id = %s', (cid,))
        if not cur.fetchone():
            save_to_5435._upsert_concept(conn, {
                'concept_id': cid,
                'name': cname,
                'domain': 'investment',
                'type': canonical_type,
                'source_type': 'pdf',
                'source_chunks': [...],
                'evidence': [...],
            })
```

**핵심 규칙:**
- relation 생성 전 _ensure_concept()로 concept을 먼저 DB에 upsert한다.
- _upsert_relation()은 concept_id가 존재해야 정상 저장된다.
- concept_id 존재 확인 후 relation 생성 로직은 차단 로직이다. 존재하지 않으면 0개 저장된다.

### 관계 source 라벨 규칙
- NAS OCR 파이프라인 관계의 source는 ocr이다.
- nas_ocr_pipeline_v2는 _CANONICAL_RELATION_SOURCES에 추가했지만, DB check constraint relations_source_check가 original_nas, manual, youtube, news, ocr만 허용한다.
- source 라벨 추가 전 DB check constraint와 _CANONICAL_RELATION_SOURCES를 함께 확인한다.
- 새 source 추가가 필요하면 DB check constraint도 함께 수정한다.

### LLM 응답 파싱 강건화 (2026-09-03)
extract_knowledge_concepts()는 LLM 응답이 비결정적이다. 3가지 패턴을 모두 처리해야 한다:
1. clean JSON
2. reasoning 텍스트 뒤에 JSON
3. 중첩 JSON 래퍼 (이중 {})

파서 구현:
```python
# 코드펜스 제거
if "```json" in raw:
    raw = raw.split("```json")[1].split("```")[0].strip()
elif "```" in raw:
    raw = raw.split("```")[1].split("```")[0].strip()

# 스택 기반으로 가장 바깥 JSON 본체 추출
start = raw.find("{")
depth = 0
in_str = False
esc = False
end = -1
for i in range(start, len(raw)):
    ch = raw[i]
    if in_str:
        if esc:
            esc = False
        elif ch == "\\":
            esc = True
        elif ch == '"':
            in_str = False
    else:
        if ch == '"':
            in_str = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                end = i
                break
```

### concepts/topics 빈 배열 문제 해결 (2026-09-03)
extract_knowledge_concepts()가 concepts/topics를 빈 배열로 반환하는 경우:
1. LLM 응답이 불완전하면 max_chars를 줄여 재시도한다.
2. 재시도 대상: max(800, max_chars // 2) → 800
3. 2회 재시도 후에도 None이면 빈 구조체 반환한다.

재시도 로직:
```python
if data is None and max_chars > 800:
    for retry_chars in [max(800, max_chars // 2), 800]:
        retry_prompt = KNOWLEDGE_CONCEPT_EXTRACTION_PROMPT + f"\n\nDOCUMENT TEXT:\n{text[:retry_chars]}"
        client = OpenAI(api_key=<비밀값은 적지 않음> base_url=base_url)
        data = _call_extract_with_retry(client, model, retry_prompt)
        if data is not None:
            break
```

### service 재시작 후 progress 파일 갱신 확인
service 재시작 후에도 nas_ocr_progress.jsonl이 갱신되지 않으면:
1. _single_instance_guard()로 인스턴스 중복 체크
2. run_batch() → process_pdf() → _save_extracted_to_5435() 호출 경로 확인
3. log_event()로 이벤트 기록 여부 확인
4. tesseract 하위 프로세스가 실행 중이면 실제 처리 중이다.

## 금지
- 단일 관측으로 상태 확정
- 환경 차단을 코드 결함으로 보고 코드 수정
- 죽은 코드를 소유권 확인 없이 삭제
- 새 구조를 만들기 전에 기존 정본 실행 경로 확인하지 않음
- pdf2image.convert_from_path() 호출에 timeout 미전달
- 정본 경로를 문서에만 기록하고 SSOT_REGISTRY.yaml / investigation_map.json에 연결하지 않음
- bridge_status 파일 존재 또는 생성만으로 자동 브릿지 호출을 단정하지 않는다. 실행 주체/호출 경로를 별도로 증명해야 한다.

## 참고 파일
- references/nas-ocr-runtime-findings-20260902.md: 2026-09-02 점검 결과, timeout 개선, SIGKILL 분석, 백업 경로 점검
- references/nas-ocr-batch-timeout-verification-20260902.md: 2026-09-02 배치 타임아웃 코드 수정, SIGALRM 패턴, 검증 결과
- references/nas-ocr-llm-integration-20260903.md: 2026-09-03 LLM 연동 디버깅, 환경 주입, JSON 파싱 강건화 패턴
- references/nas-ocr-batch-log-timeout-pattern-20260916.md: 2026-09-16 배치 로그 타임아웃 패턴 분석, env 주입 경로 역추적, 코드 기본값 vs 실제 실행값 불일치 진단
- references/nas-ocr-v3-stuck-by-failure-20260918.md: v3 실패 파일 블록킹 패턴 — ocr_failed_both_passes로 실패한 파일이 큐에 남아 진행 정체
- references/nas-ocr-v3-stuck-by-failure-20260918a.md: v3 실패 파일 블록킹 재발 패턴 — 상태 파일 mtime으로 정체 판별, 2패스 속도 저하 분석

## 참고 스킬
- youtube-pipeline-runtime-verification: 유튜브 파이프라인 런타임 검증 패턴
- nas-knowledge-pipeline-operations: NAS 지식 파이프라인 구조
- nas-ocr-pipeline-operations: OCR 파이프라인 운영
- knowledge-pipeline-closure-verification: 다중 파이프라인 닫힘 검증
- 연관 스킬 로드: `skill_view(name='knowledge-pipeline-closure-verification')`
