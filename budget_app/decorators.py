"""공통 관심사(실행 로그 + 시간 측정)를 분리하는 데코레이터.

[왜 이 파일이 따로 있나]
"함수가 언제 시작했고 몇 ms 걸렸나" 같은 기록 코드는 거의 모든 함수에 공통으로
필요하지만, 그 코드를 함수 본문마다 복사해 넣으면 본문이 지저분해진다.
데코레이터로 '한 번만' 작성해 두고 @log_time 한 줄로 어디든 덧씌우면,
본문(진짜 하는 일)과 부가기능(로그/시간)이 깔끔하게 분리된다.
이것을 '횡단 관심사(cross-cutting concern)의 분리'라고 부른다.
"""
from __future__ import annotations

import functools
import sys
import time
from typing import Callable, TypeVar

# 데코레이터가 "어떤 함수든" 받아서 "같은 종류의 함수"를 돌려준다는 뜻의 타입 변수.
# (타입 힌트용. 실제 동작에는 영향 없고, 에디터/검사기에게 계약을 알려줄 뿐이다.)
F = TypeVar("F", bound=Callable[..., object])

# 디버그 로그 출력 스위치. True로 바꾸면 아래 print들이 동작한다.
# stdout(결과 화면)이 아니라 stderr로만 찍어서, 프로그램의 실제 출력과 섞이지 않게 한다.
DEBUG = False


def log_time(func: F) -> F:
    """함수 실행 로그와 실행 시간을 stderr에 남기는 데코레이터.

    [실행 시점 주의]
    이 log_time 자체는 프로그램이 import될 때 '딱 한 번'만 실행된다.
    그때 아래 wrapper 함수를 만들어서 return 하고, 그 wrapper가 원래 함수의
    자리를 대신 차지한다. 즉 @log_time 이 붙은 함수를 호출하면 실제로는
    wrapper가 먼저 불리고, wrapper가 내부에서 원래 함수(func)를 대신 호출한다.

    매개변수 func : 데코레이터가 감쌀 '원래 함수'. (예: stream)
                   데코레이션 이후 func은 wrapper 안에만 숨어서 보관된다.
    """

    # @functools.wraps(func): wrapper가 원래 함수(func)의 이름/독스트링을 그대로
    # 물려받게 해주는 '도우미 데코레이터'. 이게 없으면 func.__name__ 이 "wrapper"가
    # 되어 로그가 엉뚱하게 찍힌다. (원래 함수는 wrapper.__wrapped__ 로도 꺼낼 수 있다.)
    @functools.wraps(func)
    def wrapper(*args, **kwargs):
        # *args, **kwargs : 원래 함수가 어떤 인자를 받든 그대로 넘겨주기 위한 통로.
        start = time.perf_counter()          # 시작 시각 기록 (고해상도 타이머)
        if DEBUG:
            print(f"[LOG] {func.__name__} 시작", file=sys.stderr)
        try:
            # 여기서 '원래 함수'를 실제로 호출한다. 이 return 값이 호출자에게 그대로 전달된다.
            # (stream처럼 제너레이터면, 여기서는 제너레이터 '객체'만 만들어져 반환되고
            #  본문은 나중에 값을 꺼낼 때 실행된다.)
            return func(*args, **kwargs)
        finally:
            # finally는 예외가 나든 안 나든 '반드시' 실행 → 시간 측정을 빠뜨리지 않으려는 의도.
            if DEBUG:
                elapsed = (time.perf_counter() - start) * 1000  # 초 → 밀리초
                print(f"[LOG] {func.__name__} 종료 ({elapsed:.1f}ms)", file=sys.stderr)

    # 만들어진 wrapper를 돌려준다. 이 반환값이 원래 함수 이름(stream 등)에 다시 대입된다.
    return wrapper  # type: ignore[return-value]
