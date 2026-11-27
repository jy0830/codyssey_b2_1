"""서비스 계층: 검색/요약/예산/입출력 '비즈니스 로직'.

[왜 이 파일이 따로 있나 — Service 계층]
Storage는 '파일 한 개'만 다루고, CLI는 '화면 입출력'만 다룬다.
그 사이에서 '여러 저장소를 조합해 의미 있는 기능을 만드는' 역할이 Service다.
예: summary는 거래(Repository)와 예산(BudgetStore)을 '함께' 읽어 계산한다.

[중요한 설계 원칙] 이 계층은 print()를 하지 않는다.
계산 결과(숫자/리스트/dict)만 돌려주고, 그걸 '어떻게 보여줄지'는 CLI가 정한다.
→ 덕분에 화면 없이도 로직을 테스트할 수 있고, 계산과 표시가 섞이지 않는다.
"""
from __future__ import annotations

import csv
from pathlib import Path
from typing import Iterator

from .models import Transaction, validate_amount, validate_date, validate_type
from .storage import BudgetStore, CategoryStore, TransactionRepository


class BudgetService:
    """세 저장소(거래/카테고리/예산)를 묶어 가계부 기능을 제공하는 '중심' 클래스."""

    def __init__(self, data_dir: Path) -> None:
        # 저장 폴더가 없으면 만든다(parents=True면 중간 폴더까지, exist_ok면 있어도 OK).
        data_dir.mkdir(parents=True, exist_ok=True)
        # 세 저장소를 한꺼번에 준비. 이후 self.txs / self.categories / self.budgets 로 접근.
        # 각 저장소 __init__이 담당 파일을 자동 생성하므로, 여기까지 오면 3개 파일이 준비된다.
        self.txs = TransactionRepository(data_dir)
        self.categories = CategoryStore(data_dir)
        self.budgets = BudgetStore(data_dir)

    # ---------------- 조회/검색 (스트리밍 유지) ----------------
    def recent(self, limit: int) -> list[Transaction]:
        """최신순 거래를 limit개 돌려준다.

        [정렬 기준] (날짜, id) 내림차순. 같은 날이면 id가 큰(나중에 추가된) 게 먼저.
        [주의] 정렬은 전체를 비교해야 하므로 여기서는 stream의 결과를 모두 모은다.
               '최신 N개'만 뽑는 것이라도, 최신을 알려면 일단 다 봐야 하기 때문.
        """
        items = sorted(self.txs.stream(), key=lambda t: (t.date, t.id), reverse=True)
        return items[:limit]                     # 앞에서 limit개만 잘라 반환

    def search(
        self,
        date_from: str | None = None,   # 이 날짜 이상 (None이면 조건 무시)
        date_to: str | None = None,     # 이 날짜 이하
        category: str | None = None,
        type_: str | None = None,       # type은 파이썬 예약어라 뒤에 _ 를 붙임
        q: str | None = None,           # 메모 키워드 포함 검색
        tag: str | None = None,
    ) -> list[Transaction]:
        """여러 조건으로 거래를 걸러 최신순으로 돌려준다. (조건이 None이면 그 조건은 건너뜀)"""

        def match(tx: Transaction) -> bool:
            # '내부 함수'로 둔 이유: 위에서 받은 조건(date_from 등)을 그대로 참조하면서
            # "이 거래가 조건에 맞나?"만 깔끔히 판단하기 위해. 하나라도 어긋나면 즉시 False.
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

        # (tx for tx in ... if match(tx)) 는 '제너레이터 식' → 조건 통과분만 하나씩 흘려보냄.
        # 리스트가 아니라 제너레이터라서 스트리밍 성질을 유지한다.
        matched = (tx for tx in self.txs.stream() if match(tx))
        return sorted(matched, key=lambda t: (t.date, t.id), reverse=True)

    # ---------------- 요약/예산 ----------------
    def summary(self, month: str, top: int) -> dict:
        """특정 월의 요약(총수입/총지출/잔액/지출 TOP N/예산)을 dict로 돌려준다.

        [반환을 dict로 한 이유] 여러 값을 한 번에 넘기되, CLI가 보기 좋게 출력하도록
        '계산 결과만' 담아 전달한다. 화면 문구는 전혀 만들지 않는다.
        """
        # 해당 월(YYYY-MM-)로 시작하는 거래만 추린다. (예: "2024-01-" 로 시작)
        txs = [tx for tx in self.txs.stream() if tx.date.startswith(month + "-")]
        if not txs:
            return {"empty": True}               # 데이터 없는 달 → CLI가 "데이터 없음" 출력
        income = sum(t.amount for t in txs if t.type == "income")    # 총 수입
        expense = sum(t.amount for t in txs if t.type == "expense")  # 총 지출
        # 카테고리별 지출 합계를 누적한다.
        by_category: dict[str, int] = {}
        for t in txs:
            if t.type == "expense":
                # dict.get(키, 0): 아직 없는 카테고리면 0에서 시작해 더한다.
                by_category[t.category] = by_category.get(t.category, 0) + t.amount
        # 금액 큰 순으로 정렬해 상위 top개만.
        top_categories = sorted(by_category.items(), key=lambda kv: kv[1], reverse=True)[:top]
        return {
            "empty": False,
            "income": income,
            "expense": expense,
            "balance": income - expense,         # 잔액 = 수입 - 지출
            "top_categories": top_categories,
            "budget": self.budgets.get(month),   # 예산(없으면 None) → CLI가 사용률 계산에 사용
        }

    # ---------------- 입출력(CSV) ----------------
    def export_csv(self, out_path: Path, transactions: list[Transaction]) -> int:
        """주어진 거래들을 CSV 파일로 저장하고, 저장한 건수를 돌려준다.

        [CSV 스키마 고정] 헤더 순서를 date,type,category,amount,memo,tags 로 못박아
        import와 호환되게 한다. newline="" 는 윈도우에서 빈 줄이 끼는 것을 막는 표준 설정.
        """
        with out_path.open("w", encoding="utf-8", newline="") as f:
            writer = csv.writer(f)
            writer.writerow(["date", "type", "category", "amount", "memo", "tags"])  # 헤더
            for tx in transactions:
                writer.writerow([
                    tx.date, tx.type, tx.category, tx.amount, tx.memo,
                    ",".join(tx.tags),           # 태그 리스트 → "a,b" 한 칸 문자열로
                ])
        return len(transactions)

    def import_csv(self, in_path: Path) -> tuple[int, int]:
        """CSV를 읽어 거래를 일괄 등록. (등록 건수, 건너뛴 건수)를 돌려준다.

        [왜 한 건 실패해도 멈추지 않나] 한 줄이 잘못돼도 전체를 중단하지 않고,
        그 줄만 skipped로 세고 계속 진행 → 가능한 많은 데이터를 살리려는 의도.
        """
        imported = skipped = 0
        valid_categories = set(self.categories.list())   # set으로 만들어 'in' 검사 빠르게
        with in_path.open("r", encoding="utf-8", newline="") as f:
            reader = csv.DictReader(f)           # 헤더를 키로 해서 각 줄을 dict로 읽음
            for row in reader:
                try:
                    # 모델의 검증 함수를 '재사용' → add와 동일한 규칙으로 입력 검증
                    date = validate_date(row["date"])
                    type_ = validate_type(row["type"])
                    amount = validate_amount(row["amount"])
                    category = (row.get("category") or "").strip()
                    if category not in valid_categories:
                        skipped += 1             # 등록 안 된 카테고리면 건너뜀
                        continue
                    tags = [t.strip() for t in (row.get("tags") or "").split(",") if t.strip()]
                    tx = Transaction(
                        id=self.txs.next_id(),   # 새 id 발급
                        type=type_,
                        date=date,
                        amount=amount,
                        category=category,
                        memo=(row.get("memo") or "").strip(),
                        tags=tags,
                    )
                    self.txs.append(tx)          # 파일에 추가
                    imported += 1
                except Exception:
                    # 어떤 이유로든 이 줄이 실패하면 건너뛴 것으로 세고 다음 줄로.
                    skipped += 1
        return imported, skipped
