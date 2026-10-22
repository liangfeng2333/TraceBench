"""源代码运行与安装后运行共用的数据目录选择。"""

import os
from pathlib import Path


def data_directory() -> Path:
    """源代码运行沿用 logs；安装版本写入用户可写的数据目录。"""
    configured = os.environ.get("AUTOTESTING_DATA_DIR")
    if configured:
        return Path(configured).expanduser().resolve()

    project_root = Path(__file__).resolve().parents[1]
    if (project_root / "pyproject.toml").is_file():
        return project_root / "logs"

    if os.name == "nt":
        root = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local")
        return root / "AutoTesting"
    root = Path(os.environ.get("XDG_DATA_HOME") or Path.home() / ".local" / "share")
    return root / "autotesting"
