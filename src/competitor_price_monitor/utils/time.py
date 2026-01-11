from __future__ import annotations

import random
import time


def polite_delay(min_sec: float, max_sec: float) -> None:
    if max_sec <= 0:
        return
    time.sleep(random.uniform(min_sec, max_sec))


def backoff_sleep(base_sec: float, attempt: int) -> None:
    # exponential-ish with jitter
    jitter = random.uniform(0.85, 1.25)
    sleep_s = base_sec * (attempt**1.5) * jitter
    time.sleep(sleep_s)
