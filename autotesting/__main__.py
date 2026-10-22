"""支持通过 ``python -m autotesting`` 启动应用。"""

from autotesting.bootstrap import main


if __name__ == "__main__":
    raise SystemExit(main())
