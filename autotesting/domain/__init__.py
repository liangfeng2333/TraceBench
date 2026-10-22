"""与界面和存储方式无关的领域模型。"""

from autotesting.domain.models import (
    ConfigurationError,
    ProjectConfig,
    ProjectInfo,
    TestItem,
)
from autotesting.domain.test_results import MeasurementPoint, TestResult, TestStatus
from autotesting.domain.test_data import StoredTestCell, StoredTestRow

__all__ = [
    "ConfigurationError",
    "MeasurementPoint",
    "ProjectConfig",
    "ProjectInfo",
    "StoredTestCell",
    "StoredTestRow",
    "TestItem",
    "TestResult",
    "TestStatus",
]
