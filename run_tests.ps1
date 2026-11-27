# 통합 테스트 스크립트 - 콘솔 가계부
# 실행: powershell -ExecutionPolicy Bypass -File .\run_tests.ps1
# 격리된 임시 폴더(.\.testdata)를 사용하므로 실제 .\data 는 건드리지 않습니다.

# native 명령의 stderr가 예외로 처리되지 않도록 Continue 사용
$ErrorActionPreference = "Continue"
$env:PYTHONUTF8 = "1"
$env:PYTHONIOENCODING = "utf-8"
# BOM 없는 UTF-8 (BOM이 붙으면 파이프 입력 첫 줄이 깨짐)
$utf8NoBom = New-Object System.Text.UTF8Encoding $false
$OutputEncoding = $utf8NoBom
[Console]::OutputEncoding = $utf8NoBom

# 스크립트 위치로 이동
Set-Location -Path $PSScriptRoot

$DataDir = ".\.testdata"
$ExportCsv = ".\.test_export.csv"

# 깨끗한 상태로 시작
Remove-Item -Recurse -Force $DataDir -ErrorAction SilentlyContinue
Remove-Item -Force $ExportCsv -ErrorAction SilentlyContinue

$script:pass = 0
$script:fail = 0

# 명령 실행 헬퍼: stdin 입력(옵션), 출력/종료코드 반환
# PowerShell 파이프가 stdin에 BOM을 붙이는 문제를 피하려고 .NET Process로 직접 제어
function Run-App {
    param([string[]]$AppArgs, [string]$StdinInput = $null)
    $allArgs = @("-m", "budget_app", "--data-dir", $DataDir) + $AppArgs
    $argStr = ($allArgs | ForEach-Object { if ($_ -match '\s') { '"' + $_ + '"' } else { $_ } }) -join ' '

    if ($null -ne $StdinInput) {
        # stdin은 임시파일(UTF-8 no-BOM)에 쓰고 cmd의 '<' 리다이렉션으로 전달 (BOM/인코딩 문제 회피)
        $tmp = [System.IO.Path]::GetTempFileName()
        [System.IO.File]::WriteAllText($tmp, $StdinInput, $utf8NoBom)
        $out = cmd /c "python $argStr < `"$tmp`" 2>&1" | Out-String
        $code = $LASTEXITCODE
        Remove-Item $tmp -Force
    } else {
        $out = cmd /c "python $argStr 2>&1" | Out-String
        $code = $LASTEXITCODE
    }
    return [PSCustomObject]@{ Output = $out; ExitCode = $code }
}

# 검증 헬퍼
function Check {
    param([string]$Name, [bool]$Condition, [string]$Detail = "")
    if ($Condition) {
        Write-Host "[PASS] $Name" -ForegroundColor Green
        $script:pass++
    } else {
        Write-Host "[FAIL] $Name" -ForegroundColor Red
        if ($Detail) { Write-Host "       $Detail" -ForegroundColor DarkGray }
        $script:fail++
    }
}

Write-Host "===== 콘솔 가계부 통합 테스트 시작 =====`n"

# 1. --help
$r = Run-App @("--help")
Check "1. --help 출력 및 종료코드 0" (($r.ExitCode -eq 0) -and ($r.Output -match "usage")) $r.Output

# 2. 초기 실행: 기본 카테고리 자동 생성
$r = Run-App @("category", "list")
Check "2a. 기본 카테고리 자동 생성 (food 포함)" ($r.Output -match "food") $r.Output
Check "2b. 저장 파일 3개 생성 (transactions/categories/budgets)" (
    (Test-Path "$DataDir\transactions.jsonl") -and
    (Test-Path "$DataDir\categories.jsonl") -and
    (Test-Path "$DataDir\budgets.jsonl")
)

# 3. add (대화형) - 거래 3건 추가
$r = Run-App @("add") "2024-01-15`nexpense`nfood`n15000`n점심`nmeal"
Check "3a. add 성공 + id 출력" ($r.Output -match "TX-000001") $r.Output
Run-App @("add") "2024-01-14`nincome`nsalary`n3000000`n`n`n" | Out-Null
Run-App @("add") "2024-01-12`nexpense`nrent`n150000`n`n`n" | Out-Null

# 3b. 잘못된 날짜 -> 오류 + 종료코드 1
$r = Run-App @("add") "2024-13-40`n"
Check "3b. 잘못된 날짜 거부 (오류 + 종료코드 1)" (($r.ExitCode -ne 0) -and ($r.Output -match "날짜 형식")) $r.Output

# 3c. 등록 안 된 카테고리 거부
$r = Run-App @("add") "2024-01-10`nexpense`nNOPE`n"
Check "3c. 미등록 카테고리 거부" ($r.Output -match "등록되지 않은 카테고리") $r.Output

# 3d. 0/음수 금액 거부
$r = Run-App @("add") "2024-01-10`nexpense`nfood`n0`n"
Check "3d. 0원 금액 거부" ($r.Output -match "양수") $r.Output

# 4. list --limit (최신순)
$r = Run-App @("list", "--limit", "2")
$lines = ($r.Output -split "`n" | Where-Object { $_ -match "TX-" })
Check "4a. list --limit 2 -> 2건만 출력" ($lines.Count -eq 2) ("count=" + $lines.Count)
Check "4b. 최신순(2024-01-15 먼저)" ($r.Output -match "TX-000001 \| 2024-01-15") $r.Output

# 5. search
$r = Run-App @("search", "--type", "expense")
Check "5a. search --type expense (food/rent 포함, salary 제외)" (
    ($r.Output -match "food") -and ($r.Output -match "rent") -and ($r.Output -notmatch "salary")
) $r.Output
$r = Run-App @("search", "--q", "점심")
Check "5b. search --q 점심 (메모 검색)" ($r.Output -match "점심") $r.Output
$r = Run-App @("search", "--tag", "meal")
Check "5c. search --tag meal (태그 검색)" ($r.Output -match "TX-000001") $r.Output

# 6. budget + summary
Run-App @("budget", "set", "--month", "2024-01", "--amount", "500000") | Out-Null
$r = Run-App @("summary", "--month", "2024-01", "--top", "3")
Check "6a. summary 총수입 3000000" ($r.Output -match "총 수입: 3000000") $r.Output
Check "6b. summary 총지출 165000" ($r.Output -match "총 지출: 165000") $r.Output
Check "6c. summary 잔액 2835000" ($r.Output -match "잔액: 2835000") $r.Output
Check "6d. 예산 사용률 표시" ($r.Output -match "사용률") $r.Output
Check "6e. 지출 TOP (rent 1위)" ($r.Output -match "1\) rent") $r.Output

# 6f. 예산 초과 경고
Run-App @("budget", "set", "--month", "2024-01", "--amount", "10000") | Out-Null
$r = Run-App @("summary", "--month", "2024-01")
Check "6f. 예산 초과 경고" ($r.Output -match "경고") $r.Output

# 6g. 데이터 없는 달
$r = Run-App @("summary", "--month", "2099-12")
Check "6g. 데이터 없는 달 안내" ($r.Output -match "데이터 없음") $r.Output

# 7. update / delete
$r = Run-App @("update", "--id", "TX-000001", "--amount", "20000", "--memo", "수정됨")
Check "7a. update 성공" ($r.Output -match "수정 완료") $r.Output
$r = Run-App @("list", "--limit", "10")
Check "7b. update 반영 (20000)" ($r.Output -match "TX-000001 \| .* \| 20000 ") $r.Output
$r = Run-App @("update", "--id", "TX-999", "--amount", "1")
Check "7c. 없는 id update 처리" ($r.Output -match "없는 데이터") $r.Output
$r = Run-App @("delete", "--id", "TX-999")
Check "7d. 없는 id delete 처리" ($r.Output -match "없는 데이터") $r.Output
$r = Run-App @("delete", "--id", "TX-000003")
Check "7e. delete 성공" ($r.Output -match "삭제 완료") $r.Output
$r = Run-App @("list", "--limit", "10")
Check "7f. delete 반영 (TX-000003 사라짐)" ($r.Output -notmatch "TX-000003") $r.Output

# 8. category add/remove + 사용 중 거부
$r = Run-App @("category", "add") "snack`n"
Check "8a. category add" ($r.Output -match "snack") $r.Output
$r = Run-App @("category", "remove", "--name", "snack")
Check "8b. category remove" ($r.Output -match "삭제 완료") $r.Output
$r = Run-App @("category", "remove", "--name", "food")
Check "8c. 사용 중 카테고리 삭제 거부 (종료코드 1)" (($r.ExitCode -ne 0) -and ($r.Output -match "사용 중")) $r.Output

# 9. export / import
$r = Run-App @("export", "--out", $ExportCsv, "--month", "2024-01")
Check "9a. export --month 성공" (($r.Output -match "records") -and (Test-Path $ExportCsv)) $r.Output
$header = Get-Content $ExportCsv -TotalCount 1
Check "9b. CSV 헤더 스키마" ($header -match "date,type,category,amount,memo,tags") $header
$r = Run-App @("export", "--out", ".\.x.csv")
Check "9c. 조건 없는 export 거부 (종료코드 1)" (($r.ExitCode -ne 0) -and ($r.Output -match "오류")) $r.Output
$r = Run-App @("import", "--from", $ExportCsv)
Check "9d. import 성공 (imported>0)" ($r.Output -match "imported=\d") $r.Output

# 10. 영속성 (재실행 후 데이터 유지)
$r = Run-App @("list", "--limit", "20")
Check "10. 영속성 - 재실행 후 거래 조회됨" ($r.Output -match "TX-000001") $r.Output

# 정리
Remove-Item -Recurse -Force $DataDir -ErrorAction SilentlyContinue
Remove-Item -Force $ExportCsv, ".\.x.csv" -ErrorAction SilentlyContinue

Write-Host "`n===== 결과: PASS=$script:pass, FAIL=$script:fail ====="
if ($script:fail -gt 0) { exit 1 } else { exit 0 }
