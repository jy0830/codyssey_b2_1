"""CLI 계층: 명령행 인자 파싱 + 사용자 입출력(input/print).

[왜 이 파일이 따로 있나 — CLI 계층]
이 계층의 책임은 딱 둘이다: (1) 사용자가 준 명령/옵션을 해석하고,
(2) 결과를 화면에 보기 좋게 출력한다. '계산'은 Service에게, '파일'은 Storage에게 맡기고
자신은 '사람과의 대화'만 담당한다. 이렇게 나누면 각 부분을 따로 이해/수정/테스트할 수 있다.

[실행 흐름 한눈에]
python -m budget_app <명령> <옵션>
  → __main__.py 가 main()을 부름
  → build_parser()로 입력을 해석(args)
  → BudgetService 준비
  → 명령에 맞는 cmd_*() 함수 실행
  → 성공 0 / 오류 0이 아닌 값으로 종료
"""
from __future__ import annotations

import argparse
import sys
from pathlib import Path

from .models import (
    Transaction,
    ValidationError,
    validate_amount,
    validate_date,
    validate_month,
    validate_type,
)
from .service import BudgetService


def build_parser() -> argparse.ArgumentParser:
    """명령행 입력을 해석할 규칙(파서)을 조립해 돌려준다.

    [argparse를 쓰는 이유] 'budget_app list --limit 3' 같은 문자열을
    프로그램이 다루기 쉬운 값(args.command="list", args.limit=3)으로 바꿔준다.
    --help 출력도 자동으로 만들어 준다 → 과제의 '모든 명령에 --help' 요구 충족.
    """
    parser = argparse.ArgumentParser(
        prog="budget_app", description="콘솔 가계부 프로그램"
    )
    # 모든 명령에 공통으로 붙는 옵션. 저장 폴더를 바꿀 수 있게 한다.
    parser.add_argument("--data-dir", default="./data", help="저장 폴더 (기본: ./data)")
    # 하위 명령(add/list/...)을 등록할 '가지'를 만든다. required=True면 명령 생략 시 에러.
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("add", help="거래 추가 (대화형)")   # add는 옵션 없이 대화형으로 받음

    p_list = sub.add_parser("list", help="거래 목록 (최신순)")
    p_list.add_argument("--limit", type=int, default=10, help="출력 개수 (기본: 10)")

    p_search = sub.add_parser("search", help="거래 검색")
    # dest=... : 옵션 이름과 다른 변수명으로 받고 싶을 때. --from은 파이썬 예약어라 date_from으로.
    p_search.add_argument("--from", dest="date_from")
    p_search.add_argument("--to", dest="date_to")
    p_search.add_argument("--category")
    p_search.add_argument("--type", dest="type_")
    p_search.add_argument("--q", help="메모 키워드")
    p_search.add_argument("--tag")

    p_sum = sub.add_parser("summary", help="월별 요약")
    p_sum.add_argument("--month", required=True, help="YYYY-MM")
    p_sum.add_argument("--top", type=int, default=3)

    # budget은 'budget set ...' 처럼 한 단계 더 들어가는 구조 → 하위의 하위 파서.
    p_budget = sub.add_parser("budget", help="예산 설정")
    bsub = p_budget.add_subparsers(dest="action", required=True)
    p_bset = bsub.add_parser("set", help="월 예산 설정")
    p_bset.add_argument("--month", required=True)
    p_bset.add_argument("--amount", required=True)

    # category도 add/list/remove 하위 동작을 가진다.
    p_cat = sub.add_parser("category", help="카테고리 관리")
    csub = p_cat.add_subparsers(dest="action", required=True)
    csub.add_parser("list", help="카테고리 목록")
    p_cadd = csub.add_parser("add", help="카테고리 추가 (대화형)")
    p_crem = csub.add_parser("remove", help="카테고리 삭제")
    p_crem.add_argument("--name", required=True)

    # update는 '옵션 기반'으로 고정(설계안 A). --id는 필수, 나머지는 준 것만 바꾼다.
    p_upd = sub.add_parser("update", help="거래 수정 (옵션 기반)")
    p_upd.add_argument("--id", dest="tx_id", required=True)
    p_upd.add_argument("--date")
    p_upd.add_argument("--type", dest="type_")
    p_upd.add_argument("--category")
    p_upd.add_argument("--amount")
    p_upd.add_argument("--memo")
    p_upd.add_argument("--tags")

    p_del = sub.add_parser("delete", help="거래 삭제")
    p_del.add_argument("--id", dest="tx_id", required=True)

    p_exp = sub.add_parser("export", help="CSV 내보내기")
    p_exp.add_argument("--out", required=True)
    p_exp.add_argument("--month")
    p_exp.add_argument("--from", dest="date_from")
    p_exp.add_argument("--to", dest="date_to")

    p_imp = sub.add_parser("import", help="CSV 가져오기")
    p_imp.add_argument("--from", dest="src", required=True)

    return parser


