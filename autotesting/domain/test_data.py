"""可持久化的主表格测试数据。"""

from dataclasses import dataclass
from typing import Optional, Tuple


@dataclass(frozen=True)
class StoredTestCell:
    """一个已经自动保存的测试单元格。"""

    column_key: str
    item_id: str
    display_text: str
    numeric_value: Optional[float]
    unit: str
    status: str
    message: str = ""


@dataclass(frozen=True)
class StoredTestRow:
    """一个 PN 管号及其已经保存的单元格。"""

    pn: str
    cells: Tuple[StoredTestCell, ...] = ()


@dataclass(frozen=True)
class TestAttemptTrace:
    """一次测试的身份和所用配置版本，用于追溯重测结果。"""

    item_id: str
    item_name: str
    step: str
    status: str
    message: str
    config_sha256: str
    result_json: str = ""


@dataclass(frozen=True)
class StoredTestAttempt:
    attempt_id: int
    project_key: str
    pn: str
    recorded_at: str
    trace: TestAttemptTrace
    cells: Tuple[StoredTestCell, ...]
