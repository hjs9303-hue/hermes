#!/usr/bin/env python3
"""팀 알림(events.jsonl) -> Redis 스트림+깨우기 채널. 보조도구 이어붙이기 1고리.

261226 PATCH_20261226_REDIS_EVENT_AND_SYNC_IO_FIX_V1 적용 (비큐코어 영역):
  - 기본 safe v1: 원자적 durable cursor(NVMe JSON) · 완전한 라인(\\n)만 발행 · 개행 없는 부분 라인 보류 ·
    Redis 명령 성공 확인 후에만 cursor 전진 · q:team:seen 페이로드 id 중복 제거 ·
    로컬 NVMe/Redis recent 캐시 스냅샷(hermes:events:recent, events_recent_cache.json).
  - 1초 롤백: EVENT_REDIS_SAFE_V1=0 (false/off/no) → 레거시 루프(legacy_main) 그대로.
    (서비스: ~/.hermes/state/event_redis_glue.env 의 EnvironmentFile 로 전환)
  - 파일 백업: event_redis_glue.py.bak_261226_1445
"""
import json, os, sys, time
# 261220-1051: 인자가 있으면 상시 대기에 들어가진 않는다(도움말 확인하다 중복 기동 방지)
if __name__ == "__main__" and len(sys.argv) > 1:
    if sys.argv[1] in ("-h", "--help"):
        print("사용법: event_redis_glue.py  (인자 없이 상시 실행)")
        raise SystemExit(0)
    print("사용법: event_redis_glue.py  (인자 없이 상시 실행)", file=sys.stderr)
    raise SystemExit(2)
import redis

EVENTS = "/mnt/nas_10tb/hermes/04_에이전트_협업/events.jsonl"
r = redis.Redis(db=0, decode_responses=True, socket_connect_timeout=3, socket_timeout=5)

# ── 261226 safe v1 상수 ────────────────────────────────────────────────
SCRIPTS_DIR = "/home/fred9303/.hermes/scripts"
SAFE_MOD_DIR = os.path.join(SCRIPTS_DIR, "redis_io")  # 261226: L4 래칫 — 신규 부품은 하위 폴더
STATE_DIR = "/home/fred9303/.hermes/state"
CURSOR_PATH = os.path.join(STATE_DIR, "event_redis_glue_cursor.json")
RECENT_CACHE_PATH = os.path.join(STATE_DIR, "events_recent_cache.json")
RECENT_REDIS_KEY = "hermes:events:recent"
RECENT_KEEP = 200
CACHE_HEARTBEAT_SEC = 15.0
# 받는 사람이 아닌 이름(팀명·미정 등)은 수신확인을 찍을 사람이 없어 ack_wait만 쌓이므로 대기 기록을 만들지 않는다 (261218-10150)
ACK_SKIP_TO = ("미정", "총괄팀", "실행팀", "지원팀", "조율팀", "cue", "keyring_1", "pickle", "keyring", "gemini", "queing", "fake1")


def _safe_v1_enabled():
    """EVENT_REDIS_SAFE_V1=0 이면 레거시 루프로 즉시 롤백."""
    return str(os.environ.get("EVENT_REDIS_SAFE_V1", "1")).strip().lower() not in ("0", "false", "off", "no")


def _payload_of(e):
    """원본 글루와 같은 필드로 Redis 스트림 페이로드를 만든다."""
    return {
        "id": str(e.get("id") or ""), "source": str(e.get("source") or ""),
        "to": str(e.get("to") or ""), "task": str(e.get("task") or "")[:200],
        "status": str(e.get("status") or ""),
        "summary": str(e.get("summary") or "")[:500],
        "ts": str(e.get("ts") or ""),
        "level": str(e.get("level") or ""),
        "urgent": ("1" if e.get("urgent") else ""),
    }