def _format_tx(tx: Transaction) -> str:
    """거래 한 건을 한 줄 문자열로 예쁘게 만든다. (list/search에서 공통 사용)"""
    return f"{tx.id} | {tx.date} | {tx.type} | {tx.category} | {tx.amount} | {tx.memo}"


# 아래 cmd_* 함수들이 각 명령의 '실제 처리'다. 모두 (서비스, [인자])를 받아
# 입력을 받거나 → 서비스에 일을 시키고 → 결과를 출력하는 같은 모양을 띤다.

def cmd_add(svc: BudgetService) -> None:
    """add: 사용자에게 순서대로 물어 거래 한 건을 저장한다. (대화형)"""
    # input()으로 받은 값을 즉시 검증 함수에 통과시킨다. 틀리면 ValidationError가 나고
    # main()의 except로 올라가 '[오류]+[힌트]'가 출력된다.
    date = validate_date(input("날짜(YYYY-MM-DD): "))
    type_ = validate_type(input("타입(income/expense): "))
    category = input("카테고리: ").strip()
    if not svc.categories.exists(category):      # 등록된 카테고리인지 확인
        raise ValidationError(
            f"등록되지 않은 카테고리입니다: {category}",
            "category add 로 먼저 등록하세요.",
        )
    amount = validate_amount(input("금액(양수): "))
    memo = input("메모(선택): ").strip()
    # 태그 입력 "a, b" → ["a","b"]. 빈 칸은 걸러낸다.
    tags = [t.strip() for t in input("태그(쉼표로 구분, 없으면 엔터): ").split(",") if t.strip()]
    # 모아진 값들로 Transaction 객체를 만든다. id는 저장소가 새로 발급.
    tx = Transaction(
        id=svc.txs.next_id(), type=type_, date=date,
        amount=amount, category=category, memo=memo, tags=tags,
    )
    svc.txs.append(tx)                           # 파일에 저장
    print(f"[저장 완료] id={tx.id}")             # 생성된 id를 사용자에게 알림


def cmd_list(svc: BudgetService, args: argparse.Namespace) -> None:
    """list: 최신순 거래를 limit개 출력한다."""
    for tx in svc.recent(args.limit):            # 계산(정렬/자르기)은 서비스가 담당
        print(_format_tx(tx))                    # 출력만 CLI가 담당


def cmd_search(svc: BudgetService, args: argparse.Namespace) -> None:
    """search: 조건에 맞는 거래를 출력한다."""
    results = svc.search(
        args.date_from, args.date_to, args.category, args.type_, args.q, args.tag
    )
    if not results:
        print("검색 결과가 없습니다.")
        return
    for tx in results:
        print(_format_tx(tx))


