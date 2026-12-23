# 외부 호출 통합 게이트웨이 첫 조각 (261217-ORG09, 뮤즈2 2026-12-18)
# 목적: 외부 API·웹 호출을 한곳으로 모아 도메인별 속도 제한, 응답 캐시,
# 실패 시 옛 응답 폴백, 동시 호출 제한, 호출 통계를 처리한다.
# 비밀 값은 기록하지 않는다. 주소의 질의 문자열도 통계에 남기지 않는다.
import threading
import time
import urllib.parse
import urllib.request


class RateLimited(Exception):
    pass


class _Bucket:
    def __init__(self, rate_per_sec, burst):
        self.rate = float(rate_per_sec)
        self.capacity = float(burst)
        self.tokens = float(burst)
        self.updated = time.monotonic()
        self.lock = threading.Lock()

    def take(self):
        with self.lock:
            now = time.monotonic()
            self.tokens = min(self.capacity, self.tokens + (now - self.updated) * self.rate)
            self.updated = now
            if self.tokens >= 1.0:
                self.tokens -= 1.0
                return True
            return False


class ExternalGateway:
    def __init__(self, rate_per_sec=2.0, burst=5, cache_ttl=60.0, max_concurrent=4):
        self.rate = rate_per_sec
        self.burst = burst
        self.ttl = cache_ttl
        self._buckets = {}
        self._cache = {}  # url -> (저장시각, 본문 bytes)
        self._lock = threading.Lock()
        self._sem = threading.Semaphore(max_concurrent)
        self.stats = {"calls": 0, "cache_hits": 0, "rate_limited": 0,
                      "fallbacks": 0, "errors": 0, "upstream": 0}

    def _bucket(self, domain):
        with self._lock:
            if domain not in self._buckets:
                self._buckets[domain] = _Bucket(self.rate, self.burst)
            return self._buckets[domain]

    def fetch(self, url, timeout=10.0, opener=None, headers=None):
        """bytes 반환. 캐시가 신선하면 그대로, 속도 제한에 걸리거나
        상류가 실패하면 옛 캐시가 있을 때 그것으로 폴백한다."""
        with self._lock:
            self.stats["calls"] += 1
            hit = self._cache.get(url)
        if hit and time.monotonic() - hit[0] < self.ttl:
            with self._lock:
                self.stats["cache_hits"] += 1
            return hit[1]
        domain = urllib.parse.urlparse(url).netloc or "local"
        if not self._bucket(domain).take():
            with self._lock:
                self.stats["rate_limited"] += 1
                if hit:
                    self.stats["fallbacks"] += 1
            if hit:
                return hit[1]
            raise RateLimited(domain)
        with self._sem:
            try:
                if opener is not None:
                    body = opener(url, timeout)
                else:
                    req = urllib.request.Request(url, headers=headers or {})
                    with urllib.request.urlopen(req, timeout=timeout) as r:
                        body = r.read()
            except Exception:
                with self._lock:
                    self.stats["errors"] += 1
                    if hit:
                        self.stats["fallbacks"] += 1
                if hit:
                    return hit[1]
                raise
        with self._lock:
            self.stats["upstream"] += 1
            self._cache[url] = (time.monotonic(), body)
        return body

    def cache_hit_rate(self):
        c = self.stats["calls"]
        return round(self.stats["cache_hits"] / c, 3) if c else 0.0
