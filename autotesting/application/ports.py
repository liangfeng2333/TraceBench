"""应用层依赖的外部接口。"""

from pathlib import Path
from typing import Callable, Optional, Protocol, Sequence, Tuple

from autotesting.domain.models import ProjectConfig
from autotesting.domain.test_data import (
    StoredTestAttempt, StoredTestCell, StoredTestRow, TestAttemptTrace,
)


class SerialCommandSender(Protocol):
    """通过主窗口的串口按顺序发送原始字节。"""

    def send_commands(self, commands: Sequence[bytes], *, is_cancelled: Callable[[], bool],
                      require_open: bool = False) -> None:
        ...


class WorkflowPrompt(Protocol):
    """在界面显示提示，等待确认；等待期间检查取消和流程超时。"""

    def show_prompt(self, title: str, message: str, *, check_cancelled: Callable[[], None]) -> None:
        ...


class ConfigRepository(Protocol):
    """配置存储接口，可替换为 YAML、数据库或远程服务。"""

    def load(self, path: Path) -> ProjectConfig:
        ...

    def load_all(self, path: Path) -> Sequence[ProjectConfig]:
        ...

    def save(self, path: Path, config: ProjectConfig) -> None:
        ...

    def save_all(self, path: Path, configs: Sequence[ProjectConfig]) -> None:
        ...


class TestDataRepository(Protocol):
    """主表格测试数据的自动持久化接口。"""

    def ensure_row(self, project_key: str, pn: str) -> None:
        ...

    def save_cells(
        self,
        project_key: str,
        pn: str,
        cells: Sequence[StoredTestCell],
        trace: Optional[TestAttemptTrace] = None,
    ) -> None:
        ...

    def load_rows(self, project_key: str) -> Tuple[StoredTestRow, ...]:
        ...

    def replace_current_rows(self, project_key: str, rows: Sequence[StoredTestRow]) -> None:
        """保存当前结果表编辑，不删除或追加历史测试记录。"""
        ...

    def save_attempt(self, project_key: str, pn: str, trace: TestAttemptTrace) -> None:
        """追加无结果单元格的执行记录，不改变已保存测量值。"""
        ...

    def load_attempts(
        self, project_key: str, pn: Optional[str] = None, limit: int = 500,
    ) -> Tuple[StoredTestAttempt, ...]:
        ...

    def export_history_csv(self, project_key: str, path: Path) -> int:
        ...
