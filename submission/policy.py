"""Gateway reliability policy for the Day 25 lab.

Bounded retries use full jitter and respect retry-after. Per-model circuit
breakers allow a single half-open request, while per-tenant token buckets
and an inflight limit control admission. All shared mutable state is locked.
Only Python standard-library modules are used.
"""
from __future__ import annotations

import random
import threading
import time

# --------------------------------------------------------------------------
# Tunables. The lab reads these; justify each value in REPORT.md.
# --------------------------------------------------------------------------
CONFIG = {
    "primary_model": "main-large",
    "fallback_model": "fallback-small",  # degraded model when the primary fails
    "max_attempts": 2,                   # includes the initial call, per model
    "request_timeout_s": 10.0,           # per provider call
    "max_inflight": 12,                 # soft admission limit across tenants
    "tenant_rate_per_s": 10.0,           # request-token refill per tenant
    "tenant_burst": 12,                  # capacity of each tenant's bucket
    "breaker_failure_threshold": 5,      # consecutive failed provider attempts
    "breaker_reset_s": 2.0,              # cooldown before a half-open request
}


# --------------------------------------------------------------------------
# B1 · Retry with backoff
# --------------------------------------------------------------------------
def backoff_delay(
    attempt: int,
    retry_after_s: float | None,
    rng: random.Random,
) -> float:
    # Giá trị cho lượt thử đầu, sẽ đánh giá lại bằng số đo.
    base_s = 0.05
    cap_s = 0.20

    # Full jitter với khoảng chờ tăng theo số lần retry.
    ceiling = min(cap_s, base_s * (2 ** max(0, attempt - 1)))
    delay = rng.uniform(0.0, ceiling)

    # Chờ tối thiểu theo yêu cầu provider, cộng jitter.
    if retry_after_s is not None:
        return max(0.0, retry_after_s) + delay

    return delay


def is_retryable(status: int) -> bool:
    return status in {429, 500, 502, 503, 504}


# --------------------------------------------------------------------------
# B2 · Circuit breaker (one instance per model)
# --------------------------------------------------------------------------
class CircuitBreaker:
    def __init__(self, failure_threshold: int, reset_s: float):
        self.failure_threshold = failure_threshold
        self.reset_s = reset_s
        self.state = "closed"
        self._failures = 0
        self._opened_at = 0.0
        self._generation = 0
        self._lock = threading.Lock()
        self._local = threading.local()

    def _open(self) -> None:
        # Gọi khi đang giữ lock.
        self.state = "open"
        self._failures = 0
        self._opened_at = time.monotonic()
        self._generation += 1

    def allow(self) -> bool:
        with self._lock:
            self._local.generation = None

            if self.state == "open":
                elapsed = time.monotonic() - self._opened_at
                if elapsed < self.reset_s:
                    return False

                # Hết thời gian chờ: nhận một request thăm dò.
                self.state = "half-open"
                self._generation += 1

            elif self.state == "half-open":
                return False

            self._local.generation = self._generation
            return True

    def record(self, success: bool) -> None:
        with self._lock:
            # Bỏ kết quả đến muộn của request thuộc thế hệ cũ.
            generation = getattr(self._local, "generation", None)
            if generation != self._generation:
                return

            if self.state == "half-open":
                if success:
                    self.state = "closed"
                    self._failures = 0
                    self._generation += 1
                else:
                    self._open()
                return

            if self.state == "closed":
                if success:
                    self._failures = 0
                else:
                    self._failures += 1
                    if self._failures >= self.failure_threshold:
                        self._open()


# --------------------------------------------------------------------------
# C1 · Per-tenant token bucket
# --------------------------------------------------------------------------
class TokenBucket:
    def __init__(self, rate_per_s: float, burst: int):
        self.rate_per_s = rate_per_s
        self.burst = float(burst)
        self.tokens = float(burst)
        self.updated_at = time.monotonic()
        self.lock = threading.Lock()

    def allow(self) -> bool:
        with self.lock:
            now = time.monotonic()
            elapsed = max(0.0, now - self.updated_at)

            self.tokens = min(
                self.burst,
                self.tokens + elapsed * self.rate_per_s,
            )
            self.updated_at = now

            if self.tokens < 1.0:
                return False

            self.tokens -= 1.0
            return True


# --------------------------------------------------------------------------
# C2 · Admission control / load shedding
# --------------------------------------------------------------------------
def should_shed(
    inflight: int,
    recent_p95_ttft_ms: float | None,
) -> bool:
    return inflight >= int(CONFIG["max_inflight"])


def now() -> float:
    return time.monotonic()
