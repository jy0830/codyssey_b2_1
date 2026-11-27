"""데이터 모델 정의 + 입력 검증 함수.

[왜 이 파일이 따로 있나 — 모델(Model) 계층]
'거래 한 건이 어떤 모양인지(필드)'와 '올바른 값인지 검사하는 규칙'은
프로그램의 가장 밑바탕이다. 이걸 한 곳에 모아두면:
 1) 다른 계층(CLI/Service/Storage)이 모두 같은 규칙을 공유하고,
 2) 검증 규칙이 바뀌어도 이 파일만 고치면 된다.
add(대화형), update(옵션), import(CSV) 세 경로가 전부 아래 validate_* 를 재사용한다.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime


@dataclass
class Transaction:
    """거래 내역 한 건을 표현하는 데이터 구조.

    [왜 @dataclass?]
    @dataclass를 붙이면 __init__, __repr__, __eq__ 같은 반복 코드를 파이썬이
    자동으로 만들어 준다. 즉 아래 필드 선언만으로 'id, type, date...를 받는 생성자'가
    공짜로 생긴다. 데이터를 담는 그릇을 간결하게 정의하려는 의도.
    """

    # 각 필드 옆의 타입 힌트(: str 등)는 "이 칸엔 이런 값이 들어온다"는 계약을 명시한다.
    id: str                 # 유일 식별자. 예: "TX-000012"
    type: str               # "income"(수입) 또는 "expense"(지출)
    date: str               # "YYYY-MM-DD" 형식 문자열
    amount: int             # 양수 정수 (금액)
    category: str           # 등록된 카테고리 이름
    memo: str = ""          # 선택 항목. 기본값 "" → 입력 안 하면 빈 문자열
    # tags는 리스트인데, 기본값으로 []를 직접 쓰면 모든 객체가 '같은 리스트'를 공유하는
    # 파이썬의 유명한 함정이 있다. field(default_factory=list)는 객체마다 '새 빈 리스트'를
    # 만들어 주어 그 함정을 피한다.
    tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        """객체 → 딕셔너리. 파일에 JSON으로 저장할 때 쓴다. (asdict가 전 필드를 자동 변환)"""
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Transaction":
        """딕셔너리 → 객체. 파일에서 읽은 JSON 한 줄을 Transaction으로 되돌릴 때 쓴다.

        [왜 분리했나] 저장(to_dict)과 복원(from_dict)을 짝으로 두면, 파일 포맷과
        프로그램 내부 객체 사이의 변환 규칙이 이 두 메서드에만 모인다.
        """
        tags = data.get("tags") or []
        # CSV에서 온 데이터는 tags가 "a,b" 같은 문자열일 수 있으니, 리스트로 정규화한다.
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
        # str(...)/int(...)로 한 번 더 감싸는 이유: JSON이나 CSV에서 타입이 어긋나 들어와도
        # (예: 숫자가 문자열로) 여기서 선언된 타입으로 맞춰 일관성을 보장하려는 방어 코드.
        return cls(
            id=str(data["id"]),
            type=str(data["type"]),
            date=str(data["date"]),
            amount=int(data["amount"]),
            category=str(data["category"]),
            memo=str(data.get("memo", "") or ""),
            tags=list(tags),
        )


class ValidationError(Exception):
    """입력 검증 실패 시 발생시키는 '우리만의' 예외.

    [왜 직접 만들었나]
    파이썬 기본 예외 대신 이 클래스를 쓰면, CLI 맨 바깥에서 "이건 사용자 입력 문제"라고
    콕 집어 잡을 수 있다(except ValidationError). 또 hint를 함께 담아
    '원인 + 해결 힌트'를 한꺼번에 전달한다 → 과제의 '스택트레이스 대신 힌트 출력' 요구 충족.
    """

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(message)   # 원인 메시지는 부모 Exception에 저장
        self.hint = hint            # 해결 힌트는 따로 보관해서 CLI가 꺼내 쓰게 함


# 아래 validate_* 함수들은 모두 "검사해서 통과하면 '깨끗한 값'을 돌려주고,
# 틀리면 ValidationError를 던진다"는 같은 약속(계약)을 따른다. 반환 타입 힌트가 그 계약이다.

def validate_type(value: str) -> str:
    """타입이 income/expense 인지 검사. 앞뒤 공백 제거 + 소문자화까지 해서 돌려준다."""
    value = value.strip().lower()
    if value not in ("income", "expense"):
        raise ValidationError(
            "type은 income 또는 expense 여야 합니다.",
            "예: expense",
        )
    return value


def validate_date(value: str) -> str:
    """날짜가 YYYY-MM-DD 형식인지 검사."""
    value = value.strip()
    try:
        # strptime은 형식에 안 맞으면 ValueError를 낸다. 이걸 우리 예외로 바꿔 던진다.
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise ValidationError(
            "날짜 형식이 올바르지 않습니다 (YYYY-MM-DD).",
            "예: 2024-01-15",
        )
    return value


def validate_amount(value) -> int:
    """금액이 '양수 정수'인지 검사. 문자열로 들어와도 int로 바꿔 돌려준다."""
    try:
        amount = int(str(value).strip())
    except ValueError:
        raise ValidationError("금액은 정수여야 합니다.", "예: 15000")
    if amount <= 0:
        raise ValidationError("금액은 양수여야 합니다.", "예: 15000")
    return amount


def validate_month(value: str) -> str:
    """월이 YYYY-MM 형식인지 검사. (summary/budget/export에서 사용)"""
    value = value.strip()
    try:
        datetime.strptime(value, "%Y-%m")
    except ValueError:
        raise ValidationError(
            "월 형식이 올바르지 않습니다 (YYYY-MM).",
            "예: 2024-01",
        )
    return value
