"""공통 관심사(실행 로그 + 시간 측정)를 분리하는 데코레이터."""
from __future__ import annotations

import functools
import sys
import time
from typing import Callable, TypeVar

F = TypeVar("F", bound=Callable[..., object])

# 디버그 로그 출력 여부 (환경에 따라 조정 가능). stderr로만 출력해 결과 화면을 방해하지 않음.
DEBUG = False


def log_time(func: F) -> F:
    """함수 실행 로그와 실행 시간을 stderr에 남기는 데코레이터."""

    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        start = time.perf_counter()
        if DEBUG:
            print(f"[LOG] {func.__name__} 시작", file=sys.stderr)
        try:
            return func(*args, **kwargs)
        finally:
            if DEBUG:
                elapsed = (time.perf_counter() - start) * 1000
                print(f"[LOG] {func.__name__} 종료 ({elapsed:.1f}ms)", file=sys.stderr)

    return wrapper  # type: ignore[return-value]
