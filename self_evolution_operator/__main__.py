"""CLI 入口：console script 指向本模块，避免循环导入。"""
import sys

from . import main

if __name__ == "__main__":
    sys.exit(main())
