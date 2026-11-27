"""저장소 계층: JSONL 파일 기반 I/O (제너레이터 스트리밍).

[왜 이 파일이 따로 있나 — Storage 계층]
'파일을 어떻게 읽고 쓰는가'는 지저분하고 실수가 잦은 영역이다. 이 계층이 그걸 전담하면,
윗 계층(Service/CLI)은 "파일"을 전혀 몰라도 되고 repo.append(tx) 같은 메서드만 부르면 된다.
저장 포맷(JSONL)이 CSV로 바뀌어도 이 파일만 고치면 되는 '교체 가능한 구조'가 된다.

[JSONL 이란?]
JSON Lines. 한 줄에 JSON 객체 하나씩 쌓는 포맷. 전체를 감싸는 대괄호가 없어서,
'한 줄 추가'와 '한 줄씩 읽기(스트리밍)'가 쉽다 → 대용량에 유리.
"""
from __future__ import annotations

import json
import os
from pathlib import Path
from typing import Iterator

from .decorators import log_time
from .models import Transaction

# categories.jsonl이 처음에 없을 때 자동으로 넣어줄 기본 카테고리들.
DEFAULT_CATEGORIES = ["food", "transport", "rent", "salary", "etc"]


class TransactionRepository:
    """transactions.jsonl 파일 한 개를 책임지는 저장소.

    거래의 읽기(stream)/추가(append)/수정(update)/삭제(delete)를 모두 담당한다.
    """

    def __init__(self, data_dir: Path) -> None:
        # 저장 폴더 안에 transactions.jsonl 경로를 정해 둔다.
        self.path = data_dir / "transactions.jsonl"
        # 파일이 없으면 빈 파일을 만든다(exist_ok=True면 이미 있어도 에러 안 남).
        # → '초기 실행 시 파일 자동 생성' 요구사항 처리.
        self.path.touch(exist_ok=True)

    @log_time  # ← 이 메서드 호출을 '시간 측정 포장지'로 감싼다. (본문은 아래 그대로)
    def stream(self) -> Iterator[Transaction]:
        """파일을 '한 줄씩' 읽어 거래를 하나하나 내보내는 제너레이터.

        [stream 이라는 이름의 뜻]
        전체를 리스트로 한꺼번에 반환(return)하지 않고, 물줄기처럼 '한 건씩 흘려보낸다'는 의미.

        [제너레이터(yield)의 동작]
        return 대신 yield를 쓰면 이 함수는 호출해도 즉시 실행되지 않는다.
        for 문이나 next()로 '다음 값 주세요' 할 때마다, 바로 다음 yield까지만 실행되고 멈춘다.
        덕분에 100만 줄짜리 파일도 메모리에 1줄씩만 올려 처리할 수 있다(스트리밍).
        반환 타입 Iterator[Transaction] = "Transaction을 하나씩 꺼낼 수 있는 흐름"이라는 계약.
        """
        with self.path.open("r", encoding="utf-8") as f:
            for line in f:                       # 파일 객체도 '한 줄씩' 주는 흐름이다
                line = line.strip()
                if not line:                     # 빈 줄은 건너뛴다
                    continue
                # 한 줄(JSON 문자열) → dict(json.loads) → Transaction 객체(from_dict)로 바꿔 내보냄
                yield Transaction.from_dict(json.loads(line))

    def next_id(self) -> str:
        """다음 거래 id를 "가장 큰 번호 + 1" 로 만들어 돌려준다. 예: TX-000013

        [왜 이렇게?] 파일에 기존 id들을 훑어 최대 숫자를 찾고 +1 → id가 겹치지 않게 보장.
        """
        max_num = 0
        for tx in self.stream():                 # 스트리밍으로 전부 훑으며 최대값 탐색
            if tx.id.startswith("TX-"):
                try:
                    max_num = max(max_num, int(tx.id[3:]))  # "TX-" 뒤 숫자만 떼서 비교
                except ValueError:
                    pass                          # 숫자로 못 바꾸는 이상한 id는 무시
        return f"TX-{max_num + 1:06d}"            # 06d = 6자리 0채움 → TX-000013

    def append(self, tx: Transaction) -> None:
        """거래 한 건을 파일 '맨 끝에 한 줄' 추가한다. (가장 빠르고 안전한 쓰기)"""
        with self.path.open("a", encoding="utf-8") as f:   # "a" = append(이어쓰기) 모드
            # ensure_ascii=False → 한글을 \uXXXX로 깨뜨리지 않고 그대로 저장
            f.write(json.dumps(tx.to_dict(), ensure_ascii=False) + "\n")

    def _rewrite(self, transactions: list[Transaction]) -> None:
        """파일 '전체'를 새 내용으로 다시 쓴다. (수정/삭제처럼 중간을 바꿔야 할 때 사용)

        [왜 임시 파일 + os.replace? — 원자적 교체]
        원본 파일에 바로 덮어쓰다가 도중에 프로그램이 죽으면 데이터가 반쯤 깨진다.
        그래서 먼저 임시파일(.tmp)에 '완전히' 다 쓴 뒤, os.replace로 한순간에 교체한다.
        os.replace는 '전부 성공 아니면 전부 실패'라서 중간에 깨진 파일이 남지 않는다.
        밑줄(_)로 시작하는 이름은 '이 클래스 내부에서만 쓰는 함수'라는 관례 표시.
        """
        tmp = self.path.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:   # "w" = 새로 쓰기
            for tx in transactions:
                f.write(json.dumps(tx.to_dict(), ensure_ascii=False) + "\n")
        os.replace(tmp, self.path)               # 임시파일 → 원본으로 원자적 교체

    def delete(self, tx_id: str) -> bool:
        """id가 일치하는 거래를 삭제. 삭제했으면 True, 그런 id가 없었으면 False."""
        items = list(self.stream())              # 전체를 리스트로 읽어들임
        remained = [t for t in items if t.id != tx_id]  # 지울 것만 뺀 나머지
        if len(remained) == len(items):          # 길이가 그대로면 = 지운 게 없음 = id 없음
            return False
        self._rewrite(remained)                  # 나머지로 파일 전체 재작성
        return True

    def update(self, tx_id: str, fields: dict) -> bool:
        """id가 일치하는 거래의 일부 필드만 바꾼다. fields = {"amount": 20000, ...}

        성공하면 True, 그런 id가 없으면 False.
        """
        items = list(self.stream())
        found = False
        for tx in items:
            if tx.id == tx_id:
                for key, value in fields.items():
                    setattr(tx, key, value)      # tx.key = value 를 동적으로 수행
                found = True
                break                            # 찾았으면 더 돌 필요 없음
        if found:
            self._rewrite(items)                 # 바뀐 내용 포함 전체 재작성
        return found

    def category_in_use(self, category: str) -> bool:
        """해당 카테고리를 쓰는 거래가 하나라도 있으면 True.

        [왜 필요?] 카테고리 삭제 전에 '사용 중인지' 검사하려고. any(...)는 하나라도
        만족하면 즉시 멈추므로, 스트리밍과 궁합이 좋다(전부 안 읽어도 됨).
        """
        return any(tx.category == category for tx in self.stream())


