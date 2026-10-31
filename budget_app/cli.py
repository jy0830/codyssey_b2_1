"""CLI 계층: 인자 파싱과 명령 처리."""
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
    parser = argparse.ArgumentParser(
        prog="budget_app", description="콘솔 가계부 프로그램"
    )
    parser.add_argument("--data-dir", default="./data", help="저장 폴더 (기본: ./data)")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("add", help="거래 추가 (대화형)")

    p_list = sub.add_parser("list", help="거래 목록 (최신순)")
    p_list.add_argument("--limit", type=int, default=10, help="출력 개수 (기본: 10)")

    p_search = sub.add_parser("search", help="거래 검색")
    p_search.add_argument("--from", dest="date_from")
    p_search.add_argument("--to", dest="date_to")
    p_search.add_argument("--category")
    p_search.add_argument("--type", dest="type_")
    p_search.add_argument("--q", help="메모 키워드")
    p_search.add_argument("--tag")

    p_sum = sub.add_parser("summary", help="월별 요약")
    p_sum.add_argument("--month", required=True, help="YYYY-MM")
    p_sum.add_argument("--top", type=int, default=3)

    p_budget = sub.add_parser("budget", help="예산 설정")
    bsub = p_budget.add_subparsers(dest="action", required=True)
    p_bset = bsub.add_parser("set", help="월 예산 설정")
    p_bset.add_argument("--month", required=True)
    p_bset.add_argument("--amount", required=True)

    p_cat = sub.add_parser("category", help="카테고리 관리")
    csub = p_cat.add_subparsers(dest="action", required=True)
    csub.add_parser("list", help="카테고리 목록")
    p_cadd = csub.add_parser("add", help="카테고리 추가 (대화형)")
    p_crem = csub.add_parser("remove", help="카테고리 삭제")
    p_crem.add_argument("--name", required=True)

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
    return f"{tx.id} | {tx.date} | {tx.type} | {tx.category} | {tx.amount} | {tx.memo}"


def cmd_add(svc: BudgetService) -> None:
    date = validate_date(input("날짜(YYYY-MM-DD): "))
    type_ = validate_type(input("타입(income/expense): "))
    category = input("카테고리: ").strip()
    if not svc.categories.exists(category):
        raise ValidationError(
            f"등록되지 않은 카테고리입니다: {category}",
            "category add 로 먼저 등록하세요.",
        )
    amount = validate_amount(input("금액(양수): "))
    memo = input("메모(선택): ").strip()
    tags = [t.strip() for t in input("태그(쉼표로 구분, 없으면 엔터): ").split(",") if t.strip()]
    tx = Transaction(
        id=svc.txs.next_id(), type=type_, date=date,
        amount=amount, category=category, memo=memo, tags=tags,
    )
    svc.txs.append(tx)
    print(f"[저장 완료] id={tx.id}")


def cmd_list(svc: BudgetService, args: argparse.Namespace) -> None:
    for tx in svc.recent(args.limit):
        print(_format_tx(tx))


def cmd_search(svc: BudgetService, args: argparse.Namespace) -> None:
    results = svc.search(
        args.date_from, args.date_to, args.category, args.type_, args.q, args.tag
    )
    if not results:
        print("검색 결과가 없습니다.")
        return
    for tx in results:
        print(_format_tx(tx))


def cmd_summary(svc: BudgetService, args: argparse.Namespace) -> None:
    month = validate_month(args.month)
    data = svc.summary(month, args.top)
    if data["empty"]:
        print(f"[데이터 없음] {month} 데이터가 없습니다.")
        return
    print(f"총 수입: {data['income']}원")
    print(f"총 지출: {data['expense']}원")
    print(f"잔액: {data['balance']}원")
    budget = data["budget"]
    if budget:
        rate = data["expense"] / budget * 100 if budget else 0
        print(f"예산: {budget}원 (사용률 {rate:.1f}%)")
        if data["expense"] > budget:
            print("[경고] 예산을 초과했습니다!")
    print(f"\n지출 TOP {args.top}")
    for i, (cat, amount) in enumerate(data["top_categories"], 1):
        print(f"{i}) {cat} {amount}원")


def cmd_budget(svc: BudgetService, args: argparse.Namespace) -> None:
    month = validate_month(args.month)
    amount = validate_amount(args.amount)
    svc.budgets.set(month, amount)
    print(f"[저장 완료] {month} 예산 {amount}원")


def cmd_category(svc: BudgetService, args: argparse.Namespace) -> None:
    if args.action == "list":
        for name in svc.categories.list():
            print(f"- {name}")
    elif args.action == "add":
        name = input("카테고리명: ").strip()
        if not name:
            raise ValidationError("카테고리명이 비어있습니다.", "이름을 입력하세요.")
        if svc.categories.add(name):
            print(f"[저장 완료] category={name}")
        else:
            print(f"[안내] 이미 존재하는 카테고리입니다: {name}")
    elif args.action == "remove":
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
    fields: dict = {}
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
    if not fields:
        raise ValidationError("수정할 항목이 없습니다.", "예: --amount 20000")
    if svc.txs.update(args.tx_id, fields):
        print(f"[수정 완료] id={args.tx_id}")
    else:
        print(f"[실패] 없는 데이터입니다: {args.tx_id}")


def cmd_delete(svc: BudgetService, args: argparse.Namespace) -> None:
    if svc.txs.delete(args.tx_id):
        print(f"[삭제 완료] id={args.tx_id}")
    else:
        print(f"[실패] 없는 데이터입니다: {args.tx_id}")


def cmd_export(svc: BudgetService, args: argparse.Namespace) -> None:
    if args.month:
        month = validate_month(args.month)
        txs = svc.search(date_from=f"{month}-01", date_to=f"{month}-31")
    elif args.date_from or args.date_to:
        txs = svc.search(date_from=args.date_from, date_to=args.date_to)
    else:
        raise ValidationError(
            "export는 --month 또는 --from/--to 조건이 필요합니다.",
            "예: export --out a.csv --month 2024-01",
        )
    out = Path(args.out)
    count = svc.export_csv(out, txs)
    print(f"[완료] {out} ({count} records)")


def cmd_import(svc: BudgetService, args: argparse.Namespace) -> None:
    src = Path(args.src)
    if not src.exists():
        raise ValidationError(f"파일을 찾을 수 없습니다: {src}", "경로를 확인하세요.")
    imported, skipped = svc.import_csv(src)
    print(f"[완료] imported={imported}, skipped={skipped}")


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    svc = BudgetService(Path(args.data_dir))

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
    try:
        handlers[args.command]()
        return 0
    except ValidationError as e:
        print(f"[오류] {e}", file=sys.stderr)
        if e.hint:
            print(f"[힌트] {e.hint}", file=sys.stderr)
        return 1
    except (EOFError, KeyboardInterrupt):
        print("\n[오류] 입력이 중단되었습니다.", file=sys.stderr)
        print("[힌트] 모든 항목을 끝까지 입력하세요.", file=sys.stderr)
        return 1
    except (OSError, ValueError, KeyError) as e:
        print(f"[오류] 처리 중 문제가 발생했습니다: {e}", file=sys.stderr)
        print("[힌트] 입력값과 파일 상태를 확인하세요.", file=sys.stderr)
        return 1
