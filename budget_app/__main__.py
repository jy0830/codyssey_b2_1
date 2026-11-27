"""패키지 실행 진입점: python -m budget_app <command> [options]

[이 파일의 역할]
`python -m budget_app ...` 로 패키지를 실행하면 파이썬이 '__main__.py'를 가장 먼저 찾아 돌린다.
여기서는 복잡한 일을 하지 않고, 실제 로직이 있는 cli.main()을 불러 그 결과(종료 코드)로 끝낸다.
→ '진입점'과 '실제 처리'를 분리해서, main() 자체는 테스트에서 직접 호출할 수도 있게 한다.
"""
import sys

from .cli import main

# 이 파일이 'python -m budget_app'로 직접 실행될 때만 아래가 돈다.
if __name__ == "__main__":
    # main()이 돌려준 종료 코드(0=정상, 그 외=오류)를 그대로 프로세스 종료 코드로 넘긴다.
    # → 과제의 '정상 0 / 오류 0 아님' 요구를 지키는 지점.
    sys.exit(main())