class CategoryStore:
    """categories.jsonl 파일을 책임지는 저장소. (카테고리 이름 목록 관리)"""

    def __init__(self, data_dir: Path) -> None:
        self.path = data_dir / "categories.jsonl"
        if not self.path.exists():
            # 파일이 아예 없는 '최초 실행'이면 기본 카테고리를 넣어 준다(설계안 A).
            # → 사용자가 add를 바로 할 수 있게 하려는 선택.
            self._write(DEFAULT_CATEGORIES)

    def _write(self, categories: list[str]) -> None:
        """카테고리 목록 전체를 파일에 다시 쓴다(내부용). 한 줄에 {"name": ...} 하나씩."""
        with self.path.open("w", encoding="utf-8") as f:
            for name in categories:
                f.write(json.dumps({"name": name}, ensure_ascii=False) + "\n")

    def list(self) -> list[str]:
        """파일을 읽어 카테고리 이름들을 리스트로 돌려준다."""
        result: list[str] = []
        with self.path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    result.append(json.loads(line)["name"])
        return result

    def exists(self, name: str) -> bool:
        """해당 이름의 카테고리가 등록돼 있는지 여부."""
        return name in self.list()

    def add(self, name: str) -> bool:
        """카테고리 추가. 새로 넣었으면 True, 이미 있으면 False(중복 방지)."""
        categories = self.list()
        if name in categories:
            return False
        categories.append(name)
        self._write(categories)
        return True

    def remove(self, name: str) -> bool:
        """카테고리 삭제. 지웠으면 True, 원래 없었으면 False."""
        categories = self.list()
        if name not in categories:
            return False
        categories.remove(name)
        self._write(categories)
        return True


class BudgetStore:
    """budgets.jsonl 파일을 책임지는 저장소. (월별 예산 금액 관리)

    [왜 거래/카테고리와 파일을 나눴나]
    성격이 다른 데이터는 파일을 분리해야 서로 영향을 안 준다. 과제의
    '3개 이상 파일로 분리 저장' 요구와도 맞는다. (transactions/categories/budgets)
    """

    def __init__(self, data_dir: Path) -> None:
        self.path = data_dir / "budgets.jsonl"
        self.path.touch(exist_ok=True)

    def _load(self) -> dict[str, int]:
        """파일을 읽어 {월: 예산금액} 딕셔너리로 돌려준다(내부용).

        [왜 딕셔너리로?] 같은 달을 또 설정하면 '덮어쓰기'가 되어야 하는데,
        딕셔너리는 같은 키에 다시 넣으면 자동으로 최신값만 남아 처리가 간단하다.
        """
        budgets: dict[str, int] = {}
        with self.path.open("r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if line:
                    row = json.loads(line)
                    budgets[row["month"]] = int(row["amount"])
        return budgets

    def set(self, month: str, amount: int) -> None:
        """특정 월의 예산을 저장(있으면 갱신). 딕셔너리에 반영 후 전체를 다시 쓴다."""
        budgets = self._load()
        budgets[month] = amount                  # 같은 달이면 덮어쓰기
        with self.path.open("w", encoding="utf-8") as f:
            for m, a in budgets.items():
                f.write(json.dumps({"month": m, "amount": a}, ensure_ascii=False) + "\n")

    def get(self, month: str) -> int | None:
        """특정 월의 예산 금액을 돌려준다. 설정된 적 없으면 None.

        반환 타입 int | None = "정수 또는 없음" → 호출자가 None을 반드시 처리하게 유도.
        """
        return self._load().get(month)
