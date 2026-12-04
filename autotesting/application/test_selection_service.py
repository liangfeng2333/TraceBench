"""当前项目测试项选择状态。"""

from copy import deepcopy
from typing import Iterable, List, Optional

from autotesting.domain.models import ConfigurationError, ProjectConfig, TestItem


class TestSelectionService:
    """分别维护 YAML 原始项目顺序和可由用户调整的选测执行顺序。"""

    def __init__(self) -> None:
        self._config: Optional[ProjectConfig] = None
        self._selected_ids: List[str] = []
        self._hidden_result_columns: set[tuple[str, str]] = set()

    @property
    def has_project(self) -> bool:
        return self._config is not None

    @property
    def selected_item_ids(self) -> List[str]:
        return list(self._selected_ids)

    @property
    def hidden_result_columns(self) -> frozenset[tuple[str, str]]:
        return frozenset(self._hidden_result_columns)

    def set_hidden_result_columns(self, columns: Iterable[tuple[str, str]]) -> None:
        self._hidden_result_columns = set(columns)

    def set_result_columns_visible(self, columns: Iterable[tuple[str, str]], visible: bool) -> None:
        if visible:
            self._hidden_result_columns.difference_update(columns)
        else:
            self._hidden_result_columns.update(columns)

    def load_project(self, config: ProjectConfig, select_all: Optional[bool] = None) -> None:
        self._config = config
        self._hidden_result_columns.clear()
        self._selected_ids = [
            item.item_id for item in config.test_items
            if not item.is_button_test and (select_all is True or (select_all is None and item.default_selected))
        ]

    def clear_project(self) -> None:
        self._config = None
        self._selected_ids = []
        self._hidden_result_columns.clear()

    def update_power_config(self, config: ProjectConfig) -> None:
        """Refresh item data while preserving the ordered selection and visible columns."""
        self._config = config

    def all_items(self) -> List[TestItem]:
        if self._config is None:
            return []
        items = [TestItem(item.item_id, deepcopy(item.parameters)) for item in self._config.test_items]
        return sorted(items, key=lambda item: (item.is_button_test, item.item_id if item.is_button_test else ""))

    def selected_items(self) -> List[TestItem]:
        items_by_id = {item.item_id: item for item in self.all_items()}
        return [items_by_id[item_id] for item_id in self._selected_ids]

    def available_items(self) -> List[TestItem]:
        selected = set(self._selected_ids)
        return [item for item in self.all_items() if item.item_id not in selected]

    def set_selected(self, item_ids: Iterable[str]) -> None:
        requested = []
        seen = set()
        for item_id in item_ids:
            normalized = str(item_id)
            if normalized not in seen:
                requested.append(normalized)
                seen.add(normalized)
        all_ids = [item.item_id for item in self.all_items()]
        unknown_ids = sorted(set(requested).difference(all_ids))
        if unknown_ids:
            raise ConfigurationError(f"项目中不存在测试项: {', '.join(unknown_ids)}")
        buttons = {item.item_id for item in self.all_items() if item.is_button_test}
        self._selected_ids = [item_id for item_id in requested if item_id not in buttons]

    def add(self, item_ids: Iterable[str]) -> None:
        self.set_selected([*self._selected_ids, *item_ids])

    def remove(self, item_ids: Iterable[str]) -> None:
        removed = set(item_ids)
        self.set_selected(item_id for item_id in self._selected_ids if item_id not in removed)

    def select_all(self) -> None:
        self.set_selected(item.item_id for item in self.all_items())

    def select_defaults(self) -> None:
        """恢复配置文件定义的默认选测项及其原始顺序。"""
        self.set_selected(item.item_id for item in self.all_items() if item.default_selected)
        self._hidden_result_columns.clear()

    def reorder_selected(self, item_ids: Iterable[str]) -> None:
        """只调整选测执行顺序，不改变完整项目及表格原始顺序。"""
        requested = [str(item_id) for item_id in item_ids]
        if len(requested) != len(set(requested)):
            raise ConfigurationError("测试项排序中不能包含重复项目")
        if set(requested) != set(self._selected_ids):
            missing = sorted(set(self._selected_ids).difference(requested))
            added = sorted(set(requested).difference(self._selected_ids))
            details = []
            if missing:
                details.append(f"缺少: {', '.join(missing)}")
            if added:
                details.append(f"多出: {', '.join(added)}")
            raise ConfigurationError(f"排序必须包含当前全部选测项（{'；'.join(details)}）")
        self._selected_ids = requested

    def clear(self) -> None:
        self._selected_ids = []

    def display_label(self, item: TestItem) -> str:
        """显示名重复时附加唯一 ID，确保用户可以区分。"""
        same_name_count = sum(1 for candidate in self.all_items() if candidate.name == item.name)
        return f"{item.name} [{item.item_id}]" if same_name_count > 1 else item.name