def cmd_summary(svc: BudgetService, args: argparse.Namespace) -> None:
    """summary: 월 요약을 출력한다. (예산이 있으면 사용률/초과 경고까지)"""
    month = validate_month(args.month)
    data = svc.summary(month, args.top)          # 서비스가 계산한 dict를 받음
    if data["empty"]:                            # 데이터 없는 달 처리
        print(f"[데이터 없음] {month} 데이터가 없습니다.")
        return
    print(f"총 수입: {data['income']}원")
    print(f"총 지출: {data['expense']}원")
    print(f"잔액: {data['balance']}원")
    budget = data["budget"]
    if budget:                                   # 예산이 설정된 달이면 사용률 계산
        rate = data["expense"] / budget * 100 if budget else 0
        print(f"예산: {budget}원 (사용률 {rate:.1f}%)")
        if data["expense"] > budget:
            print("[경고] 예산을 초과했습니다!")
    print(f"\n지출 TOP {args.top}")
    # enumerate(..., 1): 1번부터 번호를 매기며 (순위, (카테고리, 금액))을 돌려준다.
    for i, (cat, amount) in enumerate(data["top_categories"], 1):
        print(f"{i}) {cat} {amount}원")


def cmd_budget(svc: BudgetService, args: argparse.Namespace) -> None:
    """budget set: 월 예산을 저장한다."""
    month = validate_month(args.month)
    amount = validate_amount(args.amount)
    svc.budgets.set(month, amount)
    print(f"[저장 완료] {month} 예산 {amount}원")


def cmd_category(svc: BudgetService, args: argparse.Namespace) -> None:
    """category: 하위 동작(list/add/remove)에 따라 분기한다."""
    if args.action == "list":
        for name in svc.categories.list():
            print(f"- {name}")
    elif args.action == "add":
        name = input("카테고리명: ").strip()
        if not name:
            raise ValidationError("카테고리명이 비어있습니다.", "이름을 입력하세요.")
        if svc.categories.add(name):             # True=새로 추가 / False=이미 존재
            print(f"[저장 완료] category={name}")
        else:
            print(f"[안내] 이미 존재하는 카테고리입니다: {name}")
    elif args.action == "remove":
        # 사용 중인 카테고리는 삭제 금지(데이터 정합성 보호) → 과제 요구.
        if svc.txs.category_in_use(args.name):
            raise ValidationError(
                f"사용 중인 카테고리는 삭제할 수 없습니다: {args.name}",
                "해당 카테고리의 거래를 먼저 수정/삭제하세요.",
            )
        if svc.categories.remove(args.name):
            print(f"[삭제 완료] category={args.name}")
        else:
            print(f"[실패] 없는 카테고리입니다: {args.name}")


def cmd_update(svc: BudgetService, args: argparse.Namespace) -> None:
    """update: 옵션으로 '준 필드만' 모아 수정한다. (아무것도 안 주면 에러)"""
    fields: dict = {}
    # 'is not None'으로 검사하는 이유: 사용자가 그 옵션을 줬을 때만 바꾸기 위해.
    if args.date is not None:
        fields["date"] = validate_date(args.date)
    if args.type_ is not None:
        fields["type"] = validate_type(args.type_)
    if args.category is not None:
        if not svc.categories.exists(args.category):
            raise ValidationError(
                f"등록되지 않은 카테고리입니다: {args.category}",
                "category add 로 먼저 등록하세요.",
            )
        fields["category"] = args.category
    if args.amount is not None:
        fields["amount"] = validate_amount(args.amount)
    if args.memo is not None:
        fields["memo"] = args.memo
    if args.tags is not None:
        fields["tags"] = [t.strip() for t in args.tags.split(",") if t.strip()]
    if not fields:                               # 바꿀 게 하나도 없으면 안내
        raise ValidationError("수정할 항목이 없습니다.", "예: --amount 20000")
    if svc.txs.update(args.tx_id, fields):       # True=성공 / False=그 id 없음
        print(f"[수정 완료] id={args.tx_id}")
    else:
        print(f"[실패] 없는 데이터입니다: {args.tx_id}")


def cmd_delete(svc: BudgetService, args: argparse.Namespace) -> None:
    """delete: id로 거래 한 건을 삭제한다."""
    if svc.txs.delete(args.tx_id):
        print(f"[삭제 완료] id={args.tx_id}")
    else:
        print(f"[실패] 없는 데이터입니다: {args.tx_id}")