def legacy_main():
    """261226 이전 원본 루프 그대로 (EVENT_REDIS_SAFE_V1=0 롤백 경로)."""
    # 처음엔 파일 끝에서 시작(옛 알림 재생 금지)
    pos = os.path.getsize(EVENTS) if os.path.exists(EVENTS) else 0
    print("glue start pos", pos, flush=True)
    while True:
        try:
            size = os.path.getsize(EVENTS)
            if size < pos:
                pos = 0
            if size > pos:
                with open(EVENTS, encoding="utf-8", errors="replace") as f:
                    f.seek(pos)
                    lines = f.readlines()
                    pos = f.tell()
                for line in lines:
                    line = line.strip()
                    if not line:
                        continue
                    try:
                        e = json.loads(line)
                    except Exception:
                        continue
                    eid = str(e.get("id") or "")
                    if eid and r.sismember("q:team:seen", eid):
                        continue
                    payload = _payload_of(e)
                    r.xadd("q:team:events", payload, maxlen=5000, approximate=True)
                    if eid:
                        r.sadd("q:team:seen", eid)
                        r.expire("q:team:seen", 7 * 24 * 3600)
                    # 받는 사람 깨우기 채널
                    to = payload["to"]
                    if to and to not in ("any", "all"):
                        # 받는 사람이 아닌 이름(팀명·미정 등)은 수신확인을 찍을 사람이
                        # 없어 ack_wait만 쌓이므로 대기 기록을 만들지 않는다 (261218-10150)
                        # 261219 AA008: ack_wait 를 publish 전에 써야 구독자가 받는 순간
                        # auto_ack 지연을 잴 수 있다.
                        if to not in ACK_SKIP_TO and "," not in to:
                            r.hset("q:team:ack_wait", "%s|%s" % (to, eid), time.time())
                        r.publish("q:team:wake:%s" % to, json.dumps(payload, ensure_ascii=False))
                    # 보낸 사람이 활동하면 그 사람 앞 수신대기를 확인 처리
                    src = payload["source"]
                    if src:
                        for k in list(r.hkeys("q:team:ack_wait")):
                            if k.startswith(src + "|"):
                                r.hdel("q:team:ack_wait", k)
                                r.hset("q:team:acked", k, time.time())
                        for k in list(r.hkeys("q:ack_wait")):
                            if k.startswith(src + "|"):
                                r.hdel("q:ack_wait", k)
                                r.hset("q:acked", k, time.time())
                    print("event->redis", eid, payload["source"], "->", to, flush=True)
        except Exception as ex:
            print("glue error", ex, flush=True)
            time.sleep(3)
        time.sleep(1)


def build_team_glue(redis_client, events_path, cursor_path, env=None):
    """EventRedisGlueSafe(패치 모듈) + 원본 글루의 스트림/깨우기/ack 정리 동작을 합친 클래스 인스턴스."""
    if SCRIPTS_DIR not in sys.path:
        sys.path.insert(0, SCRIPTS_DIR)
    if SAFE_MOD_DIR not in sys.path:
        sys.path.insert(0, SAFE_MOD_DIR)
    from pathlib import Path
    import event_redis_glue_safe as _safe

    class TeamGlueSafe(_safe.EventRedisGlueSafe):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self._payload_eid = {}
            self._recent = []
            self._last_cache_ts = 0.0

        def _read_complete_records(self, start_offset):
            records, held, inode = super()._read_complete_records(start_offset)
            for rec in records:
                if rec.payload is not None:
                    self._payload_eid[rec.event_id] = str(rec.payload.get("id") or "")
            return records, held, inode

        def _is_duplicate(self, event_id):
            # 1) 같은 실행 안에서 이미 발행한 hash event_id (LRU)
            if self.dedupe_cache.contains(event_id):
                return True
            # 2) 원본과 같은 q:team:seen 페이로드 id 중복 제거 (Redis 장애는 전파 → cursor 미전진)
            eid = self._payload_eid.get(event_id, "")
            if eid and redis_client.sismember("q:team:seen", eid):
                self.dedupe_cache.mark(event_id)
                return True
            return False

        def _emit_to_redis(self, record):
            if record.payload is None:
                # JSON 이 아닌 줄은 원본처럼 발행하지 않고 지나간다(cursor는 전진).
                return
            payload = _payload_of(record.payload)
            eid = payload["id"]
            redis_client.xadd("q:team:events", payload, maxlen=5000, approximate=True)
            to = payload["to"]
            if to and to not in ("any", "all"):
                if to not in ACK_SKIP_TO and "," not in to:
                    redis_client.hset("q:team:ack_wait", "%s|%s" % (to, eid), time.time())
                redis_client.publish("q:team:wake:%s" % to, json.dumps(payload, ensure_ascii=False))
            # 261226: q:team:seen 은 '끝까지 발행 성공' 뒤에만 기록 — 중간 실패 시 retry 가 다시 발행한다(at-least-once).
            if eid:
                redis_client.sadd("q:team:seen", eid)
                redis_client.expire("q:team:seen", 7 * 24 * 3600)
            src = payload["source"]
            if src:
                for k in list(redis_client.hkeys("q:team:ack_wait")):
                    if k.startswith(src + "|"):
                        redis_client.hdel("q:team:ack_wait", k)
                        redis_client.hset("q:team:acked", k, time.time())
                for k in list(redis_client.hkeys("q:ack_wait")):
                    if k.startswith(src + "|"):
                        redis_client.hdel("q:ack_wait", k)
                        redis_client.hset("q:acked", k, time.time())
            self._recent.append(payload)
            if len(self._recent) > RECENT_KEEP:
                self._recent = self._recent[-RECENT_KEEP:]
            print("event->redis", eid, payload["source"], "->", to, flush=True)

        def refresh_cache(self, force=False, cache_path=None, redis_key=None):
            """로컬 NVMe + Redis 스냅샷 갱신 — 소비자가 NAS 동기 읽기 없이 읽게."""
            now = time.time()
            if not force and (now - self._last_cache_ts) < CACHE_HEARTBEAT_SEC:
                return
            self._last_cache_ts = now
            try:
                if SAFE_MOD_DIR not in sys.path:
                    sys.path.insert(0, SAFE_MOD_DIR)
                from nas_sync_io_guard import atomic_write_nvme_cache
                atomic_write_nvme_cache(cache_path or RECENT_CACHE_PATH, self._recent,
                                        updated_at=now, max_events=RECENT_KEEP)
                envj = json.dumps({"updated_at": now, "events": self._recent[-RECENT_KEEP:]},
                                  ensure_ascii=False, separators=(",", ":"))
                redis_client.set(redis_key or RECENT_REDIS_KEY, envj, ex=600)
            except Exception as ex:  # 캐시 실패는 발행 흐름을 막지 않는다
                print("glue cache warn", ex, flush=True)

    return TeamGlueSafe(events_path=Path(events_path), cursor_path=Path(cursor_path),
                        redis_client=redis_client, max_batch=200, max_read_bytes=262144, env=env)


