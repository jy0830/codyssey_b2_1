"""데이터 모델 정의."""
from __future__ import annotations

from dataclasses import dataclass, field, asdict
from datetime import datetime


@dataclass
class Transaction:
    """거래 내역 한 건."""

    id: str
    type: str               # "income" 또는 "expense"
    date: str               # "YYYY-MM-DD"
    amount: int             # 양수 정수
    category: str
    memo: str = ""
    tags: list[str] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict) -> "Transaction":
        tags = data.get("tags") or []
        if isinstance(tags, str):
            tags = [t.strip() for t in tags.split(",") if t.strip()]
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
    """입력 검증 실패 시 발생. (원인 + 힌트 메시지 포함)"""

    def __init__(self, message: str, hint: str = "") -> None:
        super().__init__(message)
        self.hint = hint


def validate_type(value: str) -> str:
    value = value.strip().lower()
    if value not in ("income", "expense"):
        raise ValidationError(
            "type은 income 또는 expense 여야 합니다.",
            "예: expense",
        )
    return value


def validate_date(value: str) -> str:
    value = value.strip()
    try:
        datetime.strptime(value, "%Y-%m-%d")
    except ValueError:
        raise ValidationError(
            "날짜 형식이 올바르지 않습니다 (YYYY-MM-DD).",
            "예: 2024-01-15",
        )
    return value


def validate_amount(value) -> int:
    try:
        amount = int(str(value).strip())
    except ValueError:
        raise ValidationError("금액은 정수여야 합니다.", "예: 15000")
    if amount <= 0:
        raise ValidationError("금액은 양수여야 합니다.", "예: 15000")
    return amount


def validate_month(value: str) -> str:
    value = value.strip()
    try:
        datetime.strptime(value, "%Y-%m")
    except ValueError:
        raise ValidationError(
            "월 형식이 올바르지 않습니다 (YYYY-MM).",
            "예: 2024-01",
        )
    return value
