"""兼容旧启动方式的轻量入口。

推荐使用 ``python -m autotesting``，保留本文件是为了不影响原来的
``python index.py`` 使用习惯。
"""

from autotesting.bootstrap import AutoTestingApplication, main
from autotesting.presentation.windows.main_window import MainWindow

# 兼容原先可能使用的类名。
AutoTestingApp = AutoTestingApplication

__all__ = ["AutoTestingApp", "AutoTestingApplication", "MainWindow", "main"]


if __name__ == "__main__":
    raise SystemExit(main())