def safe_main_loop(redis_client=r, events_path=EVENTS, cursor_path=CURSOR_PATH,
                     cache_path=RECENT_CACHE_PATH, redis_key=RECENT_REDIS_KEY,
                     attrs_out=None):
    """safe v1 본체. (테스트에서는 임시 경로/가짜 redis로 같은 함수를 호출한다.)"""
    from pathlib import Path
    if SAFE_MOD_DIR not in sys.path:
        sys.path.insert(0, SAFE_MOD_DIR)
    import event_redis_glue_safe as _safe
    ep, cp = Path(events_path), Path(cursor_path)
    glue = build_team_glue(redis_client, ep, cp)

    # 기존 NVMe 캐시가 있으면 recent 목록을 이어받는다.
    try:
        if Path(cache_path).is_file():
            _old = json.loads(Path(cache_path).read_text(encoding="utf-8"))
            if isinstance(_old, dict) and isinstance(_old.get("events"), list):
                glue._recent = [x for x in _old["events"][-RECENT_KEEP:] if isinstance(x, dict)]
    except Exception:
        glue._recent = []

    # 첫 기동(또는 cursor 분실) 때만 파일 끝(EOF)에서 시작 — 옛 알림 재생 금지(원본 의미 보존).
    # 이후 재시작은 durable cursor에서 이어 읽어 미발행 백로그를 잃지 않는다.
    if not cp.exists():
        try:
            _st = ep.stat()
            _size, _inode = int(_st.st_size), int(getattr(_st, "st_ino", 0))
        except OSError:
            _size, _inode = 0, 0
        _safe.save_cursor(cp, _safe.CursorState(
            version=1, source_path=str(ep), inode=_inode, offset=_size,
            line_count=0, last_event_id="", updated_at=time.time()))
        print("glue safe bootstrap cursor@EOF", _size, flush=True)

    _c = _safe.load_cursor(cp, ep)
    print("glue safe v1 start cursor", _c.offset, "inode", _c.inode, flush=True)
    glue.refresh_cache(force=True, cache_path=cache_path, redis_key=redis_key)

    while True:
        try:
            res = glue.run_once()
            if attrs_out is not None and callable(attrs_out):
                attrs_out(glue, res)
            if res.failed:
                print("glue safe publish failed at", res.committed_offset, res.error[:200], flush=True)
                time.sleep(3)
            elif res.published or res.skipped_duplicate or res.held_partial_bytes:
                if res.skipped_duplicate:
                    print("glue safe skipped_duplicate", res.skipped_duplicate, "cursor", res.committed_offset, flush=True)
                glue.refresh_cache(cache_path=cache_path, redis_key=redis_key)
                if res.published or res.held_partial_bytes:
                    time.sleep(0.2)  # 밀린 줄 빠르게 소진
                    continue
            glue.refresh_cache(cache_path=cache_path, redis_key=redis_key)
        except Exception as ex:
            print("glue safe error", type(ex).__name__, str(ex)[:200], flush=True)
            time.sleep(3)
        time.sleep(1)


def main():
    if _safe_v1_enabled():
        safe_main_loop()
    else:
        print("glue legacy rollback (EVENT_REDIS_SAFE_V1=0)", flush=True)
        legacy_main()


if __name__ == "__main__":
    import sys as _nas_sys
    if "/home/fred9303/.hermes/scripts" not in _nas_sys.path:
        _nas_sys.path.insert(0, "/home/fred9303/.hermes/scripts")
    from zr_modules.zr_core import ensure_nas_mounted as _ensure_nas_mounted
    _ensure_nas_mounted("/mnt/nas_10tb")
    main()
