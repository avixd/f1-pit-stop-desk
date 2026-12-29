"""Rate-limited HTTP client for OpenF1."""
import time
from collections import deque


class RateLimiter:
    """Sliding-window limiter that honours a per-second and a per-minute cap."""

    def __init__(self, per_second, per_minute, clock=time.monotonic, sleep=time.sleep):
        self.windows = [(1.0, per_second, deque()), (60.0, per_minute, deque())]
        self.clock, self.sleep = clock, sleep

    def wait(self):
        while True:
            now = self.clock()
            delay = 0.0
            for span, cap, hits in self.windows:
                while hits and now - hits[0] >= span:
                    hits.popleft()
                if len(hits) >= cap:
                    delay = max(delay, span - (now - hits[0]))
            if delay <= 0:
                break
            self.sleep(delay + 0.01)
        for _, _, hits in self.windows:
            hits.append(now)


class ApiError(RuntimeError):
    pass


class OpenF1Client:
    RETRY = {429, 500, 502, 503, 504}

    def __init__(self, base_url, limiter, session=None, max_attempts=5, sleep=time.sleep):
        if session is None:
            import requests
            session = requests.Session()
        self.base_url, self.limiter, self.http = base_url.rstrip("/"), limiter, session
        self.max_attempts, self.sleep = max_attempts, sleep

    def get(self, endpoint, **params):
        last = None
        for attempt in range(self.max_attempts):
            self.limiter.wait()
            try:
                r = self.http.get(f"{self.base_url}/{endpoint}", params=params, timeout=60)
            except OSError as e:  # requests' exceptions derive from OSError
                last = repr(e)
            else:
                if r.status_code == 200:
                    data = r.json()
                    if not isinstance(data, list):
                        raise ApiError(f"{endpoint} {params}: expected a list")
                    return data
                if r.status_code == 404:  # treated as "no rows for this filter"
                    return []
                last = f"HTTP {r.status_code}"
                if r.status_code not in self.RETRY:
                    break
            if attempt < self.max_attempts - 1:
                self.sleep(min(60, 2 ** (attempt + 1)))
        raise ApiError(f"{endpoint} {params}: {last}")
