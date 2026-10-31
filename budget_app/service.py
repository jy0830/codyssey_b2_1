"""서비스 계층: 검색/요약/예산/입출력 비즈니스 로직."""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterator

from .models import Transaction, validate_amount, validate_date, validate_type
from .storage import BudgetStore, CategoryStore, TransactionRepository


class BudgetService:
    """저장소들을 묶어 가계부 기능을 제공한다."""

    def __init__(self, data_dir: Path) -> None:
        data_dir.mkdir(parents=True, exist_ok=True)
        self.txs = TransactionRepository(data_dir)
        self.categories = CategoryStore(data_dir)
        self.budgets = BudgetStore(data_dir)

    # --- 조회/검색 (스트리밍 유지) ---
    def recent(self, limit: int) -> list[Transaction]:
        """최신순(날짜 + id 기준) 거래를 limit 개 반환."""
        items = sorted(self.txs.stream(), key=lambda t: (t.date, t.id), reverse=True)
        return items[:limit]

    def search(
        self,
        date_from: str | None = None,
        date_to: str | None = None,
        category: str | None = None,
        type_: str | None = None,
        q: str | None = None,
        tag: str | None = None,
    ) -> list[Transaction]:
        def match(tx: Transaction) -> bool:
            if date_from and tx.date < date_from:
                return False
            if date_to and tx.date > date_to:
                return False
            if category and tx.category != category:
                return False
            if type_ and tx.type != type_:
                return False
            if q and q not in tx.memo:
                return False
            if tag and tag not in tx.tags:
                return False
            return True

        matched = (tx for tx in self.txs.stream() if match(tx))
        return sorted(matched, key=lambda t: (t.date, t.id), reverse=True)

    # --- 요약/예산 ---
    def summary(self, month: str, top: int) -> dict:
        txs = [tx for tx in self.txs.stream() if tx.date.startswith(month + "-")]
        if not txs:
            return {"empty": True}
        income = sum(t.amount for t in txs if t.type == "income")
        expense = sum(t.amount for t in txs if t.type == "expense")
        by_category: dict[str, int] = {}
        for t in txs:
            if t.type == "expense":
                by_category[t.category] = by_category.get(t.category, 0) + t.amount
        top_categories = sorted(by_category.items(), key=lambda kv: kv[1], reverse=True)[:top]
        return {
            "empty": False,
            "income": income,
            "expense": expense,
            "balance": income - expense,
            "top_categories": top_categories,
            "budget": self.budgets.get(month),
        }

    # --- 입출력 ---
    def export_csv(self, out_path: Path, transactions: list[Transaction]) -> int:
        with out_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["date", "type", "category", "amount", "memo", "tags"])
            for tx in transactions:
                writer.writerow([
                    tx.date, tx.type, tx.category, tx.amount, tx.memo,
                    ",".join(tx.tags),
                ])
        return len(transactions)

    def import_csv(self, in_path: Path) -> tuple[int, int]:
        """CSV를 읽어 거래를 일괄 등록. (등록 건수, 건너뛴 건수) 반환."""
        imported = skipped = 0
        valid_categories = set(self.categories.list())
        with in_path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)
            for row in reader:
                try:
                    date = validate_date(row["date"])
                    type_ = validate_type(row["type"])
                    amount = validate_amount(row["amount"])
                    category = (row.get("category") or "").strip()
                    if category not in valid_categories:
                        skipped += 1
                        continue
                    tags = [t.strip() for t in (row.get("tags") or "").split(",") if t.strip()]
                    tx = Transaction(
                        id=self.txs.next_id(),
                        type=type_,
                        date=date,
                        amount=amount,
                        category=category,
                        memo=(row.get("memo") or "").strip(),
                        tags=tags,
                    )
                    self.txs.append(tx)
                    imported += 1
                except Exception:
                    skipped += 1
        return imported, skipped
