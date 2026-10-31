"""패키지 실행 진입점: python -m budget_app <command> [options]"""
import sys

from .cli import main

if __name__ == "__main__":
    sys.exit(main())
