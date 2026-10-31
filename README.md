# 나만의 용돈 기입장 (콘솔 가계부)

Python 표준 라이브러리만 사용한 파일 기반 콘솔 가계부 프로그램입니다.

## 실행 방법

Python 3.10 이상이 필요합니다. 프로젝트 루트에서 실행합니다.

```bash
python -m budget_app <command> [options]
python -m budget_app --help          # 전체 명령 도움말
python -m budget_app <command> --help # 명령별 도움말
```

> Windows 터미널에서 한글이 깨지면 `set PYTHONUTF8=1` (PowerShell: `$env:PYTHONUTF8=1`) 후 실행하세요.

## 저장 파일 위치 / 형식

- 기본 저장 폴더: `./data` (옵션 `--data-dir <경로>`로 변경 가능)
- 형식: **JSONL** (한 줄에 레코드 하나)
- 파일 3개로 분리 저장:
  - `transactions.jsonl` — 거래 내역
  - `categories.jsonl` — 카테고리 목록 (최초 실행 시 기본값 `food, transport, rent, salary, etc` 자동 생성)
  - `budgets.jsonl` — 월별 예산

## 주요 명령 예시

```bash
# 거래 추가 (대화형)
python -m budget_app add

# 목록 조회 (최신순, 스트리밍)
python -m budget_app list --limit 3

# 검색
python -m budget_app search --from 2024-01-01 --to 2024-01-31 --type expense --category food --q 점심 --tag meal

# 월별 요약 (+ 예산 사용률/초과 경고)
python -m budget_app budget set --month 2024-01 --amount 500000
python -m budget_app summary --month 2024-01 --top 3

# 카테고리 관리
python -m budget_app category list
python -m budget_app category add            # 대화형
python -m budget_app category remove --name food   # 사용 중이면 삭제 거부

# 수정(옵션 기반) / 삭제
python -m budget_app update --id TX-000001 --amount 20000 --memo 수정됨
python -m budget_app delete --id TX-000001

# 내보내기 / 가져오기 (CSV)
python -m budget_app export --out export.csv --month 2024-01
python -m budget_app export --out export.csv --from 2024-01-01 --to 2024-01-31
python -m budget_app import --from import.csv
```

### update 입력 방식 (고정)

`update`는 **옵션 기반(안 A)** 으로 고정합니다.
수정할 필드만 옵션으로 전달합니다: `--date --type --category --amount --memo --tags`

## import / export CSV 스키마

- 인코딩 UTF-8, 헤더 포함

| column | required | 설명 |
| --- | --- | --- |
| date | Y | YYYY-MM-DD |
| type | Y | income / expense |
| category | Y | 등록된 카테고리 (없으면 해당 행 skip) |
| amount | Y | 양수 정수 |
| memo | N | 문자열 |
| tags | N | 쉼표(,) 구분 문자열 |

예시:

```csv
date,type,category,amount,memo,tags
2024-01-15,expense,food,15000,점심,meal
2024-01-14,income,salary,3000000,,
```

## 구조 (모듈 분리)

| 모듈 | 책임 |
| --- | --- |
| `models.py` | 데이터 모델(`Transaction` dataclass) + 입력 검증 |
| `storage.py` | 저장소: `TransactionRepository` / `CategoryStore` / `BudgetStore` (JSONL I/O, 제너레이터 스트리밍, 원자적 교체) |
| `service.py` | 서비스: `BudgetService` (검색/요약/입출력) |
| `decorators.py` | 공통 관심사 데코레이터(`log_time`: 실행 로그 + 시간 측정) |
| `cli.py` | 인자 파싱 및 명령 처리, 오류/종료 코드 |

- **제너레이터 스트리밍**: `TransactionRepository.stream()`이 파일을 한 줄씩 `yield`하여 전체를 메모리에 올리지 않습니다.
- **데코레이터**: `log_time`을 `stream()`에 적용했습니다.
- **타입 힌트**: 모든 함수/메서드에 적용되어 입출력 계약을 명확히 합니다.
- **오류 처리**: 스택트레이스 대신 `[오류] 원인 + [힌트] 해결법`을 출력하고, 정상 종료는 `0`, 오류 종료는 `1`입니다.