def cmd_export(svc: BudgetService, args: argparse.Namespace) -> None:
    """export: 조건(월 또는 기간)에 맞는 거래를 CSV로 내보낸다."""
    if args.month:                               # --month 우선
        month = validate_month(args.month)
        # 해당 월 1일~31일 범위로 검색. (문자열 비교라 31일 고정이어도 안전)
        txs = svc.search(date_from=f"{month}-01", date_to=f"{month}-31")
    elif args.date_from or args.date_to:         # 아니면 --from/--to 기간
        txs = svc.search(date_from=args.date_from, date_to=args.date_to)
    else:
        # 둘 다 없으면 조건 없는 전체 내보내기를 막는다 → 과제 요구(조건 필수).
        raise ValidationError(
            "export는 --month 또는 --from/--to 조건이 필요합니다.",
            "예: export --out a.csv --month 2024-01",
        )
    out = Path(args.out)
    count = svc.export_csv(out, txs)
    print(f"[완료] {out} ({count} records)")


def cmd_import(svc: BudgetService, args: argparse.Namespace) -> None:
    """import: CSV 파일을 읽어 거래를 일괄 등록한다."""
    src = Path(args.src)
    if not src.exists():
        raise ValidationError(f"파일을 찾을 수 없습니다: {src}", "경로를 확인하세요.")
    imported, skipped = svc.import_csv(src)
    print(f"[완료] imported={imported}, skipped={skipped}")


def main(argv: list[str] | None = None) -> int:
    """프로그램의 '지휘자'. 입력을 해석하고, 서비스를 준비하고, 명령을 실행하고,
    예외를 한곳에서 잡아 종료 코드를 정한다.

    반환값(종료 코드): 정상 0 / 오류 1. (argv=None이면 실제 명령행 인자를 사용)
    """
    parser = build_parser()
    args = parser.parse_args(argv)               # 문자열 입력 → args 객체
    svc = BudgetService(Path(args.data_dir))     # 저장소 3개 준비(파일 자동 생성 포함)

    # 명령 이름 → 실행할 함수를 딕셔너리로 연결(디스패치 테이블).
    # if/elif를 길게 늘어놓는 대신 이렇게 하면 명령이 늘어도 구조가 평평하게 유지된다.
    # lambda로 감싼 이유: 지금 바로 실행하지 말고, 아래에서 '선택된 것만' 호출하기 위해.
    handlers = {
        "add": lambda: cmd_add(svc),
        "list": lambda: cmd_list(svc, args),
        "search": lambda: cmd_search(svc, args),
        "summary": lambda: cmd_summary(svc, args),
        "budget": lambda: cmd_budget(svc, args),
        "category": lambda: cmd_category(svc, args),
        "update": lambda: cmd_update(svc, args),
        "delete": lambda: cmd_delete(svc, args),
        "export": lambda: cmd_export(svc, args),
        "import": lambda: cmd_import(svc, args),
    }
    # 모든 명령 실행을 하나의 try로 감싼다 → 오류 처리를 '한 곳'에 모으려는 설계.
    try:
        handlers[args.command]()                 # 선택된 명령 실행
        return 0                                 # 끝까지 왔으면 정상 종료
    except ValidationError as e:
        # 우리가 의도적으로 던진 '입력 문제'. 스택트레이스 대신 원인+힌트만 보여준다.
        print(f"[오류] {e}", file=sys.stderr)
        if e.hint:
            print(f"[힌트] {e.hint}", file=sys.stderr)
        return 1                                 # 0이 아닌 값 → 오류 종료
    except (EOFError, KeyboardInterrupt):
        # 대화형 입력 중 Ctrl+C/Ctrl+D 등으로 입력이 끊긴 경우.
        print("\n[오류] 입력이 중단되었습니다.", file=sys.stderr)
        print("[힌트] 모든 항목을 끝까지 입력하세요.", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError) as e:
        # 파일 문제/값 변환 실패 등 예상 범위의 기타 오류. 역시 스택트레이스는 숨긴다.
        print(f"[오류] 처리 중 문제가 발생했습니다: {e}", file=sys.stderr)
        print("[힌트] 입력값과 파일 상태를 확인하세요.", file=sys.stderr)
        return 1
