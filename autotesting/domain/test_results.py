"""射频测试执行结果模型。"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, Optional, Tuple


class TestStatus(str, Enum):
    """测试项的最终状态。"""

    PASSED = "passed"
    FAILED = "failed"
    MEASURED = "measured"
    ERROR = "error"
    PENDING = "pending"


@dataclass(frozen=True)
class MeasurementPoint:
    """测试步骤中的一个可展示测量点。"""

    name: str
    value: float
    unit: str
    limit: Optional[float] = None
    passed: Optional[bool] = None
    metadata: Dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class TestResult:
    """单个 YAML 测试项执行后返回的结构化结果。"""

    item_id: str
    name: str
    step_name: str
    status: TestStatus
    value: Optional[float] = None
    unit: str = ""
    expected: Any = None
    measurements: Tuple[MeasurementPoint, ...] = ()
    message: str = ""
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def passed(self) -> Optional[bool]:
        if self.status is TestStatus.PASSED:
            return True
        if self.status in {TestStatus.FAILED, TestStatus.ERROR}:
            return False
        return None

    @classmethod
    def error_result(cls, item_id: str, name: str, step_name: str, message: str) -> "TestResult":
        return cls(
            item_id=item_id,
            name=name,
            step_name=step_name,
            status=TestStatus.ERROR,
            message=message,
        )
