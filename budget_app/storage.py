"""저장소 계층: JSONL 파일 기반 I/O (제너레이터 스트리밍)."""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Iterator

from .decorators import log_time
from .models import Transaction

DEFAULT_CATEGORIES = ["food", "transport", "rent", "salary", "etc"]


class TransactionRepository:
    """transactions.jsonl 파일을 관리하는 저장소."""

    def __init__(self, data_dir: Path) -> None:
        self.path = data_dir / "transactions.jsonl"
        self.path.touch(exist_ok=True)

    @log_time
    def stream(self) -> Iterator[Transaction]:
        """파일을 한 줄씩 읽어 거래를 순차적으로 yield (스트리밍)."""
        with self.path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                yield Transaction.from_dict(json.loads(line))

    def next_id(self) -> str:
        """가장 큰 번호 + 1 형태의 새 id 생성."""
        max_num = 0
        for tx in self.stream():
            if tx.id.startswith("TX-"):
                try:
                    max_num = max(max_num, int(tx.id[3:]))
                except ValueError:
                    pass
        return f"TX-{max_num + 1:06d}"

    def append(self, tx: Transaction) -> None:
        with self.path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(tx.to_dict(), ensure_ascii=False) + "\n")

    def _rewrite(self, transactions: list[Transaction]) -> None:
        """임시 파일에 전체를 쓴 뒤 원자적으로 교체."""
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            for tx in transactions:
                f.write(json.dumps(tx.to_dict(), ensure_ascii=False) + "\n")
        os.replace(tmp, self.path)

    def delete(self, tx_id: str) -> bool:
        items = list(self.stream())
        remained = [t for t in items if t.id != tx_id]
        if len(remained) == len(items):
            return False
        self._rewrite(remained)
        return True

    def update(self, tx_id: str, fields: dict) -> bool:
        items = list(self.stream())
        found = False
        for tx in items:
            if tx.id == tx_id:
                for key, value in fields.items():
                    setattr(tx, key, value)
                found = True
                break
        if found:
            self._rewrite(items)
        return found

    def category_in_use(self, category: str) -> bool:
        return any(tx.category == category for tx in self.stream())


class CategoryStore:
    """categories.jsonl 파일을 관리하는 저장소."""

    def __init__(self, data_dir: Path) -> None:
        self.path = data_dir / "categories.jsonl"
        if not self.path.exists():
            # 초기 실행: 기본 카테고리 자동 생성 (안 A)
            self._write(DEFAULT_CATEGORIES)

    def _write(self, categories: list[str]) -> None:
        with self.path.open("w", encoding="utf-8") as f:
            for name in categories:
                f.write(json.dumps({"name": name}, ensure_ascii=False) + "\n")

    def list(self) -> list[str]:
        result: list[str] = []
        with self.path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    result.append(json.loads(line)["name"])
        return result

    def exists(self, name: str) -> bool:
        return name in self.list()

    def add(self, name: str) -> bool:
        categories = self.list()
        if name in categories:
            return False
        categories.append(name)
        self._write(categories)
        return True

    def remove(self, name: str) -> bool:
        categories = self.list()
        if name not in categories:
            return False
        categories.remove(name)
        self._write(categories)
        return True


class BudgetStore:
    """budgets.jsonl 파일을 관리하는 저장소 (월별 예산)."""

    def __init__(self, data_dir: Path) -> None:
        self.path = data_dir / "budgets.jsonl"
        self.path.touch(exist_ok=True)

    def _load(self) -> dict[str, int]:
        budgets: dict[str, int] = {}
        with self.path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    row = json.loads(line)
                    budgets[row["month"]] = int(row["amount"])
        return budgets

    def set(self, month: str, amount: int) -> None:
        budgets = self._load()
        budgets[month] = amount
        with self.path.open("w", encoding="utf-8") as f:
            for m, a in budgets.items():
                f.write(json.dumps({"month": m, "amount": a}, ensure_ascii=False) + "\n")

    def get(self, month: str) -> int | None:
        return self._load().get(month)
